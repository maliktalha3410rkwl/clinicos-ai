from __future__ import annotations
from datetime import datetime, date
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_sync_db
from app.core.dependencies import get_current_user, require_roles, user_roles
from app.core.config import settings
from app.models import (User, Patient, Appointment, Admission, MLModel, MLModelVersion,
    MLPredictionRequest, MLPredictionResult, FeatureSnapshot, RiskAlert, NoShowPrediction,
    ReadmissionPrediction, MedicalHistory, EncounterDiagnosis, PrescriptionItem, VitalSign, SystemSetting, AppointmentReminder, Notification)
from app.schemas import PredictionInput
from app.ml.predictor import predict, load_models, DISCLAIMER
from app.ml.train_model import train_all, ARTIFACT_DIR, NO_SHOW_FEATURES, READMISSION_FEATURES

router=APIRouter(prefix='/ml',tags=['Machine Learning & Risk'])

class BatchPayload(BaseModel):
    items: list[PredictionInput] = Field(min_length=1,max_length=100)

def user_roles_sync(db: Session, user_id: int) -> set[str]:
    from app.models import UserRole, Role
    return set(db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)).all())

def _thresholds(db:Session,user:User):
    medium=settings.ml_threshold_medium; high=settings.ml_threshold_high
    if user.clinic_id:
        rows=db.scalars(select(SystemSetting).where(SystemSetting.clinic_id==user.clinic_id,SystemSetting.key.in_(['ml_threshold_medium','ml_threshold_high']))).all()
        for row in rows:
            try:
                if row.key=='ml_threshold_medium': medium=float(row.value_json)
                elif row.key=='ml_threshold_high': high=float(row.value_json)
            except (TypeError,ValueError): continue
    if not 0 < medium < high < 1: return settings.ml_threshold_medium,settings.ml_threshold_high
    return medium,high

def _persist(db: Session, user: User, patient_id: int, task: str, features: dict[str,Any], result: dict, source_record_id: int | None=None):
    model=db.scalar(select(MLModel).where(MLModel.task==task))
    if not model:
        model=MLModel(name=f'{task.replace("_"," ").title()} Risk Model',task=task,description='Trained on synthetic non-patient data',created_by_id=user.id,clinic_id=user.clinic_id)
        db.add(model); db.flush()
    version=db.scalar(select(MLModelVersion).where(MLModelVersion.model_id==model.id,MLModelVersion.is_production.is_(True)))
    if not version:
        version=MLModelVersion(model_id=model.id,version='1.0.0',artifact_path=str(ARTIFACT_DIR/f'{task}_model.joblib'),
                               metrics_json=result.get('model_metrics'),feature_names=NO_SHOW_FEATURES if task=='no_show' else READMISSION_FEATURES,
                               is_production=True,trained_at=datetime.utcnow(),clinic_id=user.clinic_id)
        db.add(version); db.flush()
    request=MLPredictionRequest(model_version_id=version.id,patient_id=patient_id,requested_by_id=user.id,
        prediction_type=task,source_record_id=source_record_id,requested_at=datetime.utcnow(),clinic_id=user.clinic_id)
    db.add(request); db.flush()
    db.add(FeatureSnapshot(request_id=request.id,features_json=features,feature_schema_version='1.0',clinic_id=user.clinic_id))
    saved=MLPredictionResult(request_id=request.id,risk_probability=result['risk_probability'],risk_tier=result['risk_tier'],
        predicted_flag=result['predicted_flag'],explanation_json=result['explanation'],disclaimer=DISCLAIMER,clinic_id=user.clinic_id)
    db.add(saved); db.flush()
    if result['risk_tier']=='high':
        alert=RiskAlert(patient_id=patient_id,prediction_result_id=saved.id,severity='high',
            message=f'{task.replace("_"," ").title()} risk is high. Review and follow clinical protocol.',clinic_id=user.clinic_id)
        db.add(alert)
    db.commit()
    return {'request_id':request.id,'result_id':saved.id,**result}

@router.post('/predict-risk',summary='Predict no-show or readmission risk (decision support only)')
def predict_risk(payload: PredictionInput, user: User=Depends(require_roles('Super Admin','Admin','Doctor','Nurse')), db: Session=Depends(get_sync_db)):
    medium,high=_thresholds(db,user)
    try: result=predict(payload.prediction_type,payload.features,medium,high)
    except ValueError as exc: raise HTTPException(422,str(exc))
    patient=db.get(Patient,payload.patient_id)
    if not patient or (not user.is_superuser and patient.clinic_id != user.clinic_id): raise HTTPException(404,'Patient not found')
    return _persist(db,user,patient.id,payload.prediction_type,payload.features,result)

