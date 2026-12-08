import io
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import local_start as local
from scripts import portable_start as portable

class StartupRepair(unittest.TestCase):
 def test_live_listener_moves_to_free_port(self):
  with socket.socket() as server:
   server.bind(('127.0.0.1',0));server.listen();port=server.getsockname()[1]
   with patch.object(portable,'existing_platform',return_value=False):
    chosen,running=portable.select_local_port(port)
   self.assertGreater(chosen,port);self.assertFalse(running)
 def test_existing_platform_reused(self):
  with patch.object(portable,'port_available',return_value=False),patch.object(portable,'existing_platform',return_value=True):
   self.assertEqual(portable.select_local_port(8768),(8768,True))
 def test_unrelated_service_not_recognized(self):
  for payload in ({'storage':'local'}, {'build':'other','storage':'local'}, {'build':'AKSP-X','storage':'cos'}):
   with patch.object(portable,'read_public',return_value=payload):self.assertFalse(portable.existing_platform('http://127.0.0.1:8768'))
 def test_bounded_no_process_termination(self):
  with patch.object(portable,'port_available',return_value=False),patch.object(portable,'existing_platform',return_value=False),patch.object(portable.subprocess,'Popen') as popen:
   with self.assertRaises(RuntimeError):portable.select_local_port(65535)
   popen.assert_not_called()
 def test_ready_browser_failure_does_not_poll_again(self):
  class Response(io.BytesIO):pass
  class Opener:
   count=0
   def open(self,*a,**k):
    self.count+=1
    return Response(json.dumps({'ok':True,'database_live_checked':True}).encode())
  opener=Opener()
  with patch.object(local.urllib.request,'build_opener',return_value=opener),patch.object(local,'open_platform_browser',return_value=False) as browser:
   local.open_when_ready('http://127.0.0.1:8768',threading.Event())
   self.assertEqual(opener.count,1);browser.assert_called_once()
 def test_browser_os_failure_caught(self):
  with patch.object(local.sys,'platform','win32'),patch.object(local.os,'startfile',create=True,side_effect=OSError('browser unavailable')):
   self.assertFalse(local.open_platform_browser('http://127.0.0.1:8768'))
 def test_open_link_tracks_selected_port(self):
  with tempfile.TemporaryDirectory() as d,patch.object(portable,'HOME_DIR',Path(d)):
   portable.save_open_link('http://127.0.0.1:8769')
   self.assertIn(b'8769/',(Path(d)/'打开平台.url').read_bytes())
 def test_environment_preserves_data_with_new_port(self):
  env,data,p=local.local_environment({'AGRI_DATA_DIR':str(Path.cwd()/'testdata'),'PORT':'8770'})
  self.assertEqual(p,8770);self.assertEqual(env['HOST'],'127.0.0.1');self.assertEqual(env['PUBLIC_ORIGIN'],'http://127.0.0.1:8770')
  self.assertIn(str(data),env['DATABASE_URL'])
if __name__=='__main__':unittest.main()
