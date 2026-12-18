from app.security import create_access_token, hash_token, token_matches

def test_token_hash_roundtrip():
    token = create_access_token()
    digest = hash_token(token)
    assert token_matches(token, digest)
    assert not token_matches("wrong-token", digest)
