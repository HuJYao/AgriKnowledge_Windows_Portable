import io,json,uuid,hashlib,zipfile
import pytest
from sqlalchemy import select,func
from core.db import *
from core import curriculum,science,narration,storage
from core.lessons import LessonIn,migrate_ids
from core.pilot_content import catalog
from workers.main import tick
from test_platform import model

def seed(c):
 r=c['teacher'].post('/api/pilot/install',json={'acknowledged':True});assert r.status_code==200,r.text
 return r.json()
def publish(c,cid):
 assert c['teacher'].post('/api/courses/'+cid+'/publish').status_code==200
 assert c['reviewer'].post('/api/courses/'+cid+'/review',json={'decision':'published','comment':'核对完整的教学内容、目标、知识卡和练习后同意发布。'}).status_code==200
 assert c['student'].post('/api/courses/'+cid+'/enroll').status_code==200
 return c['student'].get('/api/courses/'+cid).json()
def ready(c):
 v=seed(c);course=publish(c,v['courses'][0]);return v,course,'/api/courses/'+course['id']+'/units/'+course['lessons'][0]['id']

def test_pilot_import_requires_explicit_intent_and_is_idempotent(clients):
 c=clients
 assert c['student'].post('/api/pilot/install',json={'acknowledged':True}).status_code==403
 assert c['teacher'].post('/api/pilot/install',json={}).status_code==422
 assert c['teacher'].post('/api/pilot/install',json={'acknowledged':True,'activate':True}).status_code==403
 assert c['student'].get('/api/pilot/catalog').status_code==403
 v=seed(c);again=seed(c);assert v['courses']==again['courses'] and again['existing']
 with Session() as db:
  assert db.scalar(select(func.count()).select_from(Course))==2
  assert db.scalar(select(func.count()).select_from(Resource))==10
  assert db.scalar(select(func.count()).select_from(CourseAttachment))==10
 assert not c['student'].get('/api/courses').json()
 assert not c['student'].get('/api/resources').json()['items']
 assert c['teacher'].get('/api/courses/'+v['courses'][1]).json()['lesson_count']==4

def test_pilot_course_visibility_quiz_and_position(clients):
 c=clients;v,course,base=ready(c);unit=course['lessons'][0]
 assert len(unit['quiz'])==3 and all('answer' not in q and 'explanation' not in q for q in unit['quiz'])
 assert c['other'].get(base+'/learning').status_code==403
 assert c['student'].post(base+'/quiz',json={'answers':[99,0,0]}).status_code==422
 assert c['student'].post(base+'/quiz',json={'answers':[0]}).status_code==422
 result=c['student'].post(base+'/quiz',json={'answers':[q['answer'] for q in catalog()['micro']['lessons'][0]['quiz']]});assert result.status_code==200,result.text
 assert result.json()['correct']==3
 assert c['student'].put(base+'/position',json={'scene':2}).status_code==200
 learn=c['student'].get(base+'/learning').json();assert learn['position']['scene']==2 and learn['attempts'][0]['correct']==3
 a=c['student'].get('/api/courses/'+course['id']+'/lessons/0/attachments').json();assert len(a)==2
 assert c['student'].get(a[0]['url']).status_code==200
 assert c['student'].put(base+'/position',json={'scene':0,'attachment_id':'not-present'}).status_code==422
 assert c['student'].get('/api/hub').json()['recent'][0]['lesson_id']==unit['id']

def test_position_questions_private_teacher_response(clients):
 c=clients;v,course,base=ready(c)
 q=c['student'].post(base+'/questions',json={'question':'随机划分的验证有什么问题？','anchor':'课件第2页'});assert q.status_code==200,q.text;qid=q.json()['id']
 assert c['other'].post('/api/courses/'+course['id']+'/enroll').status_code==200
 assert c['other'].get(base+'/questions').json()==[]
 assert c['reviewer'].get('/api/teaching/questions').json()==[]
 assert c['reviewer'].post('/api/teaching/questions/'+qid+'/answer',json={'answer':'无权课程不能答复'}).status_code==403
 assert c['teacher'].get('/api/teaching/questions').json()[0]['anchor']=='课件第2页'
 answer={'answer':'同一田块样本可能共享环境条件，请检查训练和验证的分组。'}
 assert c['teacher'].post('/api/teaching/questions/'+qid+'/answer',json=answer).status_code==200
 assert c['teacher'].post('/api/teaching/questions/'+qid+'/answer',json=answer).status_code==409
 assert c['student'].get(base+'/questions').json()[0]['answer']==answer['answer']

