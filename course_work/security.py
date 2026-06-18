from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from course_work.config import get_settings


password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(user_id: UUID) -> str:
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "exp": expires_at}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        # Decode without verification first to check if aud claim exists
        unverified = jwt.decode(token, options={"verify_signature": False})
        aud = unverified.get("aud")
    except Exception:
        aud = None

    decode_kwargs = {
        "jwt": token,
        "key": settings.jwt_secret_key,
        "algorithms": [settings.jwt_algorithm],
    }
    if aud:
        decode_kwargs["audience"] = aud
    else:
        decode_kwargs["options"] = {"verify_aud": False}

    return jwt.decode(**decode_kwargs)
