import asyncio
import os
import time
import uuid
import httpx
from functools import lru_cache
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel,Field

BASE=os.getenv("TOKENGUARD_URL","http://127.0.0.1:8000").rstrip("/")

class Limits(BaseModel):
    run_id:str=Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    max_steps:int=Field(ge=1,default=10)
    max_tokens:int=Field(ge=1,default=10000)
    max_cost_usd:float=Field(gt=0,allow_inf_nan=False,default=.10)

class Guarded(BaseModel):
    model:str=Field(min_length=1,max_length=180)
    messages:list[dict]=Field(min_length=1,max_length=512)
    tokenguard:Limits
    stream:bool=False
    max_tokens:int=Field(default=512,ge=1,le=4096)
    tools:list[dict]|None=None

@lru_cache(maxsize=1)
def transport():
    # Reuse the connection pool for status checks and requests.
    return httpx.AsyncClient(timeout=120,trust_env=False)

def register_guard(app,Span,save):
    @app.get("/api/guard")
    async def status():
        try:
            client=transport()
            health=(await client.get(BASE+"/healthz",timeout=4)).raise_for_status().json()
            runs=(await client.get(BASE+"/v1/runs?limit=30",timeout=4)).raise_for_status().json()
            return {"enabled":health["guardrails_enabled"],"runs":runs}
        except (httpx.HTTPError,KeyError,ValueError):
            raise HTTPException(503,"Start TokenGuard or check TOKENGUARD_URL.")

    @app.post("/guard/v1/chat/completions")
    async def guarded(p:Guarded,request:Request):
        if request.headers.get("x-contextlens")!="guard":
            raise HTTPException(403,"Missing guard header")
        if p.stream:
            raise HTTPException(400,"Use non-streaming requests for guarded calls.")
        span=Span(run="guard-"+p.tokenguard.run_id,id=uuid.uuid4().hex,kind="llm",
                  name="Guarded completion",agent="TokenGuard",model=p.model,running=True)
        start=time.perf_counter()
        await asyncio.to_thread(save,[span])
        try:
            client=transport()
            health=(await client.get(BASE+"/healthz")).raise_for_status().json()
            if not health.get("guardrails_enabled"):
                span.error="TokenGuard protection is disabled"
                raise HTTPException(503,span.error)
            body=p.model_dump(exclude_none=True)
            body["tokenguard"].update(on_violation="error",route_policy="passthrough")
            res=await client.post(BASE+"/v1/chat/completions",json=body)
            block=res.headers.get("x-tokenguard-blocked")
            if block or res.is_error:
                span.error="Blocked: "+block if block else f"Gateway HTTP {res.status_code}"
                return JSONResponse({"error":{"message":span.error}},status_code=409 if block else 502,headers={"x-should-retry":"false"})
            data=res.json()
            meta=data["tokenguard"]
            usage=data.get("usage") or {}
            span.prompt=usage.get("prompt_tokens") or 0
            span.completion=usage.get("completion_tokens") or 0
            span.cost=meta.get("cost_usd") or 0
            span.cost_known=meta.get("cost_usd") is not None
            span.model=meta.get("model_routed") or p.model
            span.output={"step":meta.get("step"),"actions":[a["type"] for a in meta.get("actions",[])]}
            return data
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
            span.error="Gateway unavailable or incompatible. No direct fallback."
            raise HTTPException(502,span.error)
        finally:
            span.ms=(time.perf_counter()-start)*1000
            span.running=False
            save([span])
