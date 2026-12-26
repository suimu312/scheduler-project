import http.client
import importlib.util
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer

SITE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SITE))
import model_selection as selection
spec=importlib.util.spec_from_file_location('gateway_configuration_test',SITE/'server.py')
gateway=importlib.util.module_from_spec(spec);spec.loader.exec_module(gateway)

class PlaceholderModelTest(unittest.TestCase):
    def test_placeholder_cannot_be_saved_or_probed(self):
        for model in ['YOUR_MODEL_ID','your_model_id','YOUR-MODEL-ID']:
            with self.subTest(model=model):
                with self.assertRaises(ValueError):selection.validate_selection({'provider':'ark','model':model})
                with patch.object(selection.urllib.request,'urlopen',side_effect=AssertionError('network must not be called')):
                    self.assertFalse(selection.test_connection({'provider':'ark','model':model})['ok'])

    def test_inherited_key_does_not_make_placeholder_available(self):
        with patch.object(selection,'ark_credentials',return_value=('private-not-returned','https://example.com')):
            status=selection.provider_status({'provider':'ark','model':'YOUR_MODEL_ID'},SimpleNamespace(executable='fake'))
        self.assertFalse(status['current']['available'])
        self.assertEqual(status['current']['status'],'未配置模型')
        self.assertNotIn('private-not-returned',json.dumps(status))

    def test_unconfigured_live_run_rejected_before_worker_or_model(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),gateway.Handler)
        server.codex=None
        server.workers={'assignment-1':SimpleNamespace(port=1)}
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with patch.object(gateway,'model_settings',return_value={'provider':'ark','model':'YOUR_MODEL_ID'}):
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                conn.request('POST','/assignment-1/api/run',body=json.dumps({'mode':'live'}),headers={'Content-Type':'application/json'})
                response=conn.getresponse();body=json.loads(response.read())
                self.assertEqual(response.status,409)
                self.assertIs(body['model_called'],False)
                self.assertEqual(body['kind'],'model-configuration')
                conn.close()
        finally:server.shutdown();server.server_close();thread.join(timeout=2)

if __name__=='__main__':unittest.main()
