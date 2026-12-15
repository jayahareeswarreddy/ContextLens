import json, os, sqlite3, time, re, asyncio, uuid, threading
from fastapi.responses import StreamingResponse
from fastapi import BackgroundTasks
from contextlib import closing
from typing import Literal
from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from google.protobuf.json_format import MessageToDict

app = FastAPI(title="ContextLens")
from access import configure
pg = os.getenv("DATABASE_URL")
cache = None
if os.getenv("REDIS_URL"):
    import redis
    cache = redis.Redis.from_url(os.environ["REDIS_URL"])

def db():
    if pg:
        import psycopg
        return psycopg.connect(pg)
    return sqlite3.connect("runs.db",timeout=10)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=configure(app, db))

with closing(db()) as c:
    c.execute("CREATE TABLE IF NOT EXISTS spans (run TEXT, id TEXT, stamp DOUBLE PRECISION, data TEXT, PRIMARY KEY(run,id))")
    c.commit()

class Span(BaseModel):
    model_config = {"allow_inf_nan": False}
    run: str = Field(min_length=1,max_length=128)
    id: str
    agent: str
    name: str
    kind: Literal["llm","tool","retrieval","agent"]
    parent: str = ""
    input: object = None
    output: object = None
    error: str = ""
    ms: float = Field(default=0,ge=0)
    prompt: int = Field(default=0,ge=0)
    completion: int = Field(default=0,ge=0)
    cost: float = Field(default=0,ge=0)
    stamp: float = Field(default_factory=time.time)
    model: str = ""
    running: bool = False
    cost_known: bool = False

listeners = set()
lock = threading.Lock()

def clean(x):
    if isinstance(x,dict):
        return {k:"[redacted]" if re.search("password|secret|authorization|api.?key|access.?token",k,re.I) else clean(v) for k,v in x.items()}
    if isinstance(x,list): return list(map(clean,x))
    return x

def save(items):
    with closing(db()) as c:
        for s in items:
            q="INSERT INTO spans VALUES (?,?,?,?) ON CONFLICT(run,id) DO UPDATE SET data=excluded.data,stamp=excluded.stamp"
            c.execute(q.replace("?","%s") if pg else q,(s.run,s.id,s.stamp,json.dumps(clean(s.model_dump()))))
        c.commit()
    if cache: cache.delete("lens:recent")
    with lock:
        for loop, event in listeners:
            loop.call_soon_threadsafe(event.set)

@app.post("/api/spans")
def ingest(s:Span):
    save([s])
    return {"run":s.run}

@app.get("/api/runs")
def recent():
    if cache and (hit:=cache.get("lens:recent")):
        return Response(hit,media_type="application/json")
    runs={}
    with closing(db()) as c:
        rows=c.execute("SELECT data FROM spans WHERE run IN (SELECT run FROM spans GROUP BY run ORDER BY MAX(stamp) DESC LIMIT 100) ORDER BY stamp")
        for row in rows:
            s=json.loads(row[0])
            runs.setdefault(s["run"],[]).append(s)
    result=sorted(runs.values(),key=lambda x:x[-1]["stamp"],reverse=True)
    for steps in result:
        tools=[]
        for s in steps:
            if s["kind"]=="tool" and not s.get("running"):
                tools.append((s["name"],s["input"]))
                for n in (1,2):
                    if len(tools)>=3*n and tools[-3*n:]==tools[-n:]*3:
                        s["loop"]=True
    if cache: cache.setex("lens:recent",2,json.dumps(result))
    return result

@app.post("/v1/traces")
async def otlp(request:Request):
    packet=ExportTraceServiceRequest.FromString(await request.body())
    items=[]
    for resource in packet.resource_spans:
        attrs={a.key:a.value.string_value for a in resource.resource.attributes}
        for scope in resource.scope_spans:
            for span in scope.spans:
                a={v.key:next(iter(MessageToDict(v.value).values()),"") for v in span.attributes}
                kind=a.get("contextlens.kind","llm" if "gen_ai.request.model" in a else "agent")
                items.append(Span(run=span.trace_id.hex(),id=span.span_id.hex(),parent=span.parent_span_id.hex(),
                    agent=attrs.get("service.name","OTel"),name=span.name,kind=kind,
                    input=a.get("gen_ai.input.messages",a),output=a.get("gen_ai.output.messages"),
                    prompt=a.get("gen_ai.usage.input_tokens",0),completion=a.get("gen_ai.usage.output_tokens",0),
                    cost=a.get("contextlens.cost",0),model=a.get("gen_ai.request.model",""),
                    error=(span.status.message or "Span failed") if span.status.code==2 else "",
                    stamp=span.start_time_unix_nano/1e9,ms=(span.end_time_unix_nano-span.start_time_unix_nano)/1e6))
    save(items)
    return Response(b"",media_type="application/x-protobuf")

