import json
import os
import time
import uuid
import asyncio

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
CLOUD = {
    "OpenAI": ("OPENAI_API_KEY", "https://api.openai.com/v1/chat/completions"),
    "Gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
    "Anthropic": ("ANTHROPIC_API_KEY", "https://api.anthropic.com/v1/messages"),
}

class Prompt(BaseModel):
    provider: str
    model: str = Field(min_length=1, max_length=180)
    prompt: str = Field(min_length=1, max_length=24000)
    limit: int = Field(default=512, ge=1, le=4096)
    capture: bool = False
    purpose: str = "playground"
    input_rate: float | None = Field(None, ge=0, le=100000, allow_inf_nan=False)
    output_rate: float | None = Field(None, ge=0, le=100000, allow_inf_nan=False)

def payload(p):
    body = dict(model=p.model, messages=[dict(role="user",content=p.prompt)],stream=True)
    if p.provider=="Ollama":
        options={"num_predict":p.limit}
        # Keep full context for longer requests; avoid a large KV cache for short ones.
        if len(p.prompt.encode("utf-8")) + p.limit <= 1536:
            options["num_ctx"]=2048
        if p.model=="qwen3:8b":
            options["num_thread"]=min(6,os.cpu_count() or 6)
        body.update(options=options,think=False,keep_alive="10m")
        return OLLAMA+"/api/chat",{},body
    env,url=CLOUD[p.provider]
    key=os.environ[env]
    if p.provider=="Anthropic":
        body["max_tokens"]=p.limit
        return url,{"x-api-key":key,"anthropic-version":"2023-06-01"},body
    body["max_completion_tokens" if p.provider=="OpenAI" else "max_tokens"]=p.limit
    body["stream_options"]={"include_usage":True}
    return url,{"Authorization":"Bearer "+key},body

def decode(provider,d):
    if "error" in d or d.get("type")=="error":
        raise ValueError("Provider reported an error")
    if provider=="Ollama":
        return d.get("message",{}).get("content",""),d.get("prompt_eval_count"),d.get("eval_count")
    if provider=="Anthropic":
        u=d.get("message",{}).get("usage") or d.get("usage") or {}
        return d.get("delta",{}).get("text",""),u.get("input_tokens"),u.get("output_tokens")
    u=d.get("usage") or {}
    choices=d.get("choices")
    return (choices[0].get("delta",{}).get("content") or "" if choices else ""),u.get("prompt_tokens"),u.get("completion_tokens")

def line(**values):
    return json.dumps(values)+"\n"

def register(app,Span,save):
    @app.get("/api/providers")
    async def providers():
        models=[]
        try:
            async with httpx.AsyncClient(timeout=8,trust_env=False) as client:
                result=await client.get(OLLAMA+"/api/tags")
                models=[m["name"] for m in result.json()["models"]]
        except (httpx.HTTPError,KeyError,ValueError):
            pass
        return {"models":models,"keys":{name:env for name,(env,_) in CLOUD.items()},
                "ready":[name for name,(env,_) in CLOUD.items() if os.getenv(env)]}

    @app.post("/api/generate")
    async def generate(p:Prompt,request:Request):
        if request.headers.get("x-contextlens")!="playground":
            raise HTTPException(403,"Missing playground header")
        if p.provider!="Ollama" and (p.provider not in CLOUD or not os.getenv(CLOUD[p.provider][0])):
            raise HTTPException(400,"Configure the provider key on the server first.")
        url,headers,body=payload(p)
        async def events():
            span=Span(run=uuid.uuid4().hex,id="generation",agent="Debug assistant" if p.purpose=="debug" else "Playground",kind="llm",
                      name=p.provider,model=p.model,running=True,input=p.prompt if p.capture else None)
            await asyncio.to_thread(save,[span])
            start=time.perf_counter()
            incoming=outgoing=None
            speed=None
            output=""
            last=start
            complete=False
            try:
                yield line(run=span.run)
                async with httpx.AsyncClient(timeout=180,trust_env=False) as client:
                    async with client.stream("POST",url,headers=headers,json=body) as res:
                        if p.provider=="Ollama" and res.is_error:
                            raw_error=await res.aread()
                            if b"requires more system memory" in raw_error:
                                span.error="Ollama needs more memory. Free RAM or select a smaller installed model."
                                yield line(done=True,error=span.error,ms=(time.perf_counter()-start)*1000)
                                return
                        res.raise_for_status()
                        async for raw in res.aiter_lines():
                            if not raw or (p.provider!="Ollama" and not raw.startswith("data:")):
                                continue
                            raw=raw.removeprefix("data:").strip()
                            if raw=="[DONE]":
                                complete=True
                                break
                            d=json.loads(raw)
                            chunk,a,b=decode(p.provider,d)
                            if a is not None: incoming=span.prompt=int(a)
                            if b is not None: outgoing=span.completion=int(b)
                            if chunk:
                                output+=chunk
                                if p.capture: span.output=output
                                yield line(text=chunk)
                            if time.perf_counter()-last>1.5:
                                last=time.perf_counter()
                                span.ms=(last-start)*1000
                                await asyncio.to_thread(save,[span])
                            if p.provider=="Ollama" and d.get("eval_duration") and outgoing:
                                speed=round(outgoing*1e9/d["eval_duration"],1)
                            if d.get("done") or d.get("type")=="message_stop":
                                complete=True
                                break
                if not complete: span.error="Incomplete provider stream"
                elif not output: span.error="No text returned. Check the model and token limit."
            except httpx.HTTPStatusError as e:
                span.error=f"Provider HTTP {e.response.status_code}. Check model, credentials and limits."
            except httpx.HTTPError:
                span.error="Provider unavailable or timed out."
            except (TypeError,ValueError,KeyError,AttributeError):
                span.error="Invalid provider response."
            except (asyncio.CancelledError,GeneratorExit):
                span.error="Cancelled"
                raise
            finally:
                span.running=False
                span.ms=(time.perf_counter()-start)*1000
                priced=None not in (incoming,outgoing,p.input_rate,p.output_rate)
                if priced:
                    span.cost=(incoming*p.input_rate+outgoing*p.output_rate)/1e6
                span.cost_known=priced
                save([span])
            yield line(done=True,speed=speed,error=span.error,ms=span.ms,prompt=incoming,completion=outgoing,
                       cost=span.cost if priced else None)
        return StreamingResponse(events(),media_type="application/x-ndjson",headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