def test_unit_to_training_submit_and_revision_feedback(clients):
 c=clients;v,course,base=ready(c)
 w=c['student'].post(base+'/training').json();assert c['student'].post(base+'/training').json()['id']==w['id']
 data=c['student'].get('/api/works/'+w['id']).json();assert len(data['body'])>30 and data['course_id']==course['id']
 sid=c['student'].post('/api/works/'+w['id']+'/submit',json={'revision':data['revision']}).json()['id']
 assert c['teacher'].post('/api/submissions/'+sid+'/feedback',json={'decision':'returned','comment':'请明确验证时怎样隔离田块，补充依据与可验证指标。'}).status_code==200
 assert c['student'].get('/api/submissions/'+sid).json()['feedback'][0]['comment'].startswith('请明确')

def test_knowledge_references_follow_publish_and_withdraw(clients):
 c=clients;v,course,base=ready(c)
 assert not c['student'].get(base+'/learning').json()['knowledge']
 rid=v['resources'][0];assert c['reviewer'].post('/api/resources/'+rid+'/review',json={'decision':'published'}).status_code==200
 assert c['student'].get('/api/knowledge/map').json()['nodes'][0]['courses']==v['courses']
 assert c['student'].get(base+'/learning').json()['knowledge'][0]['id']==rid
 assert c['teacher'].post('/api/resources/'+rid+'/review',json={'decision':'withdrawn'}).status_code==200
 assert not c['student'].get(base+'/learning').json()['knowledge']

def test_stable_unit_identity_and_attachment_remap(clients):
 c=clients;v=seed(c);cid=v['courses'][1];original=c['teacher'].get('/api/courses/'+cid).json();ids=[l['id'] for l in original['lessons']]
 payload={**original,'lessons':list(reversed(original['lessons']))};r=c['teacher'].put('/api/courses/'+cid,json=payload);assert r.status_code==200,r.text
 assert [l['id'] for l in r.json()['lessons']]==list(reversed(ids))
 with Session() as db:
  last=db.scalar(select(CourseAttachment).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==3,CourseAttachment.filename.like('%.docx')))
  from docx import Document
  assert Document(io.BytesIO(storage.get(last.key))).paragraphs[0].text==original['lessons'][0]['title']
 assert c['teacher'].delete('/api/courses/'+cid+'/lessons/1').status_code==200
 new=c['teacher'].get('/api/courses/'+cid).json();assert len(new['lessons'])==3 and new['lessons'][0]['id']==ids[-1]

def test_migration_preserves_legacy_content(clients):
 raw=[{'title':'旧课','content':'必须完整保留的内容','question':'我的问题'}]
 with Session() as db:
  db.add(Course(id='legacy',owner='teacher',title='旧课程',audience='本科微课',summary='旧课程测试',lessons=json.dumps(raw)));db.commit()
 migrate_ids()
 with Session() as db:first=json.loads(db.get(Course,'legacy').lessons);assert first[0]['content']==raw[0]['content'];assert first[0]['id']
 migrate_ids()
 with Session() as db:assert json.loads(db.get(Course,'legacy').lessons)==first

def test_real_course_assets_idempotent_and_export(clients):
 c=clients;v=seed(c);cid=v['courses'][0]
 assert c['teacher'].post('/api/courses/'+cid+'/materials').status_code==200
 assert len(c['teacher'].get('/api/courses/'+cid+'/lessons/0/attachments').json())==2
 r=c['teacher'].get('/api/courses/'+cid+'/workpack');assert r.status_code==200,r.text
 with zipfile.ZipFile(io.BytesIO(r.content)) as z:
  assert z.testzip() is None;manifest=json.loads(z.read('course.json'));assert manifest['lessons'][0]['quiz'];assert len(manifest['assets'])==2
  for a in manifest['assets']:assert hashlib.sha256(z.read(a['path'])).hexdigest()==a['sha256']
  from pptx import Presentation
  ppt=next(a for a in manifest['assets'] if a['name'].endswith('.pptx'));assert len(Presentation(io.BytesIO(z.read(ppt['path']))).slides)>=6
 assert c['student'].get('/api/courses/'+cid+'/workpack').status_code==403

