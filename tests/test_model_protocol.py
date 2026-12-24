"""Protocol fixture only: this does NOT validate real model quality."""
import json,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest
from server.jobs import call_model
from server.storage import Problem
@pytest.fixture
def endpoint():
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*a):pass
  def do_POST(self):
   payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
   self.server.seen=payload
   status=self.server.status
   self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers()
   self.wfile.write(json.dumps({'choices':[{'message':{'content':self.server.answer}}]}).encode())
 server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.status=200;server.answer='{"clarification":"请选择含税或不含税口径"}'
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
 yield server,{'base_url':f'http://127.0.0.1:{server.server_port}/v1','model':'protocol-fixture','api_key':'local-fixture-not-real-key'}
 server.shutdown();server.server_close()

def test_clarification_json_contract(endpoint):
 server,c=endpoint;r=call_model(c,[{'role':'user','content':'销售额'}]);assert 'clarification' in r
 assert server.seen['response_format']=={'type':'json_object'}

def test_invalid_provider_response_is_explicit(endpoint):
 server,c=endpoint;server.answer='not json'
 with pytest.raises(Problem,match=''):call_model(c,[])
 server.status=401
 with pytest.raises(Problem) as error:call_model(c,[])
 assert error.value.code=='model_error' and '401' in error.value.message


@pytest.mark.parametrize(("requested", "sent"), [
 (None, None), ("low", "low"), ("medium", "medium"), ("high", "high"), ("xhigh", "max"),
])
def test_deepseek_flash_reasoning_effort(endpoint, monkeypatch, requested, sent):
 import httpx
 from server.home import supports_effort
 server, fixture = endpoint
 config = {**fixture, "base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash", "effort": requested}
 assert supports_effort(config)
 assert not supports_effort({**config, "base_url": "https://gateway.example.test/v1"})
 original_post = httpx.Client.post

 def local_post(client, url, **kwargs):
  assert url == "https://api.deepseek.com/v1/chat/completions"
  return original_post(client, fixture["base_url"] + "/chat/completions", **kwargs)

 monkeypatch.setattr(httpx.Client, "post", local_post)
 call_model(config, [])
 assert server.seen.get("reasoning_effort") == sent
 assert server.seen["thinking"]["type"] == ("enabled" if requested else "disabled")
 assert server.seen["max_tokens"] == (16384 if requested else 4096)
