"""Optional first-party Python SDK adapters. No imports of provider packages at startup."""
import atexit
import inspect
import json
import os


def authorize(req):
    key = os.getenv("CONTEXTLENS_API_KEY")
    if key:
        if req.type != "https" and req.host.split(":")[0] not in ("localhost", "127.0.0.1"):
            raise ValueError("Use HTTPS for authenticated trace export")
        req.add_unredirected_header("Authorization", "Bearer "+key)

import queue
import threading
import time
import urllib.request
import uuid
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import wraps
from importlib import import_module

TARGETS = {
    "openai": [("openai.resources.chat.completions", "Completions", "create"),
               ("openai.resources.responses", "Responses", "create")],
    "anthropic": [("anthropic.resources.messages", "Messages", "create")],
    "gemini": [("google.genai.models", "Models", "generate_content"),
               ("google.genai.models", "Models", "generate_content_stream")],
    "ollama": [("ollama", "Client", "chat"), ("ollama", "Client", "generate")],
}
_lock = threading.RLock()
_owner = None


def read(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def text(value):
    """Only extract text. Never stringify arbitrary objects, headers or media."""
    if isinstance(value, str):
        return value[:8192]
    if isinstance(value, (list, tuple)):
        return "\n".join(filter(None, (text(part) for part in value[:32])))[:8192]
    if value is not None:
        for key in ("content", "parts", "text"):
            item = read(value, key)
            if item is not None:
                return text(item)
    return ""


class Call:
    def __init__(self, lens, label, args):
        self.lens = lens
        self.done = False
        self.last = self.start = time.perf_counter()
        self.data = dict(run=lens.current.get() or uuid.uuid4().hex, id=uuid.uuid4().hex,
                         agent=lens.agent, kind="llm", name=label, stamp=time.time(),
                         model=str(args.get("model") or "default"), running=True)
        if lens.capture:
            with suppress(Exception):
                self.data["input"] = text(next((args[k] for k in
                    ("messages","input","contents","prompt") if k in args), None))
        self.send()

    def send(self):
        self.data["ms"] = (time.perf_counter()-self.start)*1000
        self.lens.enqueue(self.data.copy())

    def record(self, value):
        with suppress(Exception):
            payload = read(value, "response") if read(value,"type")=="response.completed" else value
            payload = read(payload,"message") if read(payload,"type")=="message_start" else payload
            usage = read(payload,"usage") or read(payload,"usage_metadata") or payload
            for dest, keys in (("prompt", ("prompt_tokens","input_tokens","prompt_token_count","prompt_eval_count")),
                               ("completion", ("completion_tokens","output_tokens","candidates_token_count","eval_count"))):
                for k in keys:
                    n = read(usage,k)
                    if isinstance(n,int):
                        self.data[dest] = n
                        break
            if self.lens.capture:
                choices = read(payload,"choices") or read(payload,"candidates")
                if choices:
                    part = read(choices[0],"message") or read(choices[0],"delta") or choices[0]
                else:
                    part = (read(payload,"output_text") or read(payload,"content") or
                            read(payload,"message") or read(payload,"delta") or read(payload,"response"))
                chunk = text(part)
                if chunk:
                    prior = "" if read(value,"type")=="response.completed" else self.data.get("output","")
                    self.data["output"] = (prior+chunk)[:8192]
            if time.perf_counter()-self.last > .25:
                self.send()
                self.last = time.perf_counter()

    def finish(self, error=""):
        if not self.done:
            self.done = True
            self.data.update(running=False,error=error)
            self.send()

    def result(self, result):
        if hasattr(result,"__aiter__"):
            return AsyncStream(result,self)
        if hasattr(result,"__next__"):
            return Stream(result,self)
        self.record(result)
        self.finish()
        return result


class Stream:
    def __init__(self, stream, call):
        self.stream, self.call = stream, call

    def __getattr__(self, key):
        return getattr(self.stream,key)

    def __iter__(self):
        return self

    def __next__(self):
        try:
            value = next(self.stream)
        except StopIteration:
            self.call.finish()
            raise
        except BaseException as e:
            self.call.finish(type(e).__name__)
            raise
        self.call.record(value)
        return value

    def close(self):
        self.call.finish("Stream closed early")
        if hasattr(self.stream,"close"):
            self.stream.close()

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()


class AsyncStream(Stream):
    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            value = await self.stream.__anext__()
        except StopAsyncIteration:
            self.call.finish()
            raise
        except BaseException as e:
            self.call.finish(type(e).__name__)
            raise
        self.call.record(value)
        return value

    async def aclose(self):
        self.call.finish("Stream closed early")
        closer = getattr(self.stream,"aclose",None) or getattr(self.stream,"close",None)
        if closer:
            result = closer()
            if inspect.isawaitable(result):
                await result

    close = aclose

    async def __aenter__(self):
        return self

    async def __aexit__(self,*args):
        await self.aclose()


class ContextLens:
    def __init__(self, agent="Python agent", url=None, capture_content=False):
        self.agent = agent
        self.url = (url or os.getenv("CONTEXTLENS_URL","http://127.0.0.1:8765")).rstrip("/")
        self.capture = capture_content
        self.current = ContextVar("contextlens_run",default=None)
        self.patches = {}
        self.events = queue.Queue(512)
        self.dropped = 0
        self.worker = None

    @contextmanager
    def run(self):
        uid = uuid.uuid4().hex
        token = self.current.set(uid)
        try:
            yield uid
        finally:
            self.current.reset(token)

    def enqueue(self, event):
        try:
            self.events.put_nowait(event)
        except queue.Full:
            self.dropped += 1

    def _export(self):
        while True:
            item = self.events.get()
            try:
                if item is None:
                    return
                req = urllib.request.Request(self.url+"/api/spans",json.dumps(item).encode(),
                                             {"Content-Type":"application/json"})
                authorize(req)
                with urllib.request.urlopen(req,timeout=1) as response:
                    response.read()
            except Exception:
                self.dropped += 1
            finally:
                self.events.task_done()

    def flush(self,timeout=3):
        end=time.monotonic()+timeout
        while self.events.unfinished_tasks and time.monotonic()<end:
            time.sleep(.01)
        return not self.events.unfinished_tasks

    def _wrap(self, original, label):
        def begin(args,kwargs):
            with suppress(Exception):
                kwargs = inspect.signature(original).bind_partial(*args,**kwargs).arguments
            return Call(self,label,kwargs)

        @wraps(original)
        def sync(*args,**kwargs):
            call = begin(args,kwargs)
            try:
                return call.result(original(*args,**kwargs))
            except BaseException as e:
                call.finish(type(e).__name__)
                raise

        @wraps(original)
        async def asynchronous(*args,**kwargs):
            call = begin(args,kwargs)
            try:
                return call.result(await original(*args,**kwargs))
            except BaseException as e:
                call.finish(type(e).__name__)
                raise
        return asynchronous if inspect.iscoroutinefunction(inspect.unwrap(original)) else sync

    def auto_instrument(self,providers=None):
        global _owner
        selected = list(TARGETS if providers is None else providers)
        if set(selected)-TARGETS.keys():
            raise ValueError("Expected provider names: "+", ".join(TARGETS))
        with _lock:
            if _owner is not None and _owner is not self:
                raise RuntimeError("Close the active ContextLens instance first")
            found = []
            for provider in selected:
                for module,cls,method in TARGETS[provider]:
                    for prefix in ("","Async"):
                        try:
                            target = getattr(import_module(module),prefix+cls)
                            old = getattr(target,method)
                        except (ImportError,AttributeError):
                            continue
                        found.append((target,method,old,provider+"."+cls+"."+method))
            if not found:
                raise RuntimeError("No supported provider SDK found")
            if self.worker is None:
                self.worker=threading.Thread(target=self._export,daemon=True)
                self.worker.start()
                atexit.register(self.flush)
            _owner=self
            for target,method,old,label in found:
                if (target,method) not in self.patches:
                    wrapper=self._wrap(old,label)
                    self.patches[target,method]=(old,wrapper)
                    setattr(target,method,wrapper)
            return sorted({label.split(".")[0] for *_,label in found})

    def close(self):
        global _owner
        with _lock:
            for (target,method),(old,wrapper) in self.patches.items():
                if getattr(target,method) is wrapper:
                    setattr(target,method,old)
            self.patches.clear()
            if _owner is self:
                _owner=None
            if self.worker:
                self.flush()
                atexit.unregister(self.flush)
                self.events.put(None)
                self.worker.join(2)
                self.worker=None
