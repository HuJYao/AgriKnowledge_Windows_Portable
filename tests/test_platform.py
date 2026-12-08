import io,json,hashlib,uuid,sqlite3
from concurrent.futures import ThreadPoolExecutor
import pytest,httpx
from sqlalchemy import select
from fastapi.testclient import TestClient
from core.db import *
from core import science,storage
from workers.main import tick
from apps.api.main import app
from conftest import PASSWORD

def course(c,capacity=10):
 r=c['teacher'].post('/api/courses',json={'title':'氮素诊断科研训练','summary':'围绕观测数据、科学证据和实验设计开展教学。','capacity':capacity,'lessons':[{'title':'证据与假设','content':'农业数据需要结合采样与独立验证进行解释，不将相关性自动视为因果关系。','question':'如何验证氮素诊断指标的适用边界？'}]});assert r.status_code==200,r.text
 cid=r.json()['id'];assert c['teacher'].post('/api/courses/'+cid+'/publish').status_code==200
 assert c['reviewer'].post('/api/courses/'+cid+'/review',json={'decision':'published','comment':'已核对教学目标、内容、练习与引用，可以发布。'}).status_code==200;return cid
def work(c,cid):
 assert c['student'].post('/api/courses/'+cid+'/enroll').status_code==200
 r=c['student'].post('/api/works',json={'course_id':cid,'title':'棉花诊断研究草稿'});assert r.status_code==200,r.text;return r.json()
def resource(c,publish=True):
 raw='棉花氮素诊断需要设置对照并开展独立验证。氮素指标需核查采样条件、生育期与适用范围。'.encode()
 r=c['teacher'].post('/api/resources',data={'title':'棉花氮素诊断测试资料','rights':'原创合成测试资料'},files={'file':('chapter.txt',raw,'text/plain')});assert r.status_code==200,r.text;rid=r.json()['id'];assert tick()
 if publish:assert c['reviewer'].post('/api/resources/'+rid+'/review',json={'decision':'published'}).status_code==200
 return rid,raw
def model(c,model='test-model',base='https://open.bigmodel.cn/api/paas/v4',key='isolated-not-real-test-key'):
 return c['admin'].put('/api/admin/model',json={'base':base,'model':model,'key':key})
def task(c,key=None):
 r=c['student'].post('/api/tasks',json={'question':'棉花氮素诊断应该怎样进行独立验证？','request_key':key or uuid.uuid4().hex});assert r.status_code==200,r.text;return r.json()

def test_learning_and_review_full_flow(clients):
 c=clients;cid=course(c);w=work(c,cid)
 assert c['student'].post(f'/api/courses/{cid}/lessons/0/complete',json={'reflection':'我将核查来源、作物生育期和采样方法，同时通过独立验证明确氮素诊断的适用边界。'}).status_code==200
 body='初稿：通过多生育期对照试验检验棉花氮素诊断指标。需记录采样方法与独立验证过程。'
 w=c['student'].put('/api/works/'+w['id'],json={'revision':1,'title':w['title'],'body':body}).json();assert w['revision']==2
 sid=c['student'].post('/api/works/'+w['id']+'/submit',json={'revision':2}).json()['id']
 assert c['teacher'].post('/api/submissions/'+sid+'/feedback',json={'decision':'returned','comment':'请补充重复数以及独立验证样本来源。'}).status_code==200
 newbody=body+'修订：补充重复数并说明验证样本独立来源。'
 assert c['student'].put('/api/works/'+w['id'],json={'revision':2,'title':w['title'],'body':newbody}).status_code==200
 sid2=c['student'].post('/api/works/'+w['id']+'/submit',json={'revision':3}).json()['id'];assert sid2!=sid
 assert c['teacher'].post('/api/submissions/'+sid2+'/feedback',json={'decision':'accepted','score':88,'comment':'修订后已明确验证路径，继续核对证据支持范围。'}).status_code==200
 assert c['teacher'].post('/api/submissions/'+sid2+'/feedback',json={'decision':'accepted','score':90,'comment':'不应允许覆盖已经保存的评价记录。'}).status_code==409
 assert c['student'].get('/api/submissions/'+sid).json()['body']==body
 export=c['student'].get('/api/me/export').json();assert len(export['submissions'])==2;assert 'password' not in json.dumps(export);assert 'csrf' not in json.dumps(export)
 assert c['student'].get('/api/courses/'+cid).json()['completed']==[0]

