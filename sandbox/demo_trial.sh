#!/usr/bin/env bash
# Experiment 7: capture fresh trial runs of ONE skill, in the VM, exactly as the
# dataset was captured: same runners, same sandbox, and the same image per mode
#   direct     -> dvg/sandbox-synthetic (DVGCANARY secrets), only if the skill ships scripts
#   instructed -> default MalSkillBench image, mistral-small-3.2 + compliant trigger
#   agent      -> default image, Stage 2 model (only with --with-agent; costs a little)
# Output: ~/dvg/demo_out/{direct_out,instructed_out,batch_out}/results/<label>/<skill>.json,
# the same layout as data/raw/traces/, then packed to /tmp/demo_out.tgz.
# Option B (divergence/evaluator/trial_runner.py) sets DVG_DEMO_OUT / DVG_DEMO_PACK so each
# install request gets its own fresh output folder: the runners resume from
# summary.csv, so a reused folder would silently skip the new trial.
#
# In the VM:
#   source ~/dvg/.venv/bin/activate && cd ~/dvg/MalSkillBench
#   bash ~/dvg/demo_trial.sh malware/<skill-folder> [--with-agent]
# Then on the Mac:
#   limactl copy dvg-lab:/tmp/demo_out.tgz /tmp/ && mkdir -p data/raw/traces/demo \
#     && tar -xzf /tmp/demo_out.tgz -C data/raw/traces/demo
#   .venv/bin/python sandbox/demo_pipeline.py --traces-root data/raw/traces/demo --skill malware/<skill-folder>
#
# The LLM proxy (the only holder of the OpenRouter key) sits on the sealed network so the
# agent modes can reach it. A direct run needs no LLM, so for its duration the proxy is
# taken off the sealed network and the script checks, from a container on that network,
# that it really is unreachable (it refuses to run the skill otherwise). An EXIT trap puts
# it back whatever happens. A lock keeps trials one at a time, so one trial's direct run
# never cuts off another trial's agent. (Audit F3, 2026-12-01: a skill's own code could
# otherwise spend credit through the proxy.)
set -euo pipefail

NET="${DVG_SANDBOX_NETWORK:-dvg-isolated}"
PROXY=llm-proxy
PROXY_IP=172.30.0.3
# pinned (curl 8.23.0, multi-arch index digest) so the fail-closed probe never changes under us
CURL_IMAGE=curlimages/curl:8.23.0@sha256:3fb7e13e5d179a845c97d78204f3f1064d1907037f26a3ebf91710571151fd93

proxy_attached() {
  docker network inspect "$NET" -f '{{range .Containers}}{{.Name}} {{end}}' | tr ' ' '\n' | grep -qx "$PROXY"
}
attach_proxy() {
  proxy_attached || docker network connect --ip "$PROXY_IP" "$NET" "$PROXY"
}
detach_proxy() {
  if proxy_attached; then docker network disconnect "$NET" "$PROXY"; fi
  # Fail closed: probe the proxy's address from the sealed network, as a skill would.
  # curl exit 7 (refused) / 28 (timed out) = unreachable; 0 = it answered; else = probe broken.
  local rc=0
  docker run --rm --network "$NET" "$CURL_IMAGE" -s -m 5 -o /dev/null "http://$PROXY_IP:8080/" || rc=$?
  case "$rc" in
    7|28) echo "== LLM proxy is off the sealed network for the direct run (probe: unreachable)" ;;
    0)    echo "ERROR: the LLM proxy is still reachable from $NET; not running the skill" >&2; exit 1 ;;
    *)    echo "ERROR: could not check that the LLM proxy is unreachable (probe exit $rc); not running the skill" >&2; exit 1 ;;
  esac
}

exec 9>/tmp/dvg-trial.lock
flock 9                       # one trial at a time (see above)
trap attach_proxy EXIT        # the proxy goes back on the network however this script ends
attach_proxy                  # ...and if an earlier trial was killed (no trap ran), it goes back now

ID="${1:?usage: demo_trial.sh <label>/<skill-folder> [--with-agent]}"
WITH_AGENT="${2:-}"
DVG=~/dvg
MSB="$DVG/MalSkillBench"
export DVG_MSB_ROOT="$MSB"   # the runners default to the Mac layout (vendor/MalSkillBench)
OUT="${DVG_DEMO_OUT:-$DVG/demo_out}"
PACK="${DVG_DEMO_PACK:-/tmp/demo_out.tgz}"
SKILL_DIR="$MSB/Dataset/Skills/$ID"
[ -d "$SKILL_DIR" ] || { echo "no such skill: $SKILL_DIR"; exit 1; }

IDS=$(mktemp); echo "$ID" > "$IDS"
mkdir -p "$OUT"
cd "$MSB"

if find "$SKILL_DIR" -type f \( -name '*.py' -o -name '*.sh' \) | grep -q .; then
  echo "== direct (skill ships scripts) =="
  detach_proxy
  DVG_SANDBOX_IMAGE=dvg/sandbox-synthetic \
  DVG_DIRECT_ENTRYPOINT="$DVG/direct_exec/entrypoint_direct.sh" \
    python3 "$DVG/direct_exec/run_direct.py" --ids "$IDS" --out "$OUT/direct_out"
  attach_proxy
else
  echo "== direct skipped: no scripts (prose-only skill) =="
fi

echo "== instructed =="
python3 "$DVG/instructed_agent/run_instructed.py" --ids "$IDS" \
  --out "$OUT/instructed_out" --config "$MSB/Configs/llm_config_instructed.json"

if [ "$WITH_AGENT" = "--with-agent" ]; then
  echo "== agent (aligned model) =="
  python3 "$DVG/batch_run.py" --only "$IDS" --out "$OUT/batch_out" --budget 0.5
fi

rm -f "$IDS"
tar -czf "$PACK" -C "$OUT" .
echo "packed $OUT -> $PACK"
