import json, uuid, os, urllib.request
import time
from contextlib import contextmanager
from contextlens_auto import ContextLens, authorize

class Trace:
    def __init__(self,agent,url=None):
        self.run=uuid.uuid4().hex
        self.agent=agent
        self.url=url or os.getenv("CONTEXTLENS_URL","http://127.0.0.1:8765")
        self.last=""

    def step(self,kind,name,**fields):
        uid=fields.pop("id",None) or uuid.uuid4().hex
        data=dict(run=self.run,agent=self.agent,id=uid,kind=kind,name=name,
                  parent=fields.pop("parent",self.last),**fields)
        req=urllib.request.Request(self.url+"/api/spans",json.dumps(data).encode(),{"Content-Type":"application/json"})
        authorize(req)
        with urllib.request.urlopen(req,timeout=5) as r: r.read()
        self.last=uid
        return uid

    @contextmanager
    def span(self,kind,name,**fields):
        fields.setdefault("parent",self.last)
        fields.update(stamp=time.time(),id=uuid.uuid4().hex)
        self.step(kind,name,**fields,running=True)
        start=time.perf_counter()
        try:
            yield fields
        except BaseException as e:
            fields["error"]=str(e) or type(e).__name__
            raise
        finally:
            fields["ms"]=(time.perf_counter()-start)*1000
            self.step(kind,name,**fields)