def test_privacy_csrf_and_concurrency_guard(clients):
 c=clients;cid=course(c);w=work(c,cid);url='/api/works/'+w['id']
 assert c['other'].get(url).status_code==404
 assert c['other'].get('/api/courses/'+cid).status_code==403
 assert c['student'].put(url,json={'revision':1,'title':'一稿','body':'正文'}).status_code==200
 assert c['student'].put(url,json={'revision':1,'title':'旧设备','body':'不能覆盖'}).status_code==409
 assert c['student'].get(url).json()['title']=='一稿'
 assert c['student'].post('/api/auth/logout',headers={'X-CSRF-Token':'wrong'}).status_code==403
 assert c['student'].post('/api/auth/logout',headers={'Origin':'https://untrusted.example'}).status_code==403
 assert c['student'].get('/api/admin/status').status_code==403
 assert c['other'].get('/api/submissions?review=true').status_code==403
 assert 'body' not in c['student'].get('/api/works').json()[0]

def test_password_revokes_sessions(clients):
 c=clients;other=TestClient(app);assert other.post('/api/auth/login',json={'username':'student','password':PASSWORD}).status_code==200
 new='New-isolated-password-123'
 assert c['student'].post('/api/auth/password',json={'old_password':PASSWORD,'new_password':new}).status_code==200
 assert other.get('/api/auth/me').status_code==401
 assert other.post('/api/auth/login',json={'username':'student','password':PASSWORD}).status_code==401
 assert other.post('/api/auth/login',json={'username':'student','password':new}).status_code==200

def test_resource_lifecycle_and_private_access(clients):
 c=clients;rid,raw=resource(c,False);url='/api/resources/'+rid
 assert c['student'].get(url+'/download').status_code==403
 assert c['teacher'].post(url+'/review',json={'decision':'published'}).status_code==403
 assert c['teacher'].get(url+'/text').json()['resource']['state']=='draft'
 assert c['reviewer'].post(url+'/review',json={'decision':'published'}).status_code==200
 downloaded=c['student'].get(url+'/download');assert downloaded.content==raw
 assert c['student'].get(url+'/text').json()['resource']['sha256']==hashlib.sha256(raw).hexdigest()
 assert c['teacher'].post(url+'/review',json={'decision':'withdrawn'}).status_code==200
 assert c['student'].get(url+'/text').status_code==403
 assert c['student'].post('/api/resources',data={'title':'x','rights':'x'},files={'file':('x.txt',b'test')}).status_code==403
 assert c['teacher'].post('/api/resources',data={'title':'x','rights':'x'},files={'file':('x.exe',b'test')}).status_code==422

def test_enrollment_capacity_race(clients):
 c=clients;cid=course(c,1)
 with ThreadPoolExecutor(2) as pool:codes=list(pool.map(lambda key:c[key].post('/api/courses/'+cid+'/enroll').status_code,['student','other']))
 assert sorted(codes)==[200,409]
 with Session() as db:assert db.get(Course,cid).enrolled==1;assert len(list(db.scalars(select(Enrollment))))==1

def test_config_secret_and_address_boundaries(clients):
 c=clients;assert model(c).status_code==200
 r=c['admin'].get('/api/admin/model');assert 'isolated-not-real' not in r.text and 'secret_id' not in r.text
 assert model(c,base='http://169.254.169.254',key='x').status_code==422
 assert model(c,base='https://api.deepseek.com/v1',key='').status_code==422
 assert model(c,model='test-next',key='').status_code==200

def test_ai_snapshot_idempotency_and_valid_citation(clients,monkeypatch):
 c=clients;resource(c);model(c);key=uuid.uuid4().hex;j=task(c,key);assert task(c,key)['id']==j['id'];model(c,model='new-model')
 seen=[]
 def call(cfg,msg):seen.append(cfg['model']);return '建议设置独立验证，当前证据强调适用范围。[S1]'
 monkeypatch.setattr(science,'call_model',call);assert tick()
 result=c['student'].get('/api/tasks').json()[0];assert result['state']=='done';assert seen==['test-model'];assert result['result']['gate']=='candidate_teacher_review_required'

def test_no_evidence_avoids_model_consumption(clients,monkeypatch):
 c=clients;model(c);task(c)
 monkeypatch.setattr(science,'call_model',lambda *a:pytest.fail('不应调用模型'));tick()
 assert c['student'].get('/api/tasks').json()[0]['result']['gate']=='insufficient_evidence'

def test_invalid_citation_stops_candidate(clients,monkeypatch):
 c=clients;resource(c);model(c);task(c);monkeypatch.setattr(science,'call_model',lambda *a:'虚构引用[S99]');tick()
 r=c['student'].get('/api/tasks').json()[0];assert r['state']=='failed' and r['result'] is None

