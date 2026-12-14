import unittest, json, os, urllib.request, subprocess, time, tempfile, sys, socket
from pathlib import Path
from contextlens import Trace, ContextLens
from unittest.mock import patch
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        Path(tmp.name,'dist').mkdir()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        cls.url=f'http://127.0.0.1:{port}'
        env={k:v for k,v in os.environ.items() if k not in ('REDIS_URL','DATABASE_URL')}
        env['PYTHONPATH']=os.pathsep.join(sys.path)
        proc=subprocess.Popen([sys._base_executable,'-m','uvicorn','server:app','--app-dir',str(Path(__file__).parent.resolve()),'--port',str(port),'--log-level','error'],cwd=tmp.name,env=env)
        cls.addClassCleanup(proc.wait)
        cls.addClassCleanup(proc.terminate)
        for _ in range(60):
            if proc.poll() is not None: raise RuntimeError('server stopped')
            try:
                urllib.request.urlopen(cls.url+'/api/runs',timeout=.4).close()
                return
            except OSError: time.sleep(.1)
        raise RuntimeError('startup timeout')

    def recent(self):
        with urllib.request.urlopen(self.url+'/api/runs') as r: return json.load(r)[0]

    def test_auto_live(self):
        class Fake:
            def ask(self,model,messages):
                return iter([{"choices":[{"delta":{"content":"Hi"}}]},
                             {"usage":{"prompt_tokens":4,"completion_tokens":1}}])
        class Module:
            Client = Fake
        lens=ContextLens(url=self.url,capture_content=True)
        self.addCleanup(lens.close)
        with patch("contextlens_auto.TARGETS",{"fixture":[("mock","Client","ask")]}), patch("contextlens_auto.import_module",return_value=Module):
            lens.auto_instrument()
        with lens.run() as uid:
            stream=Fake().ask("tiny",[{"content":"Hello"}])
            self.assertTrue(lens.flush())
            self.assertTrue(self.recent()[0]["running"])
            self.assertEqual(len(list(stream)),2)
        self.assertTrue(lens.flush())
        steps=self.recent()
        self.assertEqual(len(steps),1)
        s=steps[0]
        self.assertEqual((s["run"],s["running"],s["input"],s["output"],s["prompt"]),(uid,False,"Hello","Hi",4))
        lens.url="http://127.0.0.1:0"
        self.assertEqual(len(list(Fake().ask("tiny",[]))),2)
        self.assertTrue(lens.flush())
        self.assertGreater(lens.dropped,0)

    def test_sdk(self):
        t=Trace('test',self.url)
        for i in range(3): t.step('tool','call',input={'key':{'password':'hidden'}})
        steps=self.recent()
        self.assertTrue(steps[2]['loop'])
        self.assertNotIn('loop',steps[1])
        self.assertNotIn('hidden',str(steps))
        self.assertEqual(steps[1]['parent'],steps[0]['id'])

    def test_usage(self):
        t=Trace('pricing',self.url)
        t.step('llm','A',model='tiny',prompt=17,completion=2,cost=.0008)
        t.step('llm','B',model='tiny',prompt=2)
        t.step('llm','C',model='tiny',cost_known=True)
        t.step('llm','D',model='tiny',running=True)
        t.step('tool','E',cost=1)
        with urllib.request.urlopen(self.url+'/api/usage') as r:
            rows=[a for a in json.load(r) if a['agent']=='pricing']
        self.assertEqual(len(rows),1)
        g=rows[0]
        self.assertEqual((g['calls'],g['tokens'],g['unknown'],g['cost']),(3,21,1,.0008))

    def test_otlp(self):
        packet=ExportTraceServiceRequest()
        s=packet.resource_spans.add().scope_spans.add().spans.add()
        s.trace_id=os.urandom(16)
        s.span_id=os.urandom(8)
        s.name='completion'
        s.start_time_unix_nano=time.time_ns()
        s.end_time_unix_nano=s.start_time_unix_nano+5000000
        s.attributes.add(key='gen_ai.usage.input_tokens').value.int_value=42
        for _ in range(2): urllib.request.urlopen(self.url+'/v1/traces',packet.SerializeToString()).close()
        spans=self.recent()
        self.assertEqual(len(spans),1)
        self.assertEqual(spans[0]['prompt'],42)
        self.assertEqual(spans[0]['ms'],5)


