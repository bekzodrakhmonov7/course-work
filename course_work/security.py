import base64
import hashlib
import hmac
import secrets

from pwdlib import PasswordHash

from course_work.config import get_settings


password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def authenticator_secret_key() -> bytes:
    """The key the wiki encrypts authenticator secrets with, in the form Fernet takes.

    Derived from the wiki's secret under a label of its own, so only one secret is configured.
    """
    secret = get_settings().jwt_secret_key.encode()
    return base64.urlsafe_b64encode(hmac.new(secret, b"authenticator secret", hashlib.sha256).digest())


def new_link_token() -> str:
    """A random token for a single-use link sent by email. Only its hash is stored."""
    return secrets.token_urlsafe(32)


def hash_link_token(token: str) -> str:
    """What the database keeps of a link's or a session's token: enough to recognise it, not to rebuild it."""
    return hashlib.sha256(token.encode()).hexdigest()
