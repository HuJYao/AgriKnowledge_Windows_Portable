import json,uuid,os,time
from sqlalchemy import select
from core.db import *
from core import acquisition,science
from workers.main import tick
from test_platform import course,model,resource

def test_professional_entry_and_filter_and_withdraw(clients):
 c=clients
 body={'title':'棉花智能灌溉方法','body':'棉花智能灌溉通过土壤水分与气象数据构建预测模型，必须进行独立年份验证，控制适用范围。','source':'自有书稿第2章','conditions':'棉花生育期；需独立验证','rights':'原创教学测试','kind':'方法与算法','topic':'智能决策与装备'}
 r=c['teacher'].post('/api/knowledge/entries',json=body);assert r.status_code==200,r.text;rid=r.json()['resource']['id'];tick()
 assert c['student'].get('/api/resources?q=独立年份').json()['total']==0
 assert c['teacher'].post('/api/resources/'+rid+'/review',json={'decision':'published'}).status_code==403
 assert c['reviewer'].post('/api/resources/'+rid+'/review',json={'decision':'published'}).status_code==200
 assert c['student'].get('/api/resources?q=独立年份&kind=方法与算法&topic=智能决策与装备').json()['total']==1
 r=c['teacher'].post('/api/knowledge/entries',json=body);assert r.json()['duplicate']
 with Session() as db:assert science.retrieve(db,'棉花智能灌溉')
 assert c['teacher'].post('/api/resources/'+rid+'/review',json={'decision':'withdrawn'}).status_code==200
 with Session() as db:assert not science.retrieve(db,'棉花智能灌溉')

def test_literature_not_evidence(clients,monkeypatch):
 c=clients;row={'title':'棉花智能灌溉测试','doi':'10.1234/test','url':'https://doi.org/10.1234/test','authors':'Test','year':'2026','journal':'Test'}
 monkeypatch.setattr(acquisition,'crossref',lambda **kw:[row])
 r=c['teacher'].post('/api/knowledge/literature/import',json={'doi':row['doi']});assert r.status_code==200,r.text;rid=r.json()['resource']['id'];tick()
 c['reviewer'].post('/api/resources/'+rid+'/review',json={'decision':'published'})
 with Session() as db:assert not science.retrieve(db,'棉花智能灌溉')
 assert c['student'].get('/api/knowledge/literature?q=cotton').status_code==403
 assert c['teacher'].post('/api/knowledge/literature/import',json={'doi':row['doi']}).json()['duplicate']

def test_course_review_and_four_tracks(clients):
 c=clients;r=c['teacher'].post('/api/courses',json={'title':'专题测试','audience':'研究生网络课程','summary':'面向农业研究的教学与训练专题。','lessons':[{'title':'研究设计','content':'明确科学问题、实验对照、采样与独立验证，再考虑模型及数据方法。','question':'为什么需要独立验证？'}]});cid=r.json()['id']
 c['teacher'].post('/api/courses/'+cid+'/publish')
 assert c['student'].get('/api/courses/'+cid).status_code==403
 assert c['reviewer'].get('/api/courses/'+cid).status_code==200
 assert c['teacher'].post('/api/courses/'+cid+'/review',json={'decision':'published','comment':'不能直接自行审核自己的课程。'}).status_code==403
 assert c['reviewer'].post('/api/courses/'+cid+'/review',json={'decision':'published','comment':'已检查知识内容与训练要求，可发布。'}).status_code==200
 c['student'].post('/api/courses/'+cid+'/enroll')
 for track in ['科研基础训练','实验设计训练','开题报告训练','论文写作训练']:
  r=c['student'].post('/api/works',json={'title':track+'测试','course_id':cid,'track':track});assert r.status_code==200,r.text;assert r.json()['track']==track;assert len(r.json()['body'])>30
 assert len(c['student'].get('/api/works').json())==4

def test_chat_real_adapter_contract_history_privacy_and_no_evidence(clients,monkeypatch):
 c=clients;assert model(c).status_code==200;calls=[]
 def fake(cfg,messages):calls.append(messages);return '这是通用学习建议，请先明确研究对象与问题，结果需教师核验。'
 monkeypatch.setattr(science,'call_model',fake)
 def ask(**kw):return c['student'].post('/api/chat',json={'question':'如何开始实验设计训练？','request_key':uuid.uuid4().hex,**kw})
 r=ask(mode='平台操作');assert r.status_code==200,r.text;tid=r.json()['thread_id'];assert tick();assert len(calls)==1
 assert c['other'].get('/api/chat/threads/'+tid).status_code==404
 r=ask(thread_id=tid,mode='平台操作');assert r.status_code==200;tick();assert any(m['role']=='assistant' for m in calls[-1])
 r=ask(mode='知识问答');tick();assert len(calls)==2
 result=c['student'].get('/api/chat/threads/'+r.json()['thread_id']).json()['items'][0]['result'];assert result['gate']=='insufficient_evidence'
 assert c['student'].get('/api/chat/threads/'+tid).json()['items'][0]['result']['gate']=='tutoring_unreviewed'

def test_chat_blocks_fabricated_citation(clients,monkeypatch):
 c=clients;model(c);monkeypatch.setattr(science,'call_model',lambda *_:'不存在的证据[S99]')
 r=c['student'].post('/api/chat',json={'mode':'平台操作','question':'如何理解智能农业？','request_key':uuid.uuid4().hex});tick()
 assert c['student'].get('/api/chat/threads/'+r.json()['thread_id']).json()['items'][0]['state']=='failed'

def test_inbox_dedupe_and_no_delete(clients,monkeypatch):
 c=clients;monkeypatch.setenv('AGRI_LOCAL_TEST_MODE','1');folder=DATA/'inbox';folder.mkdir(exist_ok=True);f=folder/'test.txt';f.write_text('棉花知识资料，仅用于隔离测试。'*8);os.utime(f,(time.time()-30,time.time()-30))
 with Session() as db:db.add(Setting(key='inbox_config',value=json.dumps({'enabled':True,'owner':'admin','rights':'原创测试资料'})));db.commit()
 acquisition._last=0;acquisition.scan_inbox();acquisition._last=0;acquisition.scan_inbox()
 with Session() as db:assert len(list(db.scalars(select(Resource))))==1
 assert f.exists();f.unlink()

def test_legacy_database_keeps_resources_and_works(clients):
 c=clients;rid,_=resource(c);cid=course(c);c['student'].post('/api/courses/'+cid+'/enroll');w=c['student'].post('/api/works',json={'title':'旧工作稿','course_id':cid}).json()
 # Simulate a schema-1 file with none of the newly introduced tables.
 for table in [KnowledgeMeta.__table__,WorkProfile.__table__,CourseReview.__table__,ChatThread.__table__]:table.drop(engine,checkfirst=True)
 init_db()
 assert c['student'].get('/api/resources/'+rid+'/text').status_code==200
 assert c['student'].get('/api/works/'+w['id']).json()['title']=='旧工作稿'
 assert c['student'].get('/api/works/'+w['id']).json()['track']=='科研基础训练'

def test_launcher_does_not_reopen_old_version():
 from scripts import portable_start
 from unittest.mock import patch
 with patch.object(portable_start,'read_public',return_value={'build':'AKSP-MVP-0.1.2-LOCAL-TEST-20261109','storage':'local','preview':False}):assert not portable_start.existing_platform('http://127.0.0.1:8768')
 with patch.object(portable_start,'read_public',return_value={'build':__import__('apps.api.main',fromlist=['BUILD']).BUILD,'storage':'local','preview':False}):assert portable_start.existing_platform('http://127.0.0.1:8768')