@router.post('/predict-risk/batch',summary='Run up to 100 validated predictions')
def predict_batch(payload: BatchPayload,user:User=Depends(require_roles('Super Admin','Admin','Doctor')),db:Session=Depends(get_sync_db)):
    output=[]
    for item in payload.items:
        patient=db.get(Patient,item.patient_id)
        if not patient or (not user.is_superuser and patient.clinic_id != user.clinic_id): raise HTTPException(404,f'Patient {item.patient_id} not found')
        medium,high=_thresholds(db,user)
        try: result=predict(item.prediction_type,item.features,medium,high)
        except ValueError as exc: raise HTTPException(422,str(exc))
        output.append(_persist(db,user,patient.id,item.prediction_type,item.features,result))
    return {'count':len(output),'results':output}

@router.post('/predictions/no-show/{appointment_id}',summary='Score no-show risk for an appointment')
def predict_no_show(appointment_id:int=Path(...,gt=0),user:User=Depends(require_roles('Super Admin','Admin','Doctor','Nurse','Receptionist')),db:Session=Depends(get_sync_db)):
    appointment=db.get(Appointment,appointment_id)
    if not appointment or (not user.is_superuser and appointment.clinic_id != user.clinic_id): raise HTTPException(404,'Appointment not found')
    patient=db.get(Patient,appointment.patient_id)
    appts=db.scalars(select(Appointment).where(Appointment.patient_id==patient.id,Appointment.id!=appointment.id)).all()
    prior_rate=sum(1 for x in appts if x.no_show)/max(1,len(appts))
    age=35
    if patient.date_of_birth: age=max(0,(date.today()-patient.date_of_birth).days//365)
    lead=max(0,(appointment.starts_at.replace(tzinfo=None)-datetime.utcnow()).days)
    features={'lead_time_days':lead,'prior_no_show_rate':prior_rate,'age_years':age,'day_of_week':appointment.starts_at.weekday(),
              'reminder_sent':int(appointment.reminder_sent),'distance_km':0.0,'has_insurance':int(bool(patient.insurance_policies)) if hasattr(patient,'insurance_policies') else 0,
              'appointment_type_code':int(appointment.appointment_type_id%5)}
    medium,high=_thresholds(db,user)
    result=predict('no_show',features,medium,high)
    saved=_persist(db,user,patient.id,'no_show',features,result,appointment.id)
    db.add(NoShowPrediction(appointment_id=appointment.id,prediction_result_id=saved['result_id'],triggered_reminder=saved['risk_tier']=='high',created_at_utc=datetime.utcnow(),clinic_id=user.clinic_id))
    if saved['risk_tier']=='high':
        db.add(AppointmentReminder(appointment_id=appointment.id,channel='sms',scheduled_at=datetime.utcnow(),status='queued',clinic_id=user.clinic_id))
        db.add(Notification(clinic_id=user.clinic_id,patient_id=patient.id,channel='sms',subject='Appointment reminder queued',
            body='An additional appointment reminder has been queued for staff review due to an elevated no-show risk score.',status='queued'))
    db.commit(); return saved

@router.post('/predictions/readmission/{admission_id}',summary='Score 30-day readmission risk for an admission')
def predict_readmission(admission_id:int=Path(...,gt=0),user:User=Depends(require_roles('Super Admin','Admin','Doctor','Nurse')),db:Session=Depends(get_sync_db)):
    admission=db.get(Admission,admission_id)
    if not admission or (not user.is_superuser and admission.clinic_id != user.clinic_id): raise HTTPException(404,'Admission not found')
    patient=db.get(Patient,admission.patient_id)
    age=max(0,(date.today()-patient.date_of_birth).days//365) if patient.date_of_birth else 40
    histories=db.scalars(select(MedicalHistory).where(MedicalHistory.patient_id==patient.id)).all()
    diagnoses=db.scalars(select(EncounterDiagnosis).join(__import__('app.models',fromlist=['Encounter']).Encounter).where(__import__('app.models',fromlist=['Encounter']).Encounter.patient_id==patient.id)).all()
    meds=db.scalars(select(PrescriptionItem).join(__import__('app.models',fromlist=['Prescription']).Prescription).where(__import__('app.models',fromlist=['Prescription']).Prescription.patient_id==patient.id)).all()
    vitals=db.scalars(select(VitalSign).join(__import__('app.models',fromlist=['Encounter']).Encounter).where(__import__('app.models',fromlist=['Encounter']).Encounter.patient_id==patient.id).order_by(VitalSign.recorded_at.desc())).first()
    los=max(0,((admission.discharged_at or datetime.utcnow()).replace(tzinfo=None)-admission.admitted_at.replace(tzinfo=None)).days)
    features={'age_years':age,'prior_admissions':admission.prior_admissions_at_admit,'comorbidity_count':len(histories),
      'length_of_stay_days':los,'diagnoses_count':len(diagnoses),'medication_count':len(meds),
      'systolic_bp':vitals.systolic_bp if vitals and vitals.systolic_bp else 125,'spo2_pct':vitals.spo2_pct if vitals and vitals.spo2_pct else 97.0,
      'creatinine_mg_dl':1.0,'sodium_mmol_l':138.0,'hemoglobin_g_dl':13.0}
    medium,high=_thresholds(db,user)
    result=predict('readmission',features,medium,high)
    saved=_persist(db,user,patient.id,'readmission',features,result,admission.id)
    db.add(ReadmissionPrediction(admission_id=admission.id,prediction_result_id=saved['result_id'],horizon_days=30,created_at_utc=datetime.utcnow(),clinic_id=user.clinic_id))
    db.commit(); return saved

@router.get('/predictions/{patient_id}',summary='Retrieve all stored risk predictions for a patient')
def patient_predictions(patient_id:int=Path(...,gt=0),user:User=Depends(get_current_user),db:Session=Depends(get_sync_db)):
    patient=db.get(Patient,patient_id)
    if not patient or (not user.is_superuser and patient.clinic_id != user.clinic_id): raise HTTPException(404,'Patient not found')
    roles=user_roles_sync(db,user.id)
    if 'Patient' in roles and len(roles)==1 and patient.portal_user_id != user.id: raise HTTPException(404,'Patient not found')
    stmt=select(MLPredictionRequest,MLPredictionResult).join(MLPredictionResult,MLPredictionResult.request_id==MLPredictionRequest.id).where(MLPredictionRequest.patient_id==patient_id)
    if not user.is_superuser: stmt=stmt.where(MLPredictionRequest.clinic_id==user.clinic_id)
    rows=db.execute(stmt.order_by(MLPredictionRequest.requested_at.desc())).all()
    return [{'request_id':req.id,'prediction_type':req.prediction_type,'requested_at':req.requested_at,'risk_probability':res.risk_probability,
             'risk_tier':res.risk_tier,'predicted_flag':res.predicted_flag,'explanation':res.explanation_json,'disclaimer':res.disclaimer} for req,res in rows]

@router.post('/retrain',summary='Retrain synthetic-data risk models (admin only)')
def retrain_models(user:User=Depends(require_roles('Super Admin','Admin')),db:Session=Depends(get_sync_db)):
    metrics=train_all(); load_models(force=True)
    for task in ('no_show','readmission'):
        model=db.scalar(select(MLModel).where(MLModel.task==task))
        if not model:
            model=MLModel(name=f'{task.title()} Risk Model',task=task,description='Synthetic training data only',created_by_id=user.id,clinic_id=user.clinic_id); db.add(model); db.flush()
        old=db.scalars(select(MLModelVersion).where(MLModelVersion.model_id==model.id,MLModelVersion.is_production.is_(True))).all()
        for item in old: item.is_production=False
        version=MLModelVersion(model_id=model.id,version=f'1.0.{int(datetime.utcnow().timestamp())}',artifact_path=str(ARTIFACT_DIR/f'{task}_model.joblib'),
          metrics_json=metrics[task],feature_names=NO_SHOW_FEATURES if task=='no_show' else READMISSION_FEATURES,is_production=True,trained_at=datetime.utcnow(),clinic_id=user.clinic_id)
        db.add(version)
    db.commit(); return {'status':'retrained','metrics':metrics,'training_data':'synthetic_non_patient_data','disclaimer':DISCLAIMER}
