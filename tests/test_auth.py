import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from nationality_rag.api.auth import InvalidToken, SupabaseAuth

_URL = "https://project.supabase.co"
_KEY = ec.generate_private_key(ec.SECP256R1())


class _Keys:
    """Stands in for PyJWKClient: always returns the project's public key."""

    def get_signing_key_from_jwt(self, token):
        return jwt.PyJWK.from_dict(
            {**jwt.algorithms.ECAlgorithm.to_jwk(_KEY.public_key(), as_dict=True), "alg": "ES256"}
        )


def _auth():
    auth = SupabaseAuth(_URL, "sb_publishable_test")
    auth._keys = _Keys()
    return auth


def _token(key=_KEY, **overrides):
    claims = {
        "sub": "user-1",
        "aud": "authenticated",
        "iss": f"{_URL}/auth/v1",
        "exp": int(time.time()) + 60,
        **overrides,
    }
    return jwt.encode(claims, key, algorithm="ES256")


def test_a_valid_token_gives_the_user_id():
    assert _auth().user_id(_token()) == "user-1"


@pytest.mark.parametrize(
    "token",
    [
        _token(exp=int(time.time()) - 60),  # expired
        _token(aud="anon"),  # not a signed-in user
        _token(iss="https://other.supabase.co/auth/v1"),  # another project
        _token(key=ec.generate_private_key(ec.SECP256R1())),  # forged signature
        "not-a-token",
    ],
)
def test_untrustworthy_tokens_are_rejected(token):
    with pytest.raises(InvalidToken):
        _auth().user_id(token)


def test_unsigned_tokens_are_rejected():
    claims = {"sub": "user-1", "aud": "authenticated", "iss": f"{_URL}/auth/v1"}
    unsigned = jwt.encode({**claims, "exp": int(time.time()) + 60}, None, algorithm="none")
    with pytest.raises(InvalidToken):
        _auth().user_id(unsigned)
