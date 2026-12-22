"""Train synthetic-data ML models. Never use identifiable or real patient data here."""
from __future__ import annotations
import json
from pathlib import Path
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score, precision_score, recall_score, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer

ARTIFACT_DIR = Path(__file__).resolve().parents[2] / 'model_artifacts'
ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

NO_SHOW_FEATURES = ['lead_time_days','prior_no_show_rate','age_years','day_of_week','reminder_sent','distance_km','has_insurance','appointment_type_code']
READMISSION_FEATURES = ['age_years','prior_admissions','comorbidity_count','length_of_stay_days','diagnoses_count','medication_count','systolic_bp','spo2_pct','creatinine_mg_dl','sodium_mmol_l','hemoglobin_g_dl']

def _train(task: str, X: np.ndarray, y: np.ndarray, features: list[str]) -> dict:
    X_train, X_test, y_train, y_test = train_test_split(X,y,test_size=.25,random_state=42,stratify=y)
    model = Pipeline([('imputer',SimpleImputer(strategy='median')),
                      ('classifier',RandomForestClassifier(n_estimators=180,max_depth=8,min_samples_leaf=4,
                                                           random_state=42,class_weight='balanced_subsample'))])
    model.fit(X_train,y_train)
    probs = model.predict_proba(X_test)[:,1]
    preds = (probs >= .5).astype(int)
    metrics = {'roc_auc':float(roc_auc_score(y_test,probs)), 'precision':float(precision_score(y_test,preds,zero_division=0)),
               'recall':float(recall_score(y_test,preds,zero_division=0)), 'confusion_matrix':confusion_matrix(y_test,preds).tolist(),
               'test_samples':int(len(y_test)), 'training_data':'synthetic_non_patient_data', 'features':features}
    joblib.dump({'model':model,'features':features,'metrics':metrics,'task':task}, ARTIFACT_DIR / f'{task}_model.joblib')
    return metrics

def train_all() -> dict:
    rng=np.random.default_rng(42)
    n=6500
    X=np.column_stack([
        rng.integers(0,90,n), rng.beta(1.3,5,n), rng.integers(18,95,n), rng.integers(0,7,n),
        rng.integers(0,2,n), rng.gamma(2.0,5.0,n), rng.integers(0,2,n), rng.integers(0,5,n)
    ]).astype(float)
    z=-2.05 + X[:,0]/34 + X[:,1]*3.4 + (X[:,5]/35) + (X[:,3]==0)*.25 - X[:,4]*.8 - X[:,6]*.25 + (X[:,7]>=3)*.2
    p=1/(1+np.exp(-z)); y=(rng.random(n)<p).astype(int)
    no_show=_train('no_show',X,y,NO_SHOW_FEATURES)

    n=6200
    R=np.column_stack([
        rng.integers(18,96,n),rng.poisson(1.1,n),rng.poisson(2.0,n),rng.gamma(2.2,2.4,n),
        rng.poisson(3.0,n),rng.poisson(4.0,n),rng.normal(128,19,n),rng.normal(96,2.8,n),
        rng.lognormal(.15,.45,n)+.4,rng.normal(138,4,n),rng.normal(13,2.1,n)
    ]).astype(float)
    rz=-5.0 + R[:,0]/38 + R[:,1]*.45 + R[:,2]*.28 + R[:,3]*.15 + R[:,4]*.07 + R[:,5]*.08 + np.maximum(R[:,6]-130,0)*.025 + np.maximum(94-R[:,7],0)*.35 + np.maximum(R[:,8]-1.2,0)*.5 + np.maximum(135-R[:,9],0)*.08 + np.maximum(12-R[:,10],0)*.1
    rp=1/(1+np.exp(-rz)); ry=(rng.random(n)<rp).astype(int)
    readmission=_train('readmission',R,ry,READMISSION_FEATURES)
    all_metrics={'no_show':no_show,'readmission':readmission}
    (ARTIFACT_DIR/'training_metrics.json').write_text(json.dumps(all_metrics,indent=2))
    return all_metrics

if __name__ == '__main__':
    print(json.dumps(train_all(),indent=2))