def design(c,monkeypatch):
 v=seed(c);rid=v['resources'][0];c['reviewer'].post('/api/resources/'+rid+'/review',json={'decision':'published'})
 payload={'question':'设计一个面向本科生的农业AI验证微课','audience':'本科微课','minutes':15,'resource_ids':[rid],'request_key':uuid.uuid4().hex}
 assert c['teacher'].post('/api/studio/generate',json=payload).status_code==409
 assert model(c).status_code==200
 content=catalog()['micro']['lessons'][0];content['content']+=' [S1]'
 for scene in content['scenes']:scene['sources']=['S1']
 monkeypatch.setattr(science,'call_model',lambda *a,**k:json.dumps(content,ensure_ascii=False))
 r=c['teacher'].post('/api/studio/generate',json=payload);assert r.status_code==200,r.text
 assert c['teacher'].post('/api/studio/generate',json=payload).json()['id']==r.json()['id'];assert tick()
 j=c['teacher'].get('/api/studio/jobs').json()[0];assert j['state']=='done',j
 return rid,j

def test_sic_course_generation_candidate_then_teacher_gate(clients,monkeypatch):
 c=clients;rid,j=design(c,monkeypatch);url='/api/studio/jobs/'+j['id']+'/apply';payload={'lesson':j['result']['lesson'],'confirmed':True}
 assert c['reviewer'].post(url,json=payload).status_code==404
 assert c['teacher'].post(url,json={**payload,'confirmed':False}).status_code==422
 r=c['teacher'].post(url,json=payload);assert r.status_code==200,r.text;assert r.json()['state']=='draft'
 assert c['teacher'].post(url,json=payload).json()['id']==r.json()['id']
 assert c['student'].get('/api/courses/'+r.json()['id']).status_code==403
 assert 'isolated-not-real-test-key' not in c['teacher'].get('/api/studio/jobs').text

def test_source_withdrawal_blocks_generated_candidate_adoption(clients,monkeypatch):
 c=clients;rid,j=design(c,monkeypatch);assert c['teacher'].post('/api/resources/'+rid+'/review',json={'decision':'withdrawn'}).status_code==200
 assert c['teacher'].post('/api/studio/jobs/'+j['id']+'/apply',json={'lesson':j['result']['lesson'],'confirmed':True}).status_code==409

def test_narration_no_fake_audio_and_stale_video_block(clients):
 c=clients;v=seed(c);cid=v['courses'][0];lesson=c['teacher'].get('/api/courses/'+cid).json()['lessons'][0]
 assert c['teacher'].post('/api/courses/'+cid+'/units/'+lesson['id']+'/narration').status_code==409
 chunks=narration.segments(lesson['scenes']);assert len(chunks)>15 and all(len(x['text'])<=55 for x in chunks)
 with pytest.raises(ValueError):narration.create({'scenes':lesson['scenes']})
 with Session() as db:
  j=Job(owner='teacher',kind='course_video',request_key=uuid.uuid4().hex,state='done',payload='{}',result=json.dumps({'course_id':cid,'lesson_id':lesson['id'],'input_hash':'stale','segments':[]}));db.add(j);db.flush();jid=j.id;db.commit()
 r=c['teacher'].post('/api/courses/'+cid+'/lessons/0/attachments',data={'source_job_id':jid},files={'file':('x.webm',b'test')});assert r.status_code==409
 assert c['other'].get('/api/studio/narrations/'+jid+'/0/file').status_code==404

def test_all_teaching_content_validates():
 for key in ('micro','graduate'):
  for lesson in catalog()[key]['lessons']:LessonIn.model_validate(lesson)

def test_local_pilot_activation_student_learning(tmp_path):
 from test_local_test_mode import config,running,enter
 env=config(tmp_path/'local-data')
 with running(env,tmp_path/'local.log') as c:
  enter(c)
  v=c.post('/api/pilot/install',json={'acknowledged':True,'activate':True});assert v.status_code==200,v.text;ids=v.json()['courses']
  r=c.post('/api/auth/local-session',headers={'X-Agri-Local-Test':'1'},json={'role':'student'});assert r.status_code==200;c.headers['X-CSRF-Token']=r.json()['csrf']
  assert len(c.get('/api/courses').json())==2
  assert c.post('/api/courses/'+ids[0]+'/enroll').status_code==200
  course=c.get('/api/courses/'+ids[0]).json();lid=course['lessons'][0]['id']
  assert len(c.get('/api/courses/'+ids[0]+'/units/'+lid+'/learning').json()['knowledge'])==7
  assert len(c.get('/api/courses/'+ids[0]+'/lessons/0/attachments').json())==2
