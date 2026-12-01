"""DivergencePluginInstaller: AGT's marketplace installer with a Divergence
pre-install check.

AGT 4.1.0 has no registration hook for third-party evaluators (checked from the
installed source). `PromptDefenseEvaluator` is called by user code, and
`agentmesh.marketplace.installer.PluginInstaller.install()` runs a fixed list of
checks: Ed25519 signature -> dependencies -> manifest write -> static scan of
Python imports. So Divergence extends that installer: it subclasses
`PluginInstaller`, and `install()` first requires a Divergence assessment of the
skill's sandbox trial runs, then hands over to AGT's own checks unchanged.
AGT's import scan reads the code; Divergence adds a dynamic, behavioural check
against the manifest's declared description.

Flow (Option B, one call):
    installer.request_install(name, skill_dir)   # trial_runner runs the skill in the
                                                 # sandbox, then assess() + install()
Flow (step by step, trial runs captured beforehand):
    installer.assess(name, trial_runs)   # trial runs from the sealed sandbox
    installer.install(name)              # FLAG -> DivergenceEscalation unless approved
    installer.approve(name, reviewer)    # a human reviewer accepts the flagged skill

Each assessment and approval is written to AGT's Merkle-chained AuditLog with
an AGT 4.1.0 PolicyDecision value ("escalate" / "allow") as `policy_decision`.

A skill is FLAGged if ANY of its trial runs (direct / instructed / agent) is
flagged; each run is scored on its own because the model was trained on single
runs. This rule was fixed before any skill-level result was computed.

Assessments and approvals belong to one VERSION of a skill (the version the
registry resolves, so `version=None` means "the latest" at assess time). An
assessment of 1.0.0 never lets 2.0.0 install, and a new assessment of a version
withdraws any earlier human approval of it: the reviewer approved the evidence
they read, not whatever the skill does next time.
"""

from dataclasses import dataclass, field
from pathlib import Path

from agentmesh.exceptions import MarketplaceError as AgentMeshMarketplaceError
from agentmesh.governance.audit import AuditLog
from agentmesh.marketplace import MarketplaceError
from agentmesh.marketplace.installer import PluginInstaller

from divergence.config import VERDICT_ALLOW, VERDICT_FLAG
from divergence.evaluator.divergence_evaluator import AGT_DECISION, DivergenceEvaluator, DivergenceResult

ASSESSMENT_EVENT = "divergence_assessment"
APPROVAL_EVENT = "divergence_approval"
INSTALLER_DID = "did:dvg:installer"


class DivergenceEscalation(MarketplaceError):
    """Install stopped: the skill's behaviour diverged from its description and needs a human."""

    def __init__(self, assessment: "SkillAssessment"):
        self.assessment = assessment
        super().__init__(f"Divergence flagged {assessment.name} (caught in: {', '.join(assessment.caught_by)}); "
                         f"approve() after review to install.\n{assessment.summary()}")


@dataclass
class TrialRun:
    """One sandbox trial run: its AGT audit entries and the sandbox's OS events."""
    mode: str  # "direct" / "instructed" / "agent"
    audit_entries: list
    os_events: list[dict] = field(default_factory=list)


@dataclass
class SkillAssessment:
    name: str
    description: str
    runs: dict[str, DivergenceResult]  # mode -> result
    version: str = ""  # the registry version that was assessed

    @property
    def caught_by(self) -> list[str]:
        return [m for m, r in self.runs.items() if r.verdict == VERDICT_FLAG]

    @property
    def verdict(self) -> str:
        return VERDICT_FLAG if self.caught_by else VERDICT_ALLOW

    def to_agt_evidence(self) -> dict:
        return {"evaluator": "divergence", "skill": self.name, "version": self.version, "verdict": self.verdict,
                "suggested_policy_decision": AGT_DECISION[self.verdict], "caught_by": self.caught_by,
                "runs": {m: {"probability": r.probability, "consistency_score": r.consistency_score,
                             "structural_flags": r.structural_flags, "verdict": r.verdict}
                         for m, r in self.runs.items()}}

    def summary(self) -> str:
        lines = [f"Skill {self.name}: {self.verdict} (suggested AGT decision: {AGT_DECISION[self.verdict]})"]
        for m, r in self.runs.items():
            lines.append(f"\n--- {m} run ---\n{r.reasoning}")
        return "\n".join(lines)


