import json
import unittest
import httpx
from unittest.mock import patch
from fastapi.testclient import TestClient
from fastapi import FastAPI
from server import Span
from playground import register

class PlaygroundTests(unittest.TestCase):
    def test_short_prompt_settings(self):
        from playground import Prompt,payload
        p=Prompt(provider="Ollama",model="qwen3:8b",prompt="hello")
        body=payload(p)[2]
        self.assertEqual(body["options"]["num_ctx"],2048)
        self.assertEqual(body["keep_alive"],"10m")
        self.assertLessEqual(body["options"]["num_thread"],6)
        p.prompt="x"*2000
        self.assertNotIn("num_ctx",payload(p)[2]["options"])

    def test_low_memory(self):
        app=FastAPI()
        saved=[]
        register(app,Span,lambda ss:saved.extend(s.model_dump() for s in ss))
        real=httpx.AsyncClient
        def factory(**kw):
            return real(transport=httpx.MockTransport(lambda req:httpx.Response(500,json={"error":"model requires more system memory"})))
        with patch('playground.httpx.AsyncClient',factory):
            response=TestClient(app).post('/api/generate',headers={'X-ContextLens':'playground'},
                json=dict(provider='Ollama',purpose='debug',prompt='private',model='fixture'))
        self.assertIn("Free RAM",response.text)
        self.assertEqual(saved[-1]['agent'],'Debug assistant')
        self.assertFalse(saved[-1]['running'])
        self.assertIsNone(saved[-1]['input'])

    def test_stream(self):
        records=[]
        chunks = {
            'OpenAI':[{'choices':[{'delta':{'content':'ok'}}]}, {'usage':{'prompt_tokens':5,'completion_tokens':2}}],
            'Anthropic':[{'type':'message_start','message':{'usage':{'input_tokens':5}}},
                         {'delta':{'text':'ok'}},{'usage':{'output_tokens':2}},{'type':'message_stop'}],
            'Ollama':[{'message':{'content':'ok'},'done':True,'prompt_eval_count':5,'eval_count':2}]
        }
        chunks['Gemini']=chunks['OpenAI']
        app=FastAPI()
        register(app,Span,lambda spans:records.extend(s.model_dump() for s in spans))
        client=TestClient(app)
        real=httpx.AsyncClient
        for provider,data in chunks.items():
            def handler(req):
                body=''.join(('' if provider=='Ollama' else 'data: ')+json.dumps(v)+'\n' for v in data)
                return httpx.Response(200,text=body+'data: [DONE]\n')
            def factory(**kw):
                return real(transport=httpx.MockTransport(handler))
            with self.subTest(provider=provider),patch('playground.httpx.AsyncClient',factory),patch.dict('os.environ',OPENAI_API_KEY='fake',ANTHROPIC_API_KEY='fake',GEMINI_API_KEY='fake'):
                response=client.post('/api/generate',headers={'X-ContextLens':'playground'},json=dict(provider=provider,prompt='test private',model='fixture',input_rate=1,output_rate=2))
                rows=list(map(json.loads,response.text.splitlines()))
                self.assertEqual(rows[1]['text'],'ok')
                self.assertAlmostEqual(rows[-1]['cost'],.000009)
                self.assertFalse(rows[-1]['error'])
                self.assertNotIn('test private',str(records))
