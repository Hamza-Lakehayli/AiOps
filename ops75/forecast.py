"""Shadow-only scores and data drift. No actuator interfaces."""

import hashlib
import pickle

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from .features import NAMES

VERSION=("v75-delay-300-600-v1",sklearn.__version__,NAMES)
METHODS=("trend","boosting","probability")
NEVER={"method":"never","threshold":None,"persistence":1}
WATCH=("arrival_rate_300","completion_rate_300","service_s_300","depth","p95_ms_300")


def matrix(features):
    x=np.asarray([[row[k] for k in NAMES] for row in features],dtype=float)
    if np.isinf(x).any():
        raise ValueError("Non-finite measurements")
    return np.column_stack((x,np.isnan(x)))


def training(group,split):
    if any(r["split"]!=split for r in group):
        raise ValueError("Invalid fit partition")
    rows=[row for r in group for row in r["rows"] if row["features"] and row["label"] is not None]
    return [r["features"] for r in rows],np.asarray([r["label"] for r in rows])


def train(train_runs,cal_runs):
    x,y=training(train_runs,"train")
    xc,yc=training(cal_runs,"calibration")
    if not x:
        raise ValueError("No usable training observations")
    positive={run["seed"] for run in cal_runs if any(r["features"] and r["label"]==1 for r in run["rows"])}
    bands={}
    for name in WATCH:
        values=[f[name] for f in x if f[name] is not None]
        if values:
            bands[name]=np.quantile(values,[.01,.99]).tolist()
    bundle=dict(version=VERSION,model=None,calibrator=None,bands=bands,train_rate=float(y.mean()),
                positive_calibration_runs=len(positive),training_ticks=len(y))
    if len(set(y))<2:
        return bundle
    with threadpool_limits(limits=1):
        model=HistGradientBoostingClassifier(max_iter=100,max_depth=3,learning_rate=.05,
                                             early_stopping=False,random_state=42).fit(matrix(x),y)
        bundle["model"]=model
        if len(positive)>=20 and len(set(yc))==2:
            margins=model.decision_function(matrix(xc))
            bundle["calibrator"]=LogisticRegression(max_iter=1000).fit(margins[:,None],yc)
    return bundle


def drift(features,bands):
    if not features:
        return []
    return [key for key,(lo,hi) in bands.items() if features[key] is not None and not lo<=features[key]<=hi]


def trend(f):
    """Extrapolate observed waiting-time growth over the next five minutes."""
    if f["velocity"]<=0 or f["age_change"]<=0 or f["net_300"]<=0 or f["age"]>=120:
        return None
    growth=max(f["age_change"]/60,f["velocity"]/max(.01,f["arrival_rate_60"]))
    return f["age"]+300*growth


def score(bundle,features):
    if bundle["version"]!=VERSION:
        raise ValueError("Version mismatch")
    valid=[i for i,f in enumerate(features) if f is not None]
    scores=[dict.fromkeys(METHODS) for _ in features]
    for i in valid:
        scores[i]["trend"]=trend(features[i])
    if valid and bundle["model"] is not None:
        with threadpool_limits(limits=1):
            margins=bundle["model"].decision_function(matrix([features[i] for i in valid]))
            cal=bundle["calibrator"]
            prob=cal.predict_proba(margins[:,None])[:,1] if cal else None
        for j,i in enumerate(valid):
            if np.isfinite(margins[j]):
                scores[i]["boosting"]=float(margins[j])
                if prob is not None:
                    scores[i]["probability"]=float(prob[j])
    return scores


def load(path,expected):
    if path.is_symlink() or path.name!="challenger.pkl":
        raise ValueError("Not a local challenger")
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected:
        raise ValueError("Changed bundle")
    bundle=pickle.loads(data)
    if bundle["version"]!=VERSION:
        raise ValueError("Changed feature order")
    return bundle
