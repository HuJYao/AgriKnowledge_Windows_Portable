from sqlalchemy import select
import json,uuid,zipfile,io,subprocess,sys,os
from pathlib import Path
from core.db import *
from core import science,storage
from workers.main import tick
from test_platform import course,model,resource

def test_auto_draft_and_publish_checks(clients):
 c=clients['teacher'];r=c.post('/api/courses',json={'title':'未命名课程','lessons':[{'title':'单元1'}]});assert r.status_code==200,r.text
 cid=r.json()['id'];assert c.post('/api/courses/'+cid+'/publish').status_code==422
 r=c.post('/api/courses/'+cid+'/lessons/0/attachments',files={'file':('lesson.mp4',b'test')});assert r.status_code==200
 assert c.get('/api/courses/'+cid+'/lessons/0/attachments').json()

def test_revision_preserves_old_media_and_records(clients):
 c=clients;cid=course(c)
 # Fixture course is published: create editable revision first.
 rev=c['teacher'].post('/api/courses/'+cid+'/revise').json()['id']
 a=c['teacher'].post(f'/api/courses/{rev}/lessons/0/attachments',files={'file':('slide.pptx',b'payload')}).json()
 c['teacher'].post('/api/courses/'+rev+'/publish');c['reviewer'].post('/api/courses/'+rev+'/review',json={'decision':'published','comment':'课程资料已检查，通过课程审核。'})
 new=c['teacher'].post('/api/courses/'+rev+'/revise').json()['id'];files=c['teacher'].get(f'/api/courses/{new}/lessons/0/attachments').json();assert len(files)==1
 assert c['teacher'].delete(f'/api/courses/{new}/attachments/'+files[0]['id']).status_code==200
 assert c['teacher'].get(a['url']).content==b'payload'
 assert c['student'].post('/api/courses/'+rev+'/revise').status_code==403

def test_ppt_text_rename_permissions(clients):
 c=clients;cid=c['teacher'].post('/api/courses',json={'title':'PPT','lessons':[{'title':'PPT单元'}]}).json()['id']
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w') as z:z.writestr('ppt/slides/slide1.xml','<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>农业AI课程</a:t></p:sld>')
 a=c['teacher'].post(f'/api/courses/{cid}/lessons/0/attachments',files={'file':('a.pptx',b.getvalue())}).json();url=f'/api/courses/{cid}/attachments/'+a['id']
 assert c['teacher'].get(url+'/slides').json()['slides'][0]['text']=='农业AI课程'
 assert c['teacher'].patch(url,json={'name':'新名称.pptx'}).status_code==200
 assert c['teacher'].patch(url,json={'name':'bad.html'}).status_code==422
 assert c['student'].get(url+'/slides').status_code==403

def test_preferences_and_student_maintenance_denied(clients):
 c=clients
 assert c['student'].put('/api/preferences',json={'font':22,'theme':'blue'}).status_code==200
 assert c['student'].get('/api/preferences').json()['font']==22
 assert c['teacher'].get('/api/preferences').json()['font']==16
 assert c['student'].get('/api/admin/model').status_code==403
 assert c['student'].post('/api/courses',json={'title':'x','lessons':[{'title':'x'}]}).status_code==403
 assert c['student'].get('/api/admin/migration-info').status_code==403
 assert c['student'].post('/api/auth/login',json={'username':'student','password':'Isolated-test-password-123','portal':'teacher'}).status_code==403

def test_all_academic_chat_modes_use_strict_sic(clients,monkeypatch):
 c=clients;model(c);calls=[]
 monkeypatch.setattr(science,'call_model',lambda cfg,messages: calls.append(messages) or '由现有证据可提出待验证假说[S1]，不能替代实验。')
 for mode in ['学习辅导','知识问答','科研训练']:
  r=c['student'].post('/api/chat',json={'question':'棉花智能监测','mode':mode,'request_key':uuid.uuid4().hex}).json();tick()
  item=c['student'].get('/api/chat/threads/'+r['thread_id']).json()['items'][0]
  assert item['result']['gate']=='insufficient_evidence';assert item['result']['sic']
 assert not calls
 rid,_=resource(c)
 # use actual fixture text to guarantee relevance
 with Session() as db:q=db.scalar(select(Chunk).where(Chunk.resource_id==rid)).text[:100]
 r=c['student'].post('/api/chat',json={'question':q,'mode':'学习辅导','request_key':uuid.uuid4().hex}).json();tick()
 item=c['student'].get('/api/chat/threads/'+r['thread_id']).json()['items'][0];assert item['result']['gate']=='candidate_teacher_review_required';assert calls

def test_custom_and_local_model_policy(clients,monkeypatch):
 monkeypatch.setenv('ALLOW_LOCAL_MODEL','1')
 assert science.validate('http://127.0.0.1:1234/v1')
 import socket,pytest
 monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**kw:[(2,1,6,'',('93.184.216.34',443))])
 assert science.validate('https://model.example/v1')
 monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**kw:[(2,1,6,'',('169.254.169.254',443))])
 with pytest.raises(ValueError):science.validate('https://blocked.example/v1')
 assert clients['admin'].put('/api/admin/model',json={'base':'http://127.0.0.1:1234/v1','model':'local-test','key':''}).status_code==200

def test_backup_restore_includes_course_attachments(clients,tmp_path):
 c=clients;cid=course(c);rev=c['teacher'].post('/api/courses/'+cid+'/revise').json()['id'];a=c['teacher'].post(f'/api/courses/{rev}/lessons/0/attachments',files={'file':('lesson.mp4',b'movie-preserved')}).json()
 root=Path(__file__).resolve().parents[1];dest=tmp_path/'backup.zip';target=tmp_path/'restored'
 subprocess.run([sys.executable,str(root/'manage.py'),'backup',str(dest)],check=True,cwd=root)
 subprocess.run([sys.executable,str(root/'manage.py'),'restore',str(dest),str(target)],check=True,cwd=root)
 import sqlite3
 with sqlite3.connect(target/'platform.db') as db:key=db.execute('select key from course_attachments where id=?',(a['id'],)).fetchone()[0];assert db.execute('select count(*) from sessions').fetchone()[0]==0
 assert (target/'objects'/key).read_bytes()==b'movie-preserved'
 assert not (target/'secrets').exists()
