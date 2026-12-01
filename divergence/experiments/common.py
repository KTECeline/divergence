"""What the experiments share: the training protocol, calibration, and Exp 1's saved output.

Before 2026-12-01 these lived inside individual experiments (exp3 and exp4 imported
from exp6; exp1 and exp2 each calibrated their own way). Moving them here changes no
result: same functions, same seeds, same hyperparameters.

Order the experiments must run in (each later one reads the saved output of an earlier
one, never re-scores it):
    exp1 -> exp1b, exp1c*, exp1d, exp1e, exp1f, exp2 -> exp2b, exp4, exp5*, exp5a (needs 1c)
    exp6 -> exp3 reuses its protocol (independent output)
    * needs local Ollama
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold

from divergence.calibration.logistic_calibrator import LogisticCalibrator, feature_row
from divergence.config import RANDOM_SEED, RESULTS_DIR
from divergence.data.schema import group_of
from divergence.preprocessing.structural_flags import compute_structural_flags

EPOCHS = 12  # fine-tune budget, as chosen for the main model in notebook 05
EXP1_PREDICTIONS = RESULTS_DIR / "exp1_predictions.csv"


def features(rows: list[dict], scores: np.ndarray) -> np.ndarray:
    """Calibrator input per row: consistency score + the three structural flags."""
    return np.array([feature_row(s, compute_structural_flags(r["description"], r["trace"]))
                     for r, s in zip(rows, scores)])


def calibrate(X_cal, y_cal, X_test) -> np.ndarray:
    """Fit a logistic calibrator (same settings as LogisticCalibrator) on the calibration
    rows, return test probabilities.

    Fits on the arrays exactly as given, dtype included: sklearn fits float32 and float64
    input to slightly different weights (~1e-8), and the saved results were produced that
    way (Exp 1 on the encoder's float32 scores, Exp 2 on float64). Cast before calling to
    choose."""
    m = LogisticRegression(max_iter=1000, random_state=RANDOM_SEED).fit(X_cal, y_cal)
    return m.predict_proba(X_test)[:, 1]


def train_and_predict(train: list[dict], test: list[dict], pretrained, seed: int = RANDOM_SEED):
    """Fine-tune + calibrate on `train` (group split 2:1), return test probabilities for both encoders.

    pretrained: a SentenceTransformer, scored with the same calibration as the fine-tuned one."""
    from divergence.embedding.finetune_setfit import finetune, score  # heavy (torch); only when training

    y = np.array([r["label"] for r in train])
    inner = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=seed)
    ft_idx, cal_idx = next(inner.split(np.zeros(len(train)), y, [group_of(r) for r in train]))
    ft, cal = [train[i] for i in ft_idx], [train[i] for i in cal_idx]
    model, _ = finetune(ft, epochs=EPOCHS, seed=seed)
    out = {}
    for name, enc in (("divergence", model), ("pretrained_flags", pretrained)):
        c = LogisticCalibrator()
        c.fit(features(cal, score(enc, cal)), y[cal_idx])
        out[name] = c.predict_proba(features(test, score(enc, test)))
    return out


def load_exp1_predictions() -> pd.DataFrame:
    """Exp 1's saved per-run predictions; later experiments compare against them."""
    if not EXP1_PREDICTIONS.is_file():
        raise SystemExit(f"{EXP1_PREDICTIONS} is missing: run Experiment 1 first "
                         "(python -m divergence.experiments.exp1_baseline_comparison)")
    return pd.read_csv(EXP1_PREDICTIONS)
