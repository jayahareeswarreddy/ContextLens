"""Run only against the disposable CI database."""
import os
from concurrent.futures import ThreadPoolExecutor

import httpx

assert os.environ["LENS_HOST"] == "lens.example"
with httpx.Client(base_url="http://127.0.0.1:8765", timeout=15) as client:
    assert client.get("/api/runs").status_code == 401
    writer = {"Authorization": "Bearer " + os.environ["LENS_INGEST_KEY"]}
    assert client.get("/api/runs", headers=writer).status_code == 401

    def send(i):
        span = dict(run=str(i), id="a", agent="ci", name="check", kind="tool")
        client.post("/api/spans", json=span, headers=writer).raise_for_status()

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(send, range(30)))
    auth = tuple(os.environ["LENS_USERS"].split(":"))
    runs = client.get("/api/runs", auth=auth).raise_for_status().json()
    assert len(runs) == 30
