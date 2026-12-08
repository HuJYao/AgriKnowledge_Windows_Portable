import json,hashlib,sys,re
from fastapi import Depends,Response
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from sqlalchemy import select,func,update
from sqlalchemy.exc import IntegrityError
from core.db import *
from core.lessons import LessonIn,with_ids
from core import curriculum,science
from core import storage
from core.pilot_content import catalog,KNOWLEDGE

class PilotIn(BaseModel):acknowledged:bool=False;activate:bool=False
class PositionIn(BaseModel):
 scene:int=Field(default=0,ge=0,le=150)
 attachment_id:str=Field(default='',max_length=40)
 seconds:float=Field(default=0,ge=0,le=86400)
class NoteIn(BaseModel):body:str=Field(max_length=12000)
class QuestionIn(BaseModel):question:str=Field(min_length=3,max_length=3000);anchor:str=Field(default='',max_length=200)
class AnswerIn(BaseModel):answer:str=Field(min_length=3,max_length=5000)
class AttemptIn(BaseModel):answers:list[int]=Field(max_length=10)
class GenerateIn(BaseModel):
 question:str=Field(min_length=10,max_length=3000)
 audience:str='本科微课'
 minutes:int=Field(default=15,ge=5,le=90)
 resource_ids:list[str]=Field(min_length=1,max_length=8)
 request_key:str=Field(min_length=16,max_length=80)
class ApplyIn(BaseModel):lesson:LessonIn;confirmed:bool=False

