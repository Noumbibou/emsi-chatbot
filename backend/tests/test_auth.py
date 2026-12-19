import unittest
from unittest.mock import patch

from fastapi import HTTPException
import httpx
from starlette.requests import Request

from auth import require_authenticated_user


def request_with_headers(headers: list[tuple[bytes, bytes]]) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/conversations",
            "headers": headers,
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 10000),
            "scheme": "http",
        }
    )


class SupabaseAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_bearer_token_is_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            await require_authenticated_user(request_with_headers([]))
        self.assertEqual(raised.exception.status_code, 401)

    async def test_non_bearer_authorization_is_rejected(self):
        request = request_with_headers(
            [(b"authorization", b"Basic abc")]
        )
        with self.assertRaises(HTTPException) as raised:
            await require_authenticated_user(request)
        self.assertEqual(raised.exception.status_code, 401)

    async def test_supabase_auth_service_validates_and_returns_user_id(self):
        class FakeAsyncClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, headers):
                self.url = url
                self.headers = headers
                return httpx.Response(
                    200,
                    json={"id": "user-1", "email": "alice@example.test"},
                )

        with (
            patch("auth.SUPABASE_URL", "https://example.supabase.co"),
            patch("auth.SUPABASE_ANON_KEY", "public-key"),
            patch("auth.httpx.AsyncClient", FakeAsyncClient),
        ):
            user = await require_authenticated_user(
                request_with_headers(
                    [(b"authorization", b"Bearer test-access-token")]
                )
            )

        self.assertEqual(user.id, "user-1")
        self.assertEqual(user.email, "alice@example.test")


if __name__ == "__main__":
    unittest.main()
