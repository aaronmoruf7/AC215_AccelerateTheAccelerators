"""Turn a submitted application into a score out of 100.

Loaded once at startup, not per request: the model is a few megabytes and
unpickling it on every call would make the first thing a founder does the slowest
thing the service ever does.

The bundle on disk is written by `src/model-training/train.py` and carries the
model, the exact column order it was fitted on, and the categories each text
column was fitted with. All three are needed. A category the model never saw maps
to missing rather than silently shifting the encoding -- the same rule training
uses when it aligns the test set.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd

log = logging.getLogger(__name__)

MODEL_DIR = Path(os.environ.get("MODEL_DIR", "/models"))

# Which trained variant to serve. `form` is the one trained on exactly the fields
# the application form collects -- see docs/application-schema.md. Serving a
# variant trained on all 174 GALI columns would mean scoring a row with 150 values
# missing, which is training-serving skew built in on purpose.
MODEL_VARIANT = os.environ.get("MODEL_VARIANT", "form")


@dataclass
class Scorer:
    model: object
    feature_order: list[str]
    categories: dict[str, list]
    variant: str

    @classmethod
    def load(cls, path: Path | None = None) -> "Scorer":
        path = path or (MODEL_DIR / MODEL_VARIANT / "model.joblib")
        bundle = joblib.load(path)
        log.info(
            "loaded model variant=%s features=%d from %s",
            bundle["variant"], len(bundle["feature_order"]), path,
        )
        return cls(
            model=bundle["model"],
            feature_order=bundle["feature_order"],
            categories=bundle.get("categories", {}),
            variant=bundle["variant"],
        )

    def row(self, features: dict[str, object]) -> pd.DataFrame:
        """One application as the single-row frame the model expects.

        Columns the form does not collect come through as missing.
        HistGradientBoosting treats missing as its own branch at each split, which
        is one of the two reasons it was chosen over a model needing imputation.

        A large count here is a warning, not a detail: it means the served model
        was trained on fields the form never asks for.
        """
        data = {name: features.get(name) for name in self.feature_order}
        frame = pd.DataFrame([data], columns=self.feature_order)

        for col, cats in self.categories.items():
            if col in frame.columns:
                frame[col] = pd.Categorical(frame[col], categories=cats)

        absent = [n for n in self.feature_order if features.get(n) is None]
        if absent:
            log.info("scoring with %d/%d features absent", len(absent), len(self.feature_order))
        return frame

    def score(self, features: dict[str, object]) -> int:
        """Survival probability as a score out of 100.

        Out of 100 because that is what the reviewer's queue shows
        (docs/user-flows.md). The probability itself is kept in the logs.
        """
        probability = float(self.model.predict_proba(self.row(features))[0, 1])
        log.info("scored probability=%.4f variant=%s", probability, self.variant)
        return int(round(probability * 100))
