import os,time,json
from sqlalchemy import select
from core.db import *
from core import acquisition

def test_custom_folder_same_name_and_one_shot(clients,monkeypatch,tmp_path):
 monkeypatch.setenv('AGRI_LOCAL_TEST_MODE','1')
 for i in range(2):
  folder=tmp_path/str(i);folder.mkdir();f=folder/'same.txt';f.write_text(('棉花氮素诊断'+str(i))*30);os.utime(f,(time.time()-30,time.time()-30))
  with Session() as db:
   cfg=db.get(Setting,'inbox_config')
   value=json.dumps({'enabled':False,'owner':'admin','rights':'原创教学资料','folder':str(folder)})
   if cfg:cfg.value=value
   else:db.add(Setting(key='inbox_config',value=value))
   db.commit()
  acquisition.scan_inbox(force=True)
  acquisition.scan_inbox(force=True)
  assert f.exists()
 with Session() as db:assert len(list(db.scalars(select(Resource))))==2

def test_lock_prevents_parallel_import(clients,monkeypatch):
 monkeypatch.setenv('AGRI_LOCAL_TEST_MODE','1')
 lock=DATA/'inbox-import.lock';lock.write_text('test')
 try:acquisition.scan_inbox(force=True);assert lock.exists()
 finally:lock.unlink()

def test_cloud_directory_api_denied(clients):
 body={'enabled':False,'rights':'原创教学资料','folder':'/tmp'}
 assert clients['admin'].put('/api/knowledge/inbox',json=body).status_code==403
 assert clients['admin'].post('/api/knowledge/inbox/preview',json=body).status_code==403
 assert clients['student'].get('/api/knowledge/inbox').status_code==403

def test_local_custom_directory_api(tmp_path):
 from test_local_test_mode import config,running,enter
 data=tmp_path/'data';data.mkdir();folder=tmp_path/'materials';folder.mkdir()
 f=folder/'agri.txt';f.write_text('农业人工智能教学资料，仅用于测试。'*10);os.utime(f,(time.time()-30,time.time()-30))
 with running(config(data),tmp_path/'server.log') as c:
  enter(c)
  first=c.get('/api/knowledge/inbox');assert first.status_code==200,first.text;assert first.json()['available'] is True;assert first.json()['config']['enabled'] is False
  body={'enabled':False,'rights':'原创教学测试资料','folder':str(folder)}
  r=c.post('/api/knowledge/inbox/preview',json=body);assert r.status_code==200,r.text;assert r.json()['items'][0]['name']=='agri.txt'
  assert c.put('/api/knowledge/inbox',json=body).status_code==200
  assert c.post('/api/knowledge/inbox/run').status_code==200
  assert c.get('/api/knowledge/inbox').json()['folder']==str(folder)
  assert c.put('/api/knowledge/inbox',json={**body,'folder':'relative'}).status_code==422
  assert c.get('/api/resources').json()['total']==1
  assert f.exists()