@app.get("/api/events")
async def stream():
    async def send():
        event = asyncio.Event()
        listener = (asyncio.get_running_loop(), event)
        with lock:
            listeners.add(listener)
        try:
            event.set()
            while True:
                try:
                    await asyncio.wait_for(event.wait(), 12)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                event.clear()
                yield "data: refresh\n\n"
        finally:
            with lock:
                listeners.discard(listener)
    return StreamingResponse(send(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

class Query(BaseModel):
    question: str = Field(min_length=1,max_length=300)

def inspect_runs(run,question):
    # Search metadata only. Never send stored prompts or outputs to an external model.
    with closing(db()) as c:
        rows = [json.loads(row[0]) for row in c.execute("SELECT data FROM spans ORDER BY stamp DESC LIMIT 2000")]
    rows = [s for s in rows if s["agent"]!="Trace analysis" and not s.get("running")]
    def matches():
        words = set(re.findall(r"\w+",question.lower()))
        scored = []
        for s in rows:
            terms=set(re.findall(r"\w+",(s["name"]+" "+s["agent"]+" "+s["kind"]).lower()))
            if s["error"]: terms.update(["error","failed","errors"])
            scored.append(dict(run=s["run"],name=s["name"],agent=s["agent"],ms=s["ms"],failed=bool(s["error"]),score=len(terms & words)))
        return sorted([s for s in scored if s["score"]],key=lambda s:(s["score"],s["ms"]),reverse=True)
    hits=[]
    def retrieve():
        hits.extend(matches())
        return hits[:5]
    def stats():
        if not hits: raise ValueError("No matching spans. Try a recorded agent or step name.")
        return dict(matches=len(hits),failures=sum(h["failed"] for h in hits),slowest=max(hits,key=lambda h:h["ms"]))
    summary={}
    def report():
        h=summary["slowest"]
        return f'{len(hits)} matching spans, {summary["failures"]} failed. Slowest: {h["name"]} ({h["ms"]:.2f} ms) in {h["agent"]}.'
    for i,(kind,name,fn) in enumerate([
        ("agent","Read trace index",lambda: {"indexed":len(rows),"query":question}),
        ("retrieval","Rank matching spans",retrieve),
        ("tool","Compute latency and failures",stats),
        ("agent","Build report",report)]):
        step=Span(run=run,id=str(i),parent=str(i-1) if i else "",agent="Trace analysis",name=name,kind=kind,input=question,running=True)
        save([step])
        start=time.perf_counter()
        try:
            step.output=fn()
            if i==2: summary.update(step.output)
        except ValueError as exc:
            step.error=str(exc)
        step.ms=(time.perf_counter()-start)*1000
        step.running=False
        save([step])
        if step.error: break
        # Pace the walkthrough separately from measured execution time.
        if i<3: time.sleep(.65)

@app.post("/api/analyze",status_code=202)
def analyze(query:Query,background:BackgroundTasks):
    run=uuid.uuid4().hex
    background.add_task(inspect_runs,run,query.question)
    return {"run":run}

from datetime import datetime, timezone

def aggregate(rows):
    totals={}
    for row in rows:
        s=json.loads(row[0])
        if s["kind"]!="llm" or s.get("running"):
            continue
        day=datetime.fromtimestamp(s["stamp"],timezone.utc).date().isoformat()
        agent,model=s["agent"],s.get("model") or "Unspecified"
        g=totals.setdefault((day,agent,model),dict(day=day,agent=agent,model=model,cost=0,tokens=0,calls=0,unknown=0))
        g["calls"]+=1
        g["tokens"]+=s["prompt"]+s["completion"]
        g["cost"]+=s["cost"]
        if not s["cost"] and not s.get("cost_known"):
            g["unknown"]+=1
    return list(totals.values())

@app.get("/api/usage")
def usage():
    with closing(db()) as c:
        q="SELECT data FROM spans WHERE stamp BETWEEN ? AND ?"
        return aggregate(c.execute(q.replace("?","%s") if pg else q,(time.time()-90*86400,time.time())))

from guard import register_guard
register_guard(app,Span,save)
from playground import register
register(app,Span,save)
app.mount("/",StaticFiles(directory="dist",html=True))

