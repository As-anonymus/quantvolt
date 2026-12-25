"""Password hashing, sessions, encrypted credentials and the audit trail."""
import hashlib
import hmac
import json
import os
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from .config import config
from .db import session
from .models import AuditLog, AuthSession, BrokerConnection, User

KEY_FILE = config.data_dir / "secret.key"


def _fernet() -> Fernet:
    if not KEY_FILE.exists():
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(KEY_FILE.read_bytes())


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26).hex()}"


def verify_password(pw: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=2**26).hex()
    return hmac.compare_digest(got, digest)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def open_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with session() as s:
        s.query(AuthSession).filter(AuthSession.expires_at < time.time()).delete()
        s.add(AuthSession(token_hash=_digest(token), user_id=user_id, expires_at=int(time.time()) + config.session_hours * 3600))
    return token


def session_user(token: str | None) -> User | None:
    if not token:
        return None
    with session() as s:
        row = s.get(AuthSession, _digest(token))
        return s.get(User, row.user_id) if row and row.expires_at > time.time() else None


def close_session(token: str | None):
    if token:
        with session() as s:
            if row := s.get(AuthSession, _digest(token)):
                s.delete(row)


def save_secrets(provider: str, values: dict):
    with session() as s:
        s.merge(BrokerConnection(provider=provider, secrets=_fernet().encrypt(json.dumps(values).encode()).decode(),
                                 status="UNVERIFIED", detail=""))


def load_secrets(provider: str) -> dict:
    with session() as s:
        row = s.get(BrokerConnection, provider)
    if not row:
        return {}
    try:
        return json.loads(_fernet().decrypt(row.secrets.encode()))
    except InvalidToken:
        set_status(provider, "ERROR", "Saved credentials cannot be decrypted. Enter them again.")
        return {}


def set_status(provider: str, status: str, detail: str = ""):
    with session() as s:
        if row := s.get(BrokerConnection, provider):
            row.status, row.detail = status, detail


def audit(actor: str, action: str, **detail):
    with session() as s:
        s.add(AuditLog(actor=actor, action=action, detail=detail))
