"""Use official clients against a loopback-only provider fixture."""
import asyncio
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlens import ContextLens

try:
    import openai, anthropic, ollama
    from google import genai
except ImportError as exc:
    raise unittest.SkipTest("Install .[providers] to run provider tests") from exc


class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        kind="application/json"
        if self.path=="/api/spans":
            self.server.records.append(data)
            result={}
        elif "generateContent" in self.path:
            result=dict(candidates=[dict(content=dict(parts=[dict(text="yes")],role="model"))],
                        usageMetadata=dict(promptTokenCount=5,candidatesTokenCount=2))
        elif self.path.endswith("/messages"):
            result=dict(id="msg_1",type="message",role="assistant",model="test",
                        content=[dict(type="text",text="yes")],usage=dict(input_tokens=5,output_tokens=2))
        elif self.path.endswith("/api/chat"):
            result=dict(model="test",done=True,message=dict(role="assistant",content="yes"),
                        prompt_eval_count=5,eval_count=2)
        elif "chat/completions" in self.path:
            if data.get("stream"):
                kind="text/event-stream"
                result="".join("data: "+json.dumps(dict(id="c",model="test",created=1,
                    object="chat.completion.chunk",choices=[dict(index=0,delta=dict(content=part))]))+"\n\n"
                    for part in ("ye","s"))+"data: [DONE]\n\n"
            else:
                result=dict(id="c",object="chat.completion",model="test",created=1,
                    choices=[dict(index=0,message=dict(role="assistant",content="yes"),finish_reason="stop")],
                    usage=dict(prompt_tokens=5,completion_tokens=2,total_tokens=7))
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type",kind)
        self.end_headers()
        self.wfile.write((result if isinstance(result,str) else json.dumps(result)).encode())


class Auto(unittest.TestCase):
    def setUp(self):
        self.http=ThreadingHTTPServer(("127.0.0.1",0),Fixture)
        self.http.records=[]
        self.url=f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever,daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.msg=[dict(role="user",content="private question")]

    def lens(self,**kwargs):
        lens=ContextLens(url=self.url,**kwargs)
        self.addCleanup(lens.close)
        return lens

    def test_four_sdks(self):
        lens=self.lens(capture_content=True)
        self.assertEqual(lens.auto_instrument(),["anthropic","gemini","ollama","openai"])
        lens.auto_instrument()
        with lens.run() as uid:
            with openai.OpenAI(api_key="fake",base_url=self.url) as client:
                client.chat.completions.create(model="test",messages=self.msg)
            with anthropic.Anthropic(api_key="fake",base_url=self.url) as client:
                client.messages.create(model="test",messages=self.msg,max_tokens=20)
            client=genai.Client(api_key="fake",http_options={"base_url":self.url})
            client.models.generate_content(model="test",contents="private question")
            client.close()
            ollama.Client(host=self.url).chat(model="test",messages=self.msg)
        self.assertTrue(lens.flush())
        records=[r for r in self.http.records if not r["running"]]
        self.assertEqual(len(records),4,records)
        for r in records:
            with self.subTest(provider=r["name"]):
                self.assertEqual((r["run"],r.get("input"),r.get("output"),r.get("prompt"),r.get("completion")),
                                 (uid,"private question","yes",5,2))

    def test_stream(self):
        lens=self.lens(capture_content=True)
        lens.auto_instrument(["openai"])
        with openai.OpenAI(api_key="fake",base_url=self.url) as client:
            chunks=client.chat.completions.create(model="test",messages=self.msg,stream=True)
            self.assertEqual([v.choices[0].delta.content for v in chunks],["ye","s"])
        self.assertTrue(lens.flush())
        self.assertEqual(self.http.records[-1]["output"],"yes")
        self.assertFalse(self.http.records[-1]["running"])

    def test_async_private(self):
        lens=self.lens()
        lens.auto_instrument(["openai"])
        async def send():
            async with openai.AsyncOpenAI(api_key="fake",base_url=self.url) as client:
                result=await client.chat.completions.create(model="test",messages=self.msg)
                self.assertEqual(result.choices[0].message.content,"yes")
        asyncio.run(send())
        self.assertTrue(lens.flush())
        self.assertTrue(self.http.records)
        self.assertNotIn("private question",str(self.http.records))
        self.assertNotIn("yes",str(self.http.records))

    def test_restore_and_failure(self):
        old=ollama.Client.chat
        lens=self.lens()
        lens.auto_instrument(["ollama"])
        with self.assertRaises(Exception):
            ollama.Client(host=self.url).generate(model="test",prompt="private")
        lens.close()
        self.assertIs(old,ollama.Client.chat)
        self.assertTrue(self.http.records[-1]["error"])
        self.assertNotIn("private",str(self.http.records))
