import unittest
from unittest.mock import patch
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from guard import register_guard
from server import Span

class GuardTests(unittest.TestCase):
    def test_block(self):
        app=FastAPI()
        saved=[]
        register_guard(app,Span,lambda ss:saved.extend(s.model_dump() for s in ss))
        def handle(req):
            if req.method=="GET":
                return httpx.Response(200,json={"guardrails_enabled":True})
            return httpx.Response(429,headers={"x-tokenguard-blocked":"max_steps"})
        client=TestClient(app)
        with patch("guard.transport",return_value=httpx.AsyncClient(transport=httpx.MockTransport(handle))):
            res=client.post("/guard/v1/chat/completions",headers={"X-ContextLens":"guard"},
                json={"messages":[{"role":"user","content":"sensitive"}],"model":"mock-small","tokenguard":{"run_id":"sample"}})
        self.assertEqual(res.status_code,409)
        self.assertIn("max_steps",saved[-1]["error"])
        self.assertNotIn("sensitive",str(saved))
        self.assertFalse(saved[-1]["running"])
