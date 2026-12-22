from __future__ import annotations
from datetime import datetime, timedelta, timezone
import hashlib, hmac, secrets
import jwt
from app.core.config import settings

try:
    from passlib.context import CryptContext
    _pwd = CryptContext(schemes=['bcrypt'], deprecated='auto')
except Exception:  # local fallback for offline test environments; install requirements for bcrypt
    _pwd = None

def hash_password(password: str) -> str:
    if _pwd:
        return _pwd.hash(password)
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 310_000).hex()
    return f'pbkdf2_sha256${salt}${derived}'

def verify_password(password: str, hashed: str) -> bool:
    if hashed.startswith('pbkdf2_sha256$'):
        try:
            _, salt, expected = hashed.split('$', 2)
            actual = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 310_000).hex()
            return hmac.compare_digest(actual, expected)
        except ValueError:
            return False
    return bool(_pwd and _pwd.verify(password, hashed))

def create_access_token(subject: str, extra: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {'sub': subject, 'type': 'access', 'iat': now, 'exp': now + timedelta(minutes=settings.access_token_minutes)}
    if extra: payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)

def create_refresh_token(subject: str) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=settings.refresh_token_days)
    token = jwt.encode({'sub': subject, 'type': 'refresh', 'iat': now, 'exp': expires, 'jti': secrets.token_urlsafe(20)}, settings.secret_key, algorithm=settings.algorithm)
    return token, expires

def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])

def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