def install_learning(app,auth,dbdep,teacher,admin,audit,fail,course_access,course_view,job_view,local_test):
 def unit(db,cid,lid,u):
  c=course_access(db,cid,u)
  for index,l in enumerate(json.loads(c.lessons)):
   if l.get('id')==lid:return c,l,index
  fail(404,'学习单元不存在或已变更，请重新打开课程')
 def job_for(db,jid,u,kind='course_design'):
  j=db.get(Job,jid)
  if not j or j.owner!=u.id or j.kind!=kind:fail(404,'制作任务不存在')
  return j
 def qview(q,db):return {'id':q.id,'course_id':q.course_id,'lesson_id':q.lesson_id,'question':q.question,'answer':q.answer,'anchor':q.anchor,'student':db.get(User,q.user_id).name,'course_title':db.get(Course,q.course_id).title,'created':q.created,'answered':q.answered}
 @app.post('/api/courses/{cid}/units/{lid}/start')
 def start_unit(cid:str,lid:str,db=Depends(dbdep),u=Depends(auth)):
  unit(db,cid,lid,u)
  if u.role!='student':fail(403,'仅学生可登记学习状态')
  key=(u.id,cid,lid)
  if db.get(StudyNote,key) is None:
   db.add(StudyNote(user_id=u.id,course_id=cid,lesson_id=lid,body=''))
   try:db.commit()
   except IntegrityError:
    db.rollback()
    if db.get(StudyNote,key) is None:raise
  return {'ok':True}
 @app.put('/api/courses/{cid}/units/{lid}/note')
 def save_note(cid:str,lid:str,data:NoteIn,db=Depends(dbdep),u=Depends(auth)):
  unit(db,cid,lid,u)
  if u.role!='student':fail(403,'仅学生可保存个人笔记')
  key=(u.id,cid,lid)
  note=db.get(StudyNote,key)
  if note is None:
   note=StudyNote(user_id=u.id,course_id=cid,lesson_id=lid)
   db.add(note)
  note.body=data.body
  try:db.commit()
  except IntegrityError:
   db.rollback()
   existing=db.get(StudyNote,key)
   if existing is None:raise
   existing.body=data.body;db.commit()
  return {'body':data.body}
 @app.get('/api/hub')
 def hub(db=Depends(dbdep),u=Depends(auth)):
  seed=db.get(Setting,'pilot_bundle_050');published=select(Course).where(Course.state=='published')
  enrolls=list(db.scalars(select(Enrollment.course_id).where(Enrollment.user_id==u.id)))
  recent=[]
  for p in db.scalars(select(LearningPosition).where(LearningPosition.user_id==u.id).order_by(LearningPosition.updated.desc()).limit(4)):
   c=db.get(Course,p.course_id)
   if c and (c.state=='published' or c.owner==u.id):recent.append({'course_id':c.id,'title':c.title,'lesson_id':p.lesson_id,'position':json.loads(p.position)})
  return {'pilot':json.loads(seed.value) if seed else None,'knowledge':db.scalar(select(func.count()).select_from(Resource).where(Resource.state=='published')),'courses':db.scalar(select(func.count()).select_from(published.subquery())),'enrolled':len(enrolls),'recent':recent,'ai_configured':bool(science.config(db)),'pending_questions':db.scalar(select(func.count()).select_from(LessonQuestion).join(Course).where(Course.owner==u.id,LessonQuestion.answer=='')) if u.role!='student' else 0,'notice':'学习与训练记录保存在当前数据库；视频时长不自动折算学时或学分。'}
 @app.get('/api/pilot/catalog')
 def pilot_catalog(u=Depends(auth)):
  teacher(u)
  data=catalog();return {**data,'knowledge':[{'title':x[1],'body':x[3],'conditions':x[4]} for x in KNOWLEDGE]}
 @app.post('/api/pilot/install')
 def pilot_install(data:PilotIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  if not data.acknowledged:fail(422,'请先核对示范内容及教学样例说明')
  if data.activate and not local_test:fail(403,'正式模式仅导入草稿，须另一教师审核后发布')
  result=curriculum.install_pilot(db,u.id,data.activate);db.commit();return result
 @app.get('/api/knowledge/map')
 def knowledge_map(db=Depends(dbdep),u=Depends(auth)):
  rows=db.execute(select(Resource,KnowledgeMeta).join(KnowledgeMeta).where(Resource.state=='published').order_by(Resource.created.desc()).limit(200)).all()
  return {'nodes':[{'id':r.id,'title':r.title,'kind':m.kind,'topic':m.topic,'conditions':m.conditions,'courses':json.loads(m.course_ids)} for r,m in rows],'notice':'按已发布知识与课程引用组织；显示最近200项，完整资料请在知识库分页检索。关系表示教学引用，不代表已验证的科学因果。'}
 @app.get('/api/courses/{cid}/units/{lid}/learning')
 def learning(cid:str,lid:str,db=Depends(dbdep),u=Depends(auth)):
  c,l,index=unit(db,cid,lid,u)
  p=db.scalar(select(LearningPosition).where(LearningPosition.user_id==u.id,LearningPosition.course_id==cid,LearningPosition.lesson_id==lid))
  a=list(db.scalars(select(QuizAttempt).where(QuizAttempt.user_id==u.id,QuizAttempt.course_id==cid,QuizAttempt.lesson_id==lid).order_by(QuizAttempt.created.desc()).limit(5)))
  evidence=[]
  for rid in l.get('knowledge_ids',[]):
   r=db.get(Resource,rid);m=db.get(KnowledgeMeta,rid)
   if r and r.state=='published':evidence.append({'id':rid,'title':r.title,'source':m.source if m else r.filename,'conditions':m.conditions if m else ''})
  note=db.get(StudyNote,(u.id,cid,lid))
  return {'note':note.body if note else '', 'position':json.loads(p.position) if p else {},'attempts':[{'id':x.id,'created':x.created,**json.loads(x.result)} for x in a],'knowledge':evidence,'reflection':db.scalar(select(Completion.reflection).where(Completion.user_id==u.id,Completion.course_id==cid,Completion.lesson_index==index)) or ''}
 @app.put('/api/courses/{cid}/units/{lid}/position')
 def position(cid:str,lid:str,data:PositionIn,db=Depends(dbdep),u=Depends(auth)):
  c,l,_=unit(db,cid,lid,u)
  if data.attachment_id:
   a=db.get(CourseAttachment,data.attachment_id)
   if not a or a.course_id!=cid or a.lesson_index!=_:fail(422,'媒体不属于当前单元')
  p=db.scalar(select(LearningPosition).where(LearningPosition.user_id==u.id,LearningPosition.course_id==cid,LearningPosition.lesson_id==lid))
  if not p:p=LearningPosition(user_id=u.id,course_id=cid,lesson_id=lid);db.add(p)
  p.position=json.dumps(data.model_dump());p.updated=now()
  try:db.commit()
  except IntegrityError:
   db.rollback();db.execute(update(LearningPosition).where(LearningPosition.user_id==u.id,LearningPosition.course_id==cid,LearningPosition.lesson_id==lid).values(position=json.dumps(data.model_dump()),updated=now()));db.commit()
  return {'ok':True}
 @app.post('/api/courses/{cid}/units/{lid}/quiz')
 def attempt(cid:str,lid:str,data:AttemptIn,db=Depends(dbdep),u=Depends(auth)):
  c,l,_=unit(db,cid,lid,u);quiz=l.get('quiz',[])
  if not quiz or len(data.answers)!=len(quiz):fail(422,'请完成本单元全部练习')
  if any(a<0 or a>=len(q['options']) for a,q in zip(data.answers,quiz)):fail(422,'答案选项不合法')
  rows=[{'question':q['question'],'answer':q['answer'],'chosen':a,'correct':a==q['answer'],'explanation':q['explanation']} for a,q in zip(data.answers,quiz)]
  result={'correct':sum(r['correct'] for r in rows),'total':len(rows),'items':rows,'notice':'用于自我检查，不是教师评分或正式成绩。'}
  a=QuizAttempt(user_id=u.id,course_id=cid,lesson_id=lid,answers=json.dumps(data.answers),result=json.dumps(result,ensure_ascii=False));db.add(a);db.commit();return result
 @app.get('/api/courses/{cid}/units/{lid}/questions')
 def questions(cid:str,lid:str,db=Depends(dbdep),u=Depends(auth)):
  c,l,_=unit(db,cid,lid,u);q=select(LessonQuestion).where(LessonQuestion.course_id==cid,LessonQuestion.lesson_id==lid)
  if c.owner!=u.id:q=q.where(LessonQuestion.user_id==u.id)
  return [qview(x,db) for x in db.scalars(q.order_by(LessonQuestion.created.desc()).limit(100))]
 @app.post('/api/courses/{cid}/units/{lid}/questions')
 def ask(cid:str,lid:str,data:QuestionIn,db=Depends(dbdep),u=Depends(auth)):
  unit(db,cid,lid,u);q=LessonQuestion(user_id=u.id,course_id=cid,lesson_id=lid,anchor=data.anchor,question=data.question);db.add(q);db.flush();audit(db,u,'lesson_question',q.id);db.commit();return qview(q,db)
 @app.get('/api/teaching/questions')
 def teaching_questions(course_id:str='',page:int=1,db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  query=select(LessonQuestion).join(Course).where(Course.owner==u.id)
  if not course_id:
   return [qview(x,db) for x in db.scalars(query.order_by(LessonQuestion.created.desc()).limit(100))]
  if not db.scalar(select(Course.id).where(Course.id==course_id,Course.owner==u.id)):fail(403,'仅任课教师可查看课程提问')
  page=max(1,page)
  rows=list(db.scalars(query.where(LessonQuestion.course_id==course_id).order_by(LessonQuestion.created.desc(),LessonQuestion.id.desc()).offset((page-1)*100).limit(101)))
  return {'items':[qview(x,db) for x in rows[:100]],'has_more':len(rows)>100,'page':page}
 @app.post('/api/teaching/questions/{qid}/answer')
 def answer(qid:str,data:AnswerIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);q=db.get(LessonQuestion,qid)
  if not q or db.get(Course,q.course_id).owner!=u.id:fail(403,'仅任课教师可以回复')
  if not db.execute(update(LessonQuestion).where(LessonQuestion.id==qid,LessonQuestion.answer=='').values(answer=data.answer,teacher=u.id,answered=now())).rowcount:fail(409,'此提问已经回复，保留原回复；可另发补充问题')
  audit(db,u,'lesson_answer',qid);db.commit();return {'ok':True}
 @app.post('/api/courses/{cid}/units/{lid}/training')
 def training(cid:str,lid:str,db=Depends(dbdep),u=Depends(auth)):
  c,l,_=unit(db,cid,lid,u);key='unit_work:'+hashlib.sha256((u.id+':'+cid+':'+lid).encode()).hexdigest()[:48];s=db.get(Setting,key)
  if s and (w:=db.get(Work,s.value)) and w.owner==u.id:return {'id':w.id,'existing':True}
  w=Work(owner=u.id,course_id=cid,title=(l['title']+' · 科研训练')[:200],body=l.get('training') or '一、问题与证据\n\n二、研究假说\n\n三、验证计划\n\n四、AI使用说明');db.add(w);db.flush();db.add(WorkProfile(work_id=w.id,track='科研基础训练'))
  if s:s.value=w.id
  else:db.add(Setting(key=key,value=w.id))
  audit(db,u,'unit_training_started',w.id);db.commit();return {'id':w.id,'existing':False}
 @app.get('/api/studio/jobs')
 def studio_jobs(db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  return [job_view(j) for j in db.scalars(select(Job).where(Job.owner==u.id,Job.kind.in_(['course_design','course_video'])).order_by(Job.created.desc()).limit(30))]
 @app.post('/api/courses/{cid}/units/{lid}/narration')
 def narration(cid:str,lid:str,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);c,l,index=unit(db,cid,lid,u)
  if c.owner!=u.id and u.role!='admin':fail(403,'仅课程负责人可制作视频')
  if c.state!='draft':fail(409,'请先创建修订版，再为草稿制作视频')
  if sys.platform!='win32':fail(409,'自动配音需要Windows中文语音。此环境可使用课件、讲稿、上传视频和录屏。')
  from core.narration import segments
  try:segments(l.get('scenes',[]))
  except ValueError as e:fail(422,str(e))
  digest=hashlib.sha256(json.dumps(l.get('scenes'),ensure_ascii=False,sort_keys=True).encode()).hexdigest();key='narrate:'+hashlib.sha256((cid+lid+digest).encode()).hexdigest()
  old=db.scalar(select(Job).where(Job.owner==u.id,Job.request_key==key))
  if old and old.state in ('queued','running','done'):return job_view(old)
  if old:old.state='queued';old.error='';old.lease='';db.commit();return job_view(old)
  if db.scalar(select(func.count()).select_from(Job).where(Job.owner==u.id,Job.state.in_(['queued','running'])))>=2:fail(429,'请等待已有任务完成')
  p={'question':l['title'],'task_type':'本机配音与字幕','course_id':cid,'lesson_id':lid,'lesson_index':index,'input_hash':digest,'scenes':l['scenes']}
  j=Job(owner=u.id,kind='course_video',request_key=key,payload=json.dumps(p,ensure_ascii=False));db.add(j);db.flush();audit(db,u,'narration_requested',j.id);db.commit();return job_view(j)
 @app.get('/api/studio/narrations/{jid}/{segment}/file')
 def narration_file(jid:str,segment:int,db=Depends(dbdep),u=Depends(auth)):
  j=job_for(db,jid,u,'course_video')
  if j.state!='done':fail(409,'配音尚未完成')
  result=json.loads(j.result)
  if not 0<=segment<len(result['segments']):fail(404,'片段不存在')
  return FileResponse(storage.local_path(result['segments'][segment]['key']),media_type='audio/wav')
 @app.post('/api/studio/generate')
 def generate(data:GenerateIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  if data.audience not in ('本科微课','研究生网络课程'):fail(422,'请选择本科或研究生课程')
  old=db.scalar(select(Job).where(Job.owner==u.id,Job.request_key==data.request_key))
  if old:
   if old.kind!='course_design':fail(409,'请求标识已经用于其他任务')
   return job_view(old)
  cfg=science.config(db)
  if not cfg:fail(409,'请先配置真实模型。示范课程、手工课件制作和学习功能仍可使用。')
  if db.scalar(select(func.count()).select_from(Job).where(Job.owner==u.id,Job.state.in_(['queued','running'])))>=2:fail(429,'请等待当前制作任务完成')
  if db.scalar(select(func.count()).select_from(Job).where(Job.owner==u.id,Job.kind=='course_design',Job.created>now()-86400))>=20:fail(429,'今日课程生成已达20次，请先核对已有候选')
  try:e=curriculum.source_snapshot(db,data.resource_ids)
  except ValueError as ex:fail(422,str(ex))
  payload={**data.model_dump(),'evidence':e,'model':cfg,'task_type':'SIC课程设计'}
  j=Job(owner=u.id,kind='course_design',request_key=data.request_key,payload=json.dumps(payload,ensure_ascii=False));db.add(j);db.flush();audit(db,u,'course_design_requested',j.id);db.commit();return job_view(j)
 @app.post('/api/studio/jobs/{jid}/apply')
 def apply(jid:str,data:ApplyIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);j=job_for(db,jid,u)
  if j.state!='done' or not j.result:fail(409,'课程生成尚未成功')
  if not data.confirmed:fail(422,'请先核对候选内容和来源')
  saved=db.get(Setting,'studio_applied:'+jid)
  if saved:return course_view(db.get(Course,saved.value),u,db,True)
  r=json.loads(j.result)
  try:curriculum.check_sources(db,r['evidence'])
  except ValueError as ex:fail(409,str(ex))
  l=data.lesson.model_dump();l['knowledge_ids']=[e['resource_id'] for e in r['evidence']]
  cited=set(re.findall(r'\[(S\d+)\]',json.dumps(l,ensure_ascii=False)));available={e['id'] for e in r['evidence']}
  if not cited or not cited<=available or any(not set(s['sources'])<=available for s in l['scenes']):fail(422,'修改后的候选包含缺失或未知的来源编号，请核对')
  c=Course(owner=u.id,title=l['title'],audience=r['audience'],summary='基于所选专业知识生成的课程草稿；已由教师接收，待完整审核发布。',lessons=json.dumps(with_ids([l]),ensure_ascii=False));db.add(c);db.flush();curriculum.create_course_assets(db,c)
  for e in r['evidence']:
   m=db.get(KnowledgeMeta,e['resource_id'])
   if m:m.course_ids=json.dumps(list(dict.fromkeys(json.loads(m.course_ids)+[c.id])))
  db.add(Setting(key='studio_applied:'+jid,value=c.id));audit(db,u,'course_candidate_to_draft',c.id);db.commit();return course_view(c,u,db,True)
 @app.get('/api/courses/{cid}/workpack')
 def workpack(cid:str,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);c=course_access(db,cid,u)
  if c.owner!=u.id and u.role!='admin':fail(403,'仅课程负责人可导出教师作品包')
  total=db.scalar(select(func.sum(CourseAttachment.size)).where(CourseAttachment.course_id==cid)) or 0
  if total>150*1024*1024:fail(422,'资料超过150MB，请用完整数据备份功能导出，避免占满运行内存')
  try:raw=curriculum.export_course(db,c)
  except ValueError as ex:fail(409,str(ex))
  return Response(raw,media_type='application/zip',headers={'Content-Disposition':'attachment; filename="AgriKnowledge_Course_Workpack.zip"'})
 @app.post('/api/courses/{cid}/materials')
 def materials(cid:str,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);c=course_access(db,cid,u)
  if c.owner!=u.id and u.role!='admin':fail(403,'仅课程负责人可制作资料')
  if c.state!='draft':fail(409,'请先创建修订草稿')
  if storage.BACKEND!='local':fail(409,'当前资料制作支持本地存储')
  for i,l in enumerate(json.loads(c.lessons)):
   count=db.scalar(select(func.count()).select_from(CourseAttachment).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==i))
   if count>28:fail(422,'单元附件接近30份上限，请先整理已有附件')
  curriculum.create_course_assets(db,c);audit(db,u,'course_materials_created',cid);db.commit();return {'ok':True}
