"""Password verification, bearer-token handling, and role-aware dependencies."""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config import (
    ACCESS_TOKEN_MINUTES,
    ALLOWED_ROLES,
    AUTH_SECRET_KEY,
    DEMO_PASSWORD,
    DEMO_ROLE,
    DEMO_USERNAME,
)
from backend.database import get_db
from backend.models import User

_bearer = HTTPBearer(auto_error=False)
_PASSWORD_ITERATIONS = 310_000
_PLACEHOLDER_PASSWORD = "replace-this-password"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PASSWORD_ITERATIONS
    )
    return "pbkdf2_sha256${}${}${}".format(
        _PASSWORD_ITERATIONS,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, encoded_salt, encoded_digest = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iteration_count = int(iterations)
        if not 100_000 <= iteration_count <= 2_000_000:
            return False
        salt = base64.urlsafe_b64decode(encoded_salt.encode("ascii"))
        expected = base64.urlsafe_b64decode(encoded_digest.encode("ascii"))
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iteration_count
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_access_token(username: str, role: str) -> str:
    if not AUTH_SECRET_KEY or AUTH_SECRET_KEY == "replace-with-a-random-secret":
        raise RuntimeError("Set AUTH_SECRET_KEY in the project .env file before login.")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, AUTH_SECRET_KEY, algorithm="HS256")


def initialize_demo_user(db: Session) -> None:
    """Create the configured local demo user only when explicit credentials exist."""
    if (
        not DEMO_USERNAME
        or not DEMO_PASSWORD
        or DEMO_PASSWORD == _PLACEHOLDER_PASSWORD
        or DEMO_ROLE not in ALLOWED_ROLES
    ):
        return
    existing = db.query(User).filter(User.username == DEMO_USERNAME).first()
    if existing is None:
        db.add(
            User(
                username=DEMO_USERNAME,
                password_hash=hash_password(DEMO_PASSWORD),
                role=DEMO_ROLE,
            )
        )
        db.commit()


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        return None
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or not AUTH_SECRET_KEY:
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, AUTH_SECRET_KEY, algorithms=["HS256"])
        username = payload.get("sub")
        if not username:
            raise unauthorized
    except jwt.PyJWTError:
        raise unauthorized
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_roles(*roles: str) -> Callable:
    def role_dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles and user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your role is not permitted to perform this operation.",
            )
        return user

    return role_dependency
