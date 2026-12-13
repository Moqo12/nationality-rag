"""Optional sign-in with Supabase Auth.

The browser signs in with Supabase directly and sends its access token with each request.
The token is a JWT signed with the project's private key; it is checked here against the
project's public keys, which Supabase publishes and PyJWKClient caches.
"""

from __future__ import annotations

import jwt
import requests


class InvalidToken(Exception):
    """The token is malformed, expired or not from this Supabase project."""


class SupabaseAuth:
    def __init__(self, url: str, publishable_key: str, secret_key: str | None = None) -> None:
        self.url = url.rstrip("/")
        self.publishable_key = publishable_key
        self._secret_key = secret_key
        self._issuer = f"{self.url}/auth/v1"
        self._keys = jwt.PyJWKClient(f"{self._issuer}/.well-known/jwks.json", timeout=10)

    def user_id(self, token: str) -> str:
        """The signed-in user's id. Raises InvalidToken for a token that can't be trusted."""
        try:
            key = self._keys.get_signing_key_from_jwt(token)
        except jwt.PyJWKClientConnectionError:
            raise  # Supabase unreachable: a server problem, not a bad token
        except jwt.PyJWTError as error:
            raise InvalidToken from error
        try:
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["ES256", "RS256"],
                audience="authenticated",
                issuer=self._issuer,
                options={"require": ["exp", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise InvalidToken from error
        return claims["sub"]

    def delete_user(self, user_id: str) -> None:
        """Delete the user's sign-in account. Needs the project's secret key."""
        if not self._secret_key:
            raise RuntimeError("NATIONALITY_RAG_SUPABASE_SECRET_KEY is not set")
        headers = {"apikey": self._secret_key, "Authorization": f"Bearer {self._secret_key}"}
        response = requests.delete(
            f"{self._issuer}/admin/users/{user_id}", headers=headers, timeout=10
        )
        response.raise_for_status()
