import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from access import configure

class AccessTests(unittest.TestCase):
    def setUp(self):
        self.env = dict(CONTEXTLENS_MODE="production", DATABASE_URL="test",
                        LENS_HOST="lens.example", LENS_USERS="alice:"+"a"*40,
                        LENS_INGEST_KEY="b"*40)
        app = FastAPI()
        configure(app, lambda: None, self.env)
        self.client = TestClient(app, base_url="https://lens.example")

    def test_configuration(self):
        for name in ("DATABASE_URL", "LENS_HOST", "LENS_USERS", "LENS_INGEST_KEY"):
            with self.assertRaises(RuntimeError):
                configure(FastAPI(), None, {**self.env, name: ""})

    def test_roles(self):
        c = self.client
        self.assertEqual(c.get("/healthz").status_code, 200)
        self.assertEqual(c.get("/readyz").status_code, 503)
        self.assertEqual(c.get("/docs").status_code, 401)
        c.headers["Authorization"] = "Bearer "+"b"*40
        self.assertEqual(c.get("/api/runs").status_code, 401)
        self.assertEqual(c.post("/api/spans").status_code, 404)  # passes middleware
        c.headers.pop("Authorization")
        c.auth = ("alice", "a"*40)
        self.assertEqual(c.get("/docs").status_code, 200)
        self.assertEqual(c.post("/api/spans").status_code, 401)
        self.assertEqual(c.post("/api/generate").status_code, 403)
        c.headers["Origin"] = "https://lens.example"
        for _ in range(20):
            self.assertEqual(c.post("/api/generate").status_code, 404)
        self.assertEqual(c.post("/api/generate").status_code, 429)
