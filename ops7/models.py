"""Per-minute forecast comparison. Anomaly scores have no action authority."""

import hashlib
import pickle

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .signals import NAMES

CANDIDATES = ("drain","logistic","boosting")
METHODS = ("never",*CANDIDATES,"mad","isolation")
VERSION = ("delay-300-600-v1",sklearn.__version__,NAMES)


def _matrix(rows, fill=None):
    raw = np.asarray([[r[k] for k in NAMES] for r in rows],dtype=float)
    missing = ~np.isfinite(raw)
    if fill is None:
        fill = np.array([np.median(v[np.isfinite(v)]) if np.isfinite(v).any() else 0 for v in raw.T])
    return np.column_stack((np.where(missing,fill,raw),missing)),fill


def _training_rows(group, split):
    if any(run["split"] != split for run in group):
        raise ValueError("Forbidden partition")
    return [(r["features"],r["label"]) for run in group for r in run["rows"]
            if r["features"] and r["label"] in (0,1)]


def fit_candidates(train, calibration):
    fitted = dict(version=VERSION,models={},calibrators={},rate=None,disabled={})
    rows = _training_rows(train,"train")
    cal = _training_rows(calibration,"calibration")
    if not rows:
        fitted["disabled"]["training"] = "no eligible features"
        return fitted
    x,fill = _matrix([f for f,_ in rows])
    y = np.array([label for _,label in rows])
    fitted.update(fill=fill,rate=float(y.mean()),training_ticks=len(y))
    positive = {run["seed"] for run in calibration if any(
        r["features"] and r["label"]==1 for r in run["rows"])}
    fitted["calibration_positive_runs"] = len(positive)
    calibrate = len(positive)>=20 and len({label for _,label in cal})==2
    if calibrate:
        xc,_ = _matrix([f for f,_ in cal],fill)
        yc = [label for _,label in cal]
    with threadpool_limits(limits=1):
        if (y==0).any():
            fitted["models"]["isolation"] = IsolationForest(n_estimators=100,random_state=42,n_jobs=1).fit(x[y==0])
        if len(np.unique(y))<2:
            fitted["disabled"]["supervised"] = "one class"
            return fitted
        for name,model in (
            ("logistic",make_pipeline(StandardScaler(),LogisticRegression(C=1,max_iter=1000))),
            ("boosting",HistGradientBoostingClassifier(max_depth=3,max_iter=100,learning_rate=.05,
                                                       early_stopping=False,random_state=42)),
        ):
            fitted["models"][name] = model.fit(x,y)
            if calibrate:
                fitted["calibrators"][name] = LogisticRegression().fit(model.decision_function(xc)[:,None],yc)
    return fitted


def predict(fitted, rows, methods=METHODS):
    if fitted["version"] != VERSION:
        raise ValueError("Feature or model version mismatch")
    output = [dict.fromkeys(METHODS) | {"probabilities":{}} for _ in rows]
    valid = [i for i,f in enumerate(rows) if f and all(f[k] is None or np.isfinite(f[k]) for k in NAMES)]
    for i in valid:
        f = rows[i]
        output[i]["mad"] = f["mad"]
        if f["net_300"]>0:
            output[i]["drain"] = f["depth"]/max(f["completions_300"]/300,.01)
    if not valid or not fitted["models"]:
        return output
    x,_ = _matrix([rows[i] for i in valid],fitted["fill"])
    for name,model in fitted["models"].items():
        if name not in methods:
            continue
        margins = -model.score_samples(x) if name=="isolation" else model.decision_function(x)
        calibrator = fitted["calibrators"].get(name)
        probs = calibrator.predict_proba(margins[:,None])[:,1] if calibrator else None
        for pos,i in enumerate(valid):
            if np.isfinite(margins[pos]):
                output[i][name] = float(margins[pos])
                if probs is not None:
                    output[i]["probabilities"][name] = float(probs[pos])
    return output


def load_verified(path, expected):
    if path.name!="models.pkl" or path.is_symlink():
        raise ValueError("Expected local model bundle")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("Model digest mismatch")
    model = pickle.loads(raw)
    if model["version"] != VERSION:
        raise ValueError("Model version mismatch")
    return model
