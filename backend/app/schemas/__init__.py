from __future__ import annotations
from datetime import date, datetime
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator, create_model
from sqlalchemy import Boolean, Date, DateTime, Float, Integer, Numeric, String, Text, Time
from app.models import MODEL_REGISTRY

class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra='forbid')

class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r'^[A-Za-z0-9_.-]+$', examples=['patient_001'])
    email: EmailStr
    password: str = Field(min_length=10, max_length=128, description='At least 10 characters')
    full_name: str = Field(min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=24, pattern=r'^\+?[0-9 ()-]{7,24}$')

class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = 'bearer'
    expires_in: int

class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)

class UserResponse(ORMModel):
    id: int
    username: str
    email: EmailStr
    full_name: str
    phone: str | None = None
    is_active: bool
    is_superuser: bool
    roles: list[str] = Field(default_factory=list)
    is_impersonating: bool = False
    impersonated_by: str | None = None
    impersonation_session_id: int | None = None

class PatientCreate(BaseModel):
    mrn: str = Field(min_length=4, max_length=24, pattern=r'^[A-Z0-9-]+$', description='Medical record number')
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    date_of_birth: date | None = None
    sex: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=24, pattern=r'^\+?[0-9 ()-]{7,24}$')
    email: EmailStr | None = None
    blood_type: str | None = Field(default=None, pattern=r'^(A\+|A-|B\+|B-|AB\+|AB-|O\+|O-)$')
    preferred_language: str = Field(default='English', max_length=40)
    notes: str | None = None

class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    date_of_birth: date | None = None
    sex: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=24, pattern=r'^\+?[0-9 ()-]{7,24}$')
    email: EmailStr | None = None
    blood_type: str | None = Field(default=None, pattern=r'^(A\+|A-|B\+|B-|AB\+|AB-|O\+|O-)$')
    preferred_language: str | None = Field(default=None, max_length=40)
    notes: str | None = None
    is_active: bool | None = None

class PatientResponse(ORMModel):
    id: int
    mrn: str
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    sex: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    blood_type: str | None = None
    preferred_language: str
    is_active: bool

class AppointmentCreate(BaseModel):
    patient_id: int = Field(gt=0)
    doctor_id: int = Field(gt=0)
    appointment_type_id: int = Field(gt=0)
    room_id: int | None = Field(default=None, gt=0)
    starts_at: datetime
    ends_at: datetime
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode='after')
    def validate_times(self):
        if self.ends_at <= self.starts_at: raise ValueError('ends_at must be after starts_at')
        if self.starts_at <= datetime.now(self.starts_at.tzinfo): raise ValueError('appointments must be scheduled in the future')
        return self

class AppointmentUpdate(BaseModel):
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    room_id: int | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=500)

class AppointmentStatusUpdate(BaseModel):
    status: str = Field(pattern=r'^(confirmed|checked_in|completed|cancelled|no_show)$')
    note: str | None = Field(default=None, max_length=255)

class AppointmentResponse(ORMModel):
    id: int
    patient_id: int
    doctor_id: int
    appointment_type_id: int
    room_id: int | None
    starts_at: datetime
    ends_at: datetime
    status: str
    reason: str | None
    reminder_sent: bool
    no_show: bool

class VitalSignCreate(BaseModel):
    encounter_id: int = Field(gt=0)
    recorded_by_id: int = Field(gt=0)
    recorded_at: datetime
    temperature_c: float | None = Field(default=None, ge=25, le=45)
    heart_rate_bpm: int | None = Field(default=None, ge=20, le=250)
    respiratory_rate: int | None = Field(default=None, ge=4, le=80)
    systolic_bp: int | None = Field(default=None, ge=40, le=300)
    diastolic_bp: int | None = Field(default=None, ge=20, le=200)
    spo2_pct: float | None = Field(default=None, ge=0, le=100)
    weight_kg: float | None = Field(default=None, gt=0, le=500)
    height_cm: float | None = Field(default=None, gt=0, le=270)

class PredictionInput(BaseModel):
    patient_id: int = Field(gt=0)
    prediction_type: str = Field(pattern=r'^(no_show|readmission)$')
    features: dict[str, float | int | bool | str] = Field(min_length=1)

# Metadata-driven CRUD schemas are generated per registered SQLAlchemy resource.
# Core resources above keep stricter domain validation; generated types ensure the
# generic admin console also validates resource shape and rejects unknown fields.
SCHEMA_REGISTRY: dict[str, dict[str, type[BaseModel]]] = {}

def _column_annotation(column):
    typ = column.type
    if isinstance(typ, (Integer,)): py_type = int
    elif isinstance(typ, (Float, Numeric)): py_type = float
    elif isinstance(typ, Boolean): py_type = bool
    elif isinstance(typ, DateTime): py_type = datetime
    elif isinstance(typ, Date): py_type = date
    elif isinstance(typ, Time):
        from datetime import time
        py_type = time
    elif isinstance(typ, (String, Text)): py_type = str
    else: py_type = Any
    return py_type

for model_key, model in MODEL_REGISTRY.items():
    table = model.__table__
    create_fields = {}
    update_fields = {}
    response_fields = {}
    for column in table.columns:
        name = column.name
        if name in {'id','created_at','updated_at','deleted_at','hashed_password'}:
            if name == 'id': response_fields[name] = (int, ...)
            elif name in {'created_at','updated_at'}: response_fields[name] = (datetime, ...)
            continue
        if name == 'hashed_password': continue
        annotation = _column_annotation(column)
        optional_annotation = Optional[annotation]
        default_value = ... if not column.nullable and column.default is None and column.server_default is None else None
        create_fields[name] = (optional_annotation, Field(default=default_value, description=f'{name.replace("_", " ").capitalize()} for {table.name}.'))
        update_fields[name] = (optional_annotation, Field(default=None, description=f'Updated {name.replace("_", " ")}.'))
        if name in {'clinic_id'}:
            response_fields[name] = (int | None, None)
        else:
            response_fields[name] = (optional_annotation, None)
    # Add id and timestamps to response schemas.
    response_fields.update({'id': (int, ...), 'created_at': (datetime, ...), 'updated_at': (datetime, ...)})
    camel = model_key
    Create = create_model(f'{camel}Create', __config__=ConfigDict(extra='forbid'), **create_fields)
    Update = create_model(f'{camel}Update', __config__=ConfigDict(extra='forbid'), **update_fields)
    Response = create_model(f'{camel}Response', __config__=ConfigDict(from_attributes=True), **response_fields)
    SCHEMA_REGISTRY[table.name] = {'create': Create, 'update': Update, 'response': Response}
    # Keep explicitly-authored domain schemas (PatientCreate, AppointmentCreate,
    # UserResponse, etc.) as the public request/response classes. The generated
    # types remain available in SCHEMA_REGISTRY for generic admin CRUD.
    globals().setdefault(Create.__name__, Create)
    globals().setdefault(Update.__name__, Update)
    globals().setdefault(Response.__name__, Response)
