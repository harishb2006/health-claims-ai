"""The sample cases offered to the UI."""

import json
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.samples import SAMPLES_DIR, router
from backend.app.main import create_app


class SampleInputsTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)

    def test_lists_every_case_and_serves_its_inputs(self):
        cases = self.client.get("/api/v1/samples").json()
        self.assertEqual([c["case"] for c in cases], sorted(p.name for p in SAMPLES_DIR.iterdir() if p.is_dir()))
        for case in cases:
            for name in ["form.json", *case["files"]]:
                response = self.client.get(f"/api/v1/samples/{case['case']}/{name}")
                self.assertEqual(response.status_code, 200, name)
                self.assertEqual(response.content, (SAMPLES_DIR / case["case"] / name).read_bytes())

    def test_nothing_outside_the_case_inputs_is_served(self):
        case = self.client.get("/api/v1/samples").json()[0]["case"]
        for path in (
            f"{case}/expected_results.json",
            f"{case}/..%2F..%2Fexpected_results.json",
            f"{case}/%2E%2E",
            "%2E%2E/expected_results.json",
            "%2E%2E/results.json",
            "unknown/form.json",
        ):
            self.assertEqual(self.client.get(f"/api/v1/samples/{path}").status_code, 404, path)
        self.assertNotIn("expected", json.dumps(self.client.get("/api/v1/samples").json()[0]["files"]))

    def test_route_is_registered_on_the_application(self):
        self.assertIn("/api/v1/samples", create_app().openapi()["paths"])


if __name__ == "__main__":
    unittest.main()
