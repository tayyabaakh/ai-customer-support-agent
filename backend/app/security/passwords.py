import secrets

from argon2 import PasswordHasher, exceptions

_password_hasher = PasswordHasher()
_dummy_password_hash = _password_hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Password must not be empty.")
    return _password_hasher.hash(password)


def verify_password(
    password: str,
    password_hash: str | None,
) -> bool:
    encoded_hash = password_hash or _dummy_password_hash
    try:
        return _password_hasher.verify(encoded_hash, password)
    except (
        exceptions.VerificationError,
        exceptions.InvalidHashError,
    ):
        return False
