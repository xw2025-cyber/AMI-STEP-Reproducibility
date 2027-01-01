import warnings

import numpy as np

SEED=20261209

def expand(X, time, status):
    import numpy as np
    days = np.clip(np.ceil(np.asarray(time) / 24 - 1e-09).astype(int), 1, 7)
    ids = np.repeat(np.arange(len(X)), days)
    d = np.concatenate([np.arange(n) for n in days])
    y = np.zeros(len(ids), dtype=int)
    y[np.cumsum(days) - 1] = status
    return (np.column_stack((X[ids], np.eye(7)[d][:, 1:])), y)

def train_model(X, time, status, C=0.05, l1_ratio=0.25):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.exceptions import ConvergenceWarning
    (lo, hi) = np.nanquantile(X, [0.01, 0.99], axis=0)
    med = np.nanmedian(X, axis=0)
    assert np.isfinite(lo).all() and np.isfinite(hi).all() and np.isfinite(med).all(), 'all missing predictor in training fold'

    def clean(A):
        return np.clip(np.where(np.isnan(A), med, A), lo, hi)
    A = clean(X)
    mu = A.mean(0)
    scale = A.std(0)
    scale[scale < 1e-10] = 1

    def trans(A):
        return np.column_stack(((clean(A) - mu) / scale, np.isnan(A).astype(float)))
    (Z, y) = expand(trans(X), time, status)
    model = LogisticRegression(solver='saga', penalty='elasticnet', l1_ratio=l1_ratio, C=C, max_iter=2500, tol=0.0001, random_state=SEED)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        model.fit(Z, y)
    converged = not any((issubclass(w.category, ConvergenceWarning) for w in caught))
    assert 0 in model.classes_ and 1 in model.classes_

    def predict(A):
        X = trans(A)
        n = len(X)
        S = np.ones(n)
        F = np.zeros(n)
        out = []
        for d in range(7):
            a = np.column_stack((X, np.tile(np.eye(7)[d, 1:], (n, 1))))
            p = model.predict_proba(a)
            F = F + S * p[:, list(model.classes_).index(1)]
            S = S * p[:, list(model.classes_).index(0)]
            out.append(F.copy())
        out = np.column_stack(out)
        assert np.isfinite(out).all() and (out >= -1e-09).all() and (out <= 1 + 1e-09).all() and (np.diff(out, axis=1) >= -1e-10).all()
        return out
    return (predict, {'model': model, 'lo': lo, 'hi': hi, 'median': med, 'mean': mu, 'scale': scale}, converged, int(max(model.n_iter_)))

def outcomes(t, s):
    return ((s[:, None] == 1) & (t[:, None] <= 24 * np.arange(1, 8) + 1e-07)).astype(int)