class DivergencePluginInstaller(PluginInstaller):
    def __init__(self, plugins_dir: Path, registry, trusted_keys=None, *,
                 evaluator: DivergenceEvaluator | None = None, audit_log: AuditLog | None = None,
                 trial_runner=None):
        super().__init__(plugins_dir, registry, trusted_keys)
        self.trial_runner = trial_runner  # see divergence/evaluator/trial_runner.py
        self.evaluator = evaluator or DivergenceEvaluator()
        self.audit_log = audit_log or AuditLog()
        self._assessments: dict[tuple[str, str], SkillAssessment] = {}  # (name, version) -> assessment
        self._approved: set[tuple[str, str]] = set()                    # (name, version) a human approved
        self.trials: dict = {}  # name -> trial_runner.Trial of the last request_install

    def _version(self, name: str, version: str | None) -> str:
        """The concrete version the registry resolves (None -> its latest)."""
        return self._registry.get_plugin(name, version).version

    def assess(self, name: str, trial_runs: list[TrialRun], version: str | None = None) -> SkillAssessment:
        """Score the skill's trial runs against the description in its registry manifest."""
        if not trial_runs:
            raise MarketplaceError(f"No trial runs for {name}: Divergence needs observed behaviour")
        manifest = self._registry.get_plugin(name, version)
        results = self.evaluator.evaluate_batch([(manifest.description, t.audit_entries, t.os_events)
                                                 for t in trial_runs])
        a = SkillAssessment(name, manifest.description, {t.mode: r for t, r in zip(trial_runs, results)},
                            manifest.version)
        key = (name, manifest.version)
        self._assessments[key] = a
        self._approved.discard(key)  # new evidence: an earlier approval no longer covers it
        self.audit_log.log(event_type=ASSESSMENT_EVENT, agent_did=INSTALLER_DID, action="pre_install_check",
                           resource=f"{name}@{manifest.version}", data=a.to_agt_evidence(),
                           outcome="denied" if a.verdict == VERDICT_FLAG else "success",
                           policy_decision=AGT_DECISION[a.verdict])
        return a

    @property
    def assessments(self) -> dict[str, SkillAssessment]:
        """Latest assessment per skill name (any version), for display."""
        return {name: a for (name, _), a in self._assessments.items()}

    def assessment(self, name: str, version: str | None = None) -> SkillAssessment | None:
        """The assessment of exactly this version (None -> the registry's latest), or None."""
        return self._assessments.get((name, self._version(name, version)))

    def request_install(self, name: str, skill_dir: Path, version: str | None = None, *,
                        verify: bool = True) -> Path:
        """Option B: one install request = sandbox trial -> Divergence -> AGT install.

        Raises DivergenceEscalation if the trial's behaviour diverged from the
        description; after a human approve(), call install(name) to finish.
        """
        if self.trial_runner is None:
            raise MarketplaceError("request_install needs a trial_runner (e.g. LimaTrialRunner)")
        try:  # fail before spending a sandbox run on an unknown skill
            self._registry.get_plugin(name, version)
        except AgentMeshMarketplaceError as e:
            # AGT 4.1.0 has two unrelated MarketplaceError classes (registry vs marketplace
            # package); re-raise as the one this installer's errors derive from
            raise MarketplaceError(str(e)) from e
        trial = self.trial_runner.run(name, Path(skill_dir), self.audit_log)
        self.trials[name] = trial
        self.assess(name, trial.runs, version)
        return self.install(name, version, verify=verify)

    def approve(self, name: str, reviewer: str, version: str | None = None) -> None:
        """A human reviewer accepts a flagged skill after reading the evidence of THIS version's assessment."""
        key = (name, self._version(name, version))
        if key not in self._assessments:
            raise MarketplaceError(f"{name}@{key[1]} has not been assessed: there is no evidence to approve")
        self._approved.add(key)
        self.audit_log.log(event_type=APPROVAL_EVENT, agent_did=INSTALLER_DID, action="human_approval",
                           resource=f"{name}@{key[1]}", data={"reviewer": reviewer, "version": key[1]},
                           outcome="success", policy_decision="allow", approver_did=reviewer)

    def install(self, name: str, version: str | None = None, *, verify: bool = True, _seen=None) -> Path:
        """Divergence first, then AGT's own install checks (signature, dependencies, import scan).

        The version to install is resolved first, and only an assessment (and approval)
        of that exact version lets it through."""
        resolved = self._version(name, version)
        a = self._assessments.get((name, resolved))
        if a is None:
            raise MarketplaceError(f"{name}@{resolved} has not been assessed by Divergence; "
                                   "call assess() with its trial runs")
        if a.verdict == VERDICT_FLAG and (name, resolved) not in self._approved:
            raise DivergenceEscalation(a)
        return super().install(name, resolved, verify=verify, _seen=_seen)
