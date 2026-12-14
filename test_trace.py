import unittest, json, os, urllib.request, subprocess, time, tempfile, sys, socket
from pathlib import Path
from contextlens import Trace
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

    def test_sdk(self):
        t=Trace('test',self.url)
        for i in range(3): t.step('tool','call',input={'key':{'password':'hidden'}})
        steps=self.recent()
        self.assertTrue(steps[2]['loop'])
        self.assertNotIn('loop',steps[1])
        self.assertNotIn('hidden',str(steps))
        self.assertEqual(steps[1]['parent'],steps[0]['id'])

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


