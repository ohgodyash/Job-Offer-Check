"""Frozen text scorers. Fall back to the baseline when an optional export is missing."""

import json
import os
from pathlib import Path
from scipy.special import expit

from ml.baseline import DEFAULT_MODEL, normalize, score_text
from ml.distilbert import DEFAULT_EXPORT, score_export


def transformer(text, export):
    try:
        return score_export(text, export)
    except ImportError:
        from ml.portable import score

        return score(text, export)


def screen(text, requested=None):
    requested = requested or os.getenv("TEXT_MODEL", "baseline")
    if not normalize(text):
        return None
    base_path = Path(os.getenv("BASELINE_MODEL_PATH", str(DEFAULT_MODEL)))
    export = Path(os.getenv("DISTILBERT_MODEL_PATH", str(DEFAULT_EXPORT)))
    if requested in ("distilbert", "stack"):
        try:
            p, flag = transformer(text, export)
            if requested == "distilbert":
                return p, flag, requested
            if export != DEFAULT_EXPORT or base_path != DEFAULT_MODEL:
                raise ValueError("Stack needs both frozen exports")
            from ml.train_stack import features, TARGET

            meta = json.loads(TARGET.read_text())
            baseline = score_text(text, base_path)
            if baseline is None:
                return p, flag, "distilbert"
            pred = float(
                expit(
                    features([baseline[0], p]) @ meta["coefficients"]
                    + meta["intercept"]
                )
            )
            return pred, pred >= meta["threshold"], "stack"
        except Exception:
            # Local transformer dependencies can raise native loader exceptions.
            pass
    baseline = score_text(text, base_path)
    if baseline is not None:
        return (*baseline, "baseline")
    return None
