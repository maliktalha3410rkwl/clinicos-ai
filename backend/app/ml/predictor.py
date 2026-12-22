from __future__ import annotations
from pathlib import Path
from typing import Any
import joblib
import numpy as np
from app.ml.train_model import ARTIFACT_DIR, train_all

_CACHE: dict[str,dict] = {}
DISCLAIMER = 'Decision support only; this prediction is not a diagnosis and must not replace clinical judgment.'

def load_models(force: bool = False):
    if force: _CACHE.clear()
    if not any((ARTIFACT_DIR/f'{task}_model.joblib').exists() for task in ('no_show','readmission')):
        train_all()
    for task in ('no_show','readmission'):
        path=ARTIFACT_DIR/f'{task}_model.joblib'
        if path.exists() and (force or task not in _CACHE): _CACHE[task]=joblib.load(path)
    return _CACHE

def predict(task: str, features: dict[str,Any], medium_threshold: float = .35, high_threshold: float = .70) -> dict:
    if task not in {'no_show','readmission'}: raise ValueError('Unsupported prediction task')
    loaded=load_models().get(task)
    if not loaded: raise RuntimeError(f'{task} model is not available')
    names=loaded['features']; missing=[name for name in names if name not in features]
    if missing: raise ValueError(f'Missing required features: {", ".join(missing)}')
    vector=np.array([[float(features[name]) for name in names]],dtype=float)
    model=loaded['model']; probability=float(model.predict_proba(vector)[0,1])
    tier='high' if probability >= high_threshold else 'medium' if probability >= medium_threshold else 'low'
    classifier=model.named_steps['classifier']
    importances=getattr(classifier,'feature_importances_',np.zeros(len(names)))
    explanation=sorted([{'feature':name,'importance':float(weight),'value':float(vector[0,i])}
                        for i,(name,weight) in enumerate(zip(names,importances))],key=lambda x:x['importance'],reverse=True)[:5]
    try:
        import shap
        explainer=shap.TreeExplainer(classifier)
        values=explainer.shap_values(vector)
        if isinstance(values,list): vals=np.asarray(values[-1]).reshape(-1)
        else:
            arr=np.asarray(values)
            vals=arr.reshape(-1) if arr.ndim==2 else arr[0,:,1].reshape(-1)
        explanation=sorted([{'feature':name,'contribution':float(vals[i]),'value':float(vector[0,i])}
                            for i,name in enumerate(names)],key=lambda x:abs(x.get('contribution',0)),reverse=True)[:5]
    except Exception:
        pass
    return {'risk_probability':round(probability,6),'risk_tier':tier,'predicted_flag':bool(probability>=.5),
            'explanation':explanation,'disclaimer':DISCLAIMER,'model_metrics':loaded.get('metrics',{})}
