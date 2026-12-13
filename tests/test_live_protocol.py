import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from privacyprov_agentic.common import canonical
from privacyprov_agentic.controllers import task_goal
from privacyprov_agentic.fixtures import load_policy, make_sources
from privacyprov_agentic.live_agent import ChatConfig, ChatClient, parse_action, run_live
from privacyprov_agentic.runtime import BoundedRuntime
from privacyprov_agentic.reconstruct import reconstruct


class MockHandler(BaseHTTPRequestHandler):
    calls=[]
    protocol='openai'
    def log_message(self,*args):pass
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        type(self).calls.append(req)
        messages=req['messages']
        prior=sum(x['role']=='assistant' for x in messages)
        if prior==0:action={'op':'Read','source':'D'}
        else:
            feedback=json.loads(messages[-1]['content'])['tool_result']
            if prior==1:action={'op':'Project','input':feedback['handle'],'columns':['k','HR_norm','EDA_norm','ACC_norm','chall_behav']}
            else:action={'op':'Save','input':feedback['handle'],'filename':'final.csv'}
        text=json.dumps(action)
        body=({'message':{'content':text},'model':'unit-test-mock','done':True} if self.protocol=='ollama'
              else {'choices':[{'message':{'content':text},'finish_reason':'stop'}],'model':'unit-test-mock'})
        raw=json.dumps(body).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(raw)


class LiveProtocolTests(unittest.TestCase):
    def setUp(self):
        self.p=load_policy();self.s=make_sources(4,7,self.p)
    def test_json_action_parser(self):
        self.assertEqual(parse_action('```json\n{"op":"Read","source":"D"}\n```')['op'],'Read')
        for text in ('[]','not JSON','{"reason":"x"}'):
            with self.assertRaises(ValueError):parse_action(text)
    def test_url_credentials_rejected(self):
        with self.assertRaises(ValueError):ChatClient(ChatConfig('openai','https://key:secret@example.com/v1','test'))
    def test_insecure_remote_endpoint_rejected(self):
        with self.assertRaises(ValueError):ChatClient(ChatConfig('openai','http://example.com/v1','test'))
    def _local_protocol(self,protocol):
        # This is explicitly a protocol mock, NOT live LLM validation.
        class Handler(MockHandler):pass
        Handler.calls=[];Handler.protocol=protocol
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            base=f'http://127.0.0.1:{server.server_port}'+('/v1' if protocol=='openai' else '')
            client=ChatClient(ChatConfig(protocol,base,'unit-test-mock',timeout=5,max_turns=4))
            r=BoundedRuntime(self.s,self.p,run_id='mock_'+protocol,controller='protocol_mock')
            session=run_live(r,task_goal('base',self.p),client)
            self.assertEqual(session['status'],'SUCCESS')
            self.assertEqual(session['model_rounds'],3)
            self.assertEqual(reconstruct(r.bundle())['contributing_sources'],['D'])
            # Exact private source values must not enter any model request.
            payload=canonical(Handler.calls)
            self.assertNotIn(self.s['D'].rows[0]['k'],payload)
            self.assertNotIn(str(self.s['D'].rows[0]['HR_norm']),payload)
            self.assertNotIn('Authorization',canonical(session))
        finally:server.shutdown();server.server_close();t.join()
    def test_openai_protocol_mock(self):self._local_protocol('openai')
    def test_ollama_protocol_mock(self):self._local_protocol('ollama')
    def test_no_scripted_fallback_on_bad_model_output(self):
        class BadClient:
            config=ChatConfig('ollama','http://localhost:11434','bad-mock',max_turns=2)
            def complete(self,messages):return 'not an action',{'request_ms':0.0}
        r=BoundedRuntime(self.s,self.p,run_id='failure')
        session=run_live(r,task_goal('base',self.p),BadClient())
        self.assertEqual(session['status'],'FAILED')
        self.assertIsNone(r.final_id)
        self.assertEqual(r.events,[])
