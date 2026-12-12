"""Deployment settings: CORS origins from the environment and the per-IP claim limit."""
import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.api.rate_limit import RateLimiter
from backend.app.core.config import LOCAL_ORIGINS, Settings
from backend.app.main import create_app


class CorsSettingTests(unittest.TestCase):
    def origins(self, value):
        with mock.patch.dict(os.environ, {"CLAIMS_CORS_ORIGINS": value}):
            return Settings(_env_file=None).cors_origins

    def test_comma_separated_origins(self):
        self.assertEqual(self.origins("https://claims.vercel.app/, http://localhost:5173"),
                         ["https://claims.vercel.app", "http://localhost:5173"])

    def test_json_list_still_accepted(self):
        self.assertEqual(self.origins('["https://a.example"]'), ["https://a.example"])

    def test_local_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Settings(_env_file=None).cors_origins, LOCAL_ORIGINS)


class RateLimiterTests(unittest.TestCase):
    def test_faked_addresses_cannot_pass_the_overall_cap(self):
        app = create_app(Settings(_env_file=None, rate_limit_requests=1, trust_forwarded_for=True))
        with TestClient(app, raise_server_exceptions=False) as client:
            codes = [client.post("/api/v1/claims/adjudicate", json={},
                                 headers={"x-forwarded-for": f"10.0.0.{n}"}).status_code for n in range(3)]
        self.assertEqual(codes[-1], 429)

    def test_window_slides(self):
        now = [0.0]
        limiter = RateLimiter(2, 60, clock=lambda: now[0])
        self.assertTrue(limiter.allow("ip"))
        self.assertTrue(limiter.allow("ip"))
        self.assertFalse(limiter.allow("ip"))
        self.assertTrue(limiter.allow("other-ip"))
        now[0] = 61
        self.assertTrue(limiter.allow("ip"))

    def test_zero_disables_the_limit(self):
        limiter = RateLimiter(0, 60)
        self.assertTrue(all(limiter.allow("ip") for _ in range(100)))

    def test_claim_routes_return_429_with_a_safe_message(self):
        app = create_app(Settings(_env_file=None, rate_limit_requests=1, trust_forwarded_for=True))
        client = TestClient(app)  # no lifespan: the limiter answers before any route runs
        headers = {"X-Forwarded-For": "203.0.113.9, 10.0.0.1"}
        first = client.post("/api/v1/claims/adjudicate", json={}, headers=headers)
        self.assertNotEqual(first.status_code, 429)
        second = client.post("/api/v1/claims/adjudicate", json={}, headers=headers)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.json(), {"detail": "Too many claims submitted. Please wait a minute and retry."})
        other = client.post("/api/v1/claims/adjudicate", json={}, headers={"X-Forwarded-For": "198.51.100.1"})
        self.assertNotEqual(other.status_code, 429)
        self.assertEqual(client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
