import base64
import hashlib
import hmac
import secrets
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


def create_access_token(user_id: UUID, *, for_set_up_only: bool = False) -> str:
    """A session token. One marked `for_set_up_only` is a set-up session: good for setting up an authenticator only."""
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "exp": expires_at}
    if for_set_up_only:
        payload["set_up"] = True
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def signed_link_key() -> bytes:
    """The key the wiki signs attachment links with.

    Derived from the JWT secret under a label of its own: one secret is
    configured, yet a signed link can never pass for a session token, nor a
    session token for a signed link.
    """
    secret = get_settings().jwt_secret_key.encode()
    return hmac.new(secret, b"attachment signed link", hashlib.sha256).digest()


def authenticator_secret_key() -> bytes:
    """The key the wiki encrypts authenticator secrets with, in the form Fernet takes.

    Derived from the JWT secret under a label of its own, as the key for signed links is.
    """
    secret = get_settings().jwt_secret_key.encode()
    return base64.urlsafe_b64encode(hmac.new(secret, b"authenticator secret", hashlib.sha256).digest())


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"verify_aud": False},
    )


def new_link_token() -> str:
    """A random token for a single-use link sent by email. Only its hash is stored."""
    return secrets.token_urlsafe(32)


def hash_link_token(token: str) -> str:
    """What the database keeps of a link's token: enough to recognise it, not to rebuild the link."""
    return hashlib.sha256(token.encode()).hexdigest()