def test_cancel_fences_late_model_result(clients,monkeypatch):
 c=clients;resource(c);model(c);j=task(c)
 def call(*a):
  assert c['student'].post('/api/tasks/'+j['id']+'/cancel').status_code==200
  return '延迟返回但不应写入[S1]'
 monkeypatch.setattr(science,'call_model',call);tick();r=c['student'].get('/api/tasks').json()[0];assert r['state']=='cancelled' and r['result'] is None

def test_withdrawal_during_ai_generation(clients,monkeypatch):
 c=clients;rid,_=resource(c);model(c);task(c)
 def call(*a):c['teacher'].post('/api/resources/'+rid+'/review',json={'decision':'withdrawn'});return '证据已撤回[S1]'
 monkeypatch.setattr(science,'call_model',call);tick();r=c['student'].get('/api/tasks').json()[0];assert r['state']=='failed' and r['result'] is None

def test_expired_job_is_not_retried(clients,monkeypatch):
 c=clients;model(c);j=task(c)
 with Session() as db:x=db.get(Job,j['id']);x.state='running';x.deadline=now()-1;x.lease=uid();db.commit()
 monkeypatch.setattr(science,'call_model',lambda *a:pytest.fail('过期任务不得自动调用模型'));tick()
 assert c['student'].get('/api/tasks').json()[0]['state']=='failed'

def test_model_redirect_does_not_forward_key(clients):
 model(clients)
 with Session() as db:cfg=science.config(db)
 calls=[]
 def handle(request):calls.append(str(request.url));return httpx.Response(302,headers={'location':'https://elsewhere.invalid'})
 with pytest.raises(ValueError):science.call_model(cfg,[],httpx.Client(transport=httpx.MockTransport(handle),follow_redirects=False))
 assert len(calls)==1

def test_parsers_and_empty_scan():
 from docx import Document
 from pypdf import PdfWriter
 d=Document();d.add_paragraph('棉花氮素诊断的测试段落');d.add_table(rows=1,cols=1).cell(0,0).text='表格证据';f=io.BytesIO();d.save(f);chunks=storage.extract('a.docx',f.getvalue());assert any('表1行1' in a for a,t in chunks)
 p=PdfWriter();p.add_blank_page(width=100,height=100);f=io.BytesIO();p.write(f)
 with pytest.raises(ValueError,match='OCR'):storage.extract('scan.pdf',f.getvalue())

def test_health_and_production_no_preview(clients):
 c=clients['student'];r=c.get('/readyz');assert r.json()['database_live_checked'] and not r.json()['cos_live_checked']
 assert "connect-src 'self'" in r.headers['content-security-policy']
 assert c.get('/api/auth/me').headers['cache-control']=='no-store'
 assert c.post('/api/preview/session',json={'role':'admin'}).status_code in (404,405)
 assert c.get('/api/public').json()['preview'] is False

def test_new_user_must_change_temporary_password(clients):
 r=clients['admin'].post('/api/admin/users',json={'username':'new.student','name':'测试学习者','role':'student'});assert r.status_code==200
 c=TestClient(app);v=c.post('/api/auth/login',json={'username':'new.student','password':r.json()['temporary_password']}).json();assert v['user']['must_change'];c.headers['X-CSRF-Token']=v['csrf']
 assert c.get('/api/dashboard').status_code==403
 assert c.post('/api/auth/password',json={'old_password':r.json()['temporary_password'],'new_password':'New-isolated-password-456'}).status_code==200

def test_backup_restore_does_not_overwrite_and_revokes_sessions(clients,tmp_path):
 from manage import backup,verify
 resource(clients);model(clients);target=tmp_path/'backup.zip';backup(target);verify(target);restore=tmp_path/'restore';verify(target,restore)
 with sqlite3.connect(restore/'platform.db') as db:
  assert db.execute('select count(*) from users').fetchone()[0]==5
  assert db.execute('select count(*) from sessions').fetchone()[0]==0
  assert db.execute("select count(*) from settings where key='model'").fetchone()[0]==0
 assert list((restore/'objects').rglob('*.txt'))
 with pytest.raises(SystemExit):verify(target,restore)

def test_teacher_learning_monitoring_is_course_scoped(clients):
 c=clients;cid=course(c);work(c,cid)
 assert c['student'].post(f'/api/courses/{cid}/lessons/0/complete',json={'reflection':'通过课程学习，我需要明确相关性和因果性之间的区别，再用独立实验验证自己的假设。'}).status_code==200
 r=c['teacher'].get('/api/courses/'+cid+'/progress');assert r.status_code==200
 assert r.json()['students'][0]['completed']==1 and '独立实验' in r.json()['students'][0]['reflections'][0]['text']
 assert c['reviewer'].get('/api/courses/'+cid+'/progress').status_code==403
 assert c['student'].get('/api/courses/'+cid+'/progress').status_code==403
