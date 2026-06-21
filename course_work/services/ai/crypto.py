import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from course_work.config import get_settings

_SALT = b"course-work-ai-settings"


@lru_cache
def get_fernet() -> Fernet:
    settings = get_settings()
    source = settings.ai_settings_enc_key or settings.jwt_secret_key
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_SALT,
        iterations=480000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(source.encode()))
    return Fernet(key)


def encrypt(plaintext: str | None) -> str | None:
    if plaintext is None:
        return None
    return get_fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if token is None:
        return None
    return get_fernet().decrypt(token.encode()).decode()
