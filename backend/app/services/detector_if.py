"""Isolation Forest anomaly detector with warm-up and periodic refit on normal points."""
import numpy as np
from sklearn.ensemble import IsolationForest

from ..config import IF_REFIT_EVERY


class IFDetector:
    def __init__(self, seed=42):
        self.seed = seed
        self.model = None
        self.pending = []

    def is_trained(self):
        return self.model is not None

    def fit(self, X):
        arr = np.asarray(X, dtype=float)
        if arr.ndim != 2 or arr.shape[0] < 10:
            return False
        self.model = IsolationForest(
            n_estimators=100, contamination=0.02, random_state=self.seed
        )
        self.model.fit(arr)
        self.pending = []
        return True

    def score(self, x):
        if self.model is None:
            return None
        arr = np.asarray(x, dtype=float).reshape(1, -1)
        return float(self.model.decision_function(arr)[0])

    def observe(self, x, anomalous):
        """Collect normal points after training; refit every IF_REFIT_EVERY normal points."""
        if self.model is None or anomalous:
            return False
        self.pending.append(list(x))
        if len(self.pending) >= IF_REFIT_EVERY:
            return self.fit(self.pending[-300:])
        return False
