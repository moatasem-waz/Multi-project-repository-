import hashlib, hmac, secrets
from app.config import settings

def create_access_token() -> str:
    return secrets.token_urlsafe(32)

def hash_token(token: str) -> str:
    return hmac.new(settings.token_pepper.encode(), token.encode(), hashlib.sha256).hexdigest()

def token_matches(token: str, expected_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), expected_hash)
