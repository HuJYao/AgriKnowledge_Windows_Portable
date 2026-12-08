import json
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select,func
from core.db import *
from core import acquisition,science
TRACKS={
 '科研基础训练':'一、研究对象与目标\n二、文献检索记录与证据矩阵\n三、研究线索与竞争假设\n四、科学问题与待核验证据\n五、个人判断与AI使用说明',
 '实验设计训练':'一、科学问题与假说\n二、变量、对照与处理\n三、取样、重复与样本量依据\n四、数据质量与分析计划\n五、验证、伦理安全与局限',
 '开题报告训练':'一、选题背景与研究意义\n二、文献证据与研究空白\n三、科学问题、目标与假说\n四、研究内容与技术路线\n五、可行性、进度与预期成果\n六、引用与AI使用说明',
 '论文写作训练':'一、写作目标与已有实证材料\n二、引言与问题\n三、材料与方法\n四、结果（仅填写真实已验证数据）\n五、讨论、局限与结论\n六、参考文献与AI使用说明'}
class EntryIn(BaseModel):
 title:str=Field(min_length=2,max_length=200)
 body:str=Field(min_length=30,max_length=50000)
 kind:str='概念知识'
 topic:str='农业智能科学'
 source:str=Field(min_length=2,max_length=1000)
 conditions:str=Field(min_length=2,max_length=2000)
 rights:str=Field(min_length=2,max_length=400)
 course_ids:list[str]=Field(default_factory=list,max_length=30)
class MetaIn(BaseModel):
 kind:str='原始资料';topic:str='农业智能科学'
 source:str=Field(default='',max_length=1000);conditions:str=Field(default='',max_length=2000)
 course_ids:list[str]=Field(default_factory=list,max_length=30)
class DoiIn(BaseModel):doi:str=Field(min_length=6,max_length=260)
class InboxIn(BaseModel):
 enabled:bool=False
 rights:str=Field(min_length=5,max_length=400)
 folder:str=Field(default='',max_length=2000)
class ChatIn(BaseModel):
 question:str=Field(min_length=2,max_length=4000)
 mode:str='学习辅导'
 course_id:str=''
 work_id:str=''
 lesson_index:int=0
 anchor:str=Field(default='',max_length=200)
 selection:str=Field(default='',max_length=1200)
 thread_id:str=''
 request_key:str=Field(min_length=16,max_length=80)
class CourseReviewIn(BaseModel):decision:str;comment:str=Field(min_length=10,max_length=2000)
def install(app,auth,dbdep,teacher,admin,audit,fail,resource_access,resource_view,job_view,local_test):
 def checkmeta(data,db,u):
  if data.kind not in acquisition.KINDS or data.topic not in acquisition.TOPICS:fail(422,'请选择知识类型与主题')
  for cid in data.course_ids:
   c=db.get(Course,cid)
   if not c or (u.role!='admin' and c.owner!=u.id and c.state!='published'):fail(422,'关联课程不存在或无权访问')
 @app.get('/api/knowledge/options')
 def options(u=Depends(auth)):return {'kinds':acquisition.KINDS,'topics':acquisition.TOPICS,'tracks':TRACKS}
 @app.post('/api/knowledge/entries')
 def entry(data:EntryIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);checkmeta(data,db,u)
  raw=(data.title+'\n\n'+data.body+'\n\n来源：'+data.source+'\n适用条件：'+data.conditions).encode('utf-8')
  r,dupe=acquisition.register(db,u.id,data.title,'knowledge.txt',raw,data.rights,{'kind':data.kind,'topic':data.topic,'source':data.source,'conditions':data.conditions,'course_ids':json.dumps(data.course_ids),'acquisition':'人工整理'})
  db.commit();return {'resource':resource_view(r),'duplicate':dupe}
 @app.put('/api/knowledge/{rid}/metadata')
 def metadata(rid:str,data:MetaIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);r=resource_access(db,rid,u)
  if u.role!='admin' and r.owner!=u.id:fail(403,'仅资源负责人或管理员可编辑')
  if r.state not in ('draft','withdrawn'):fail(409,'请在解析完成、未发布状态编辑；已发布内容需先撤回')
  checkmeta(data,db,u);m=db.get(KnowledgeMeta,rid)
  if not m:m=KnowledgeMeta(resource_id=rid);db.add(m)
  for k in ['kind','topic','source','conditions']:setattr(m,k,getattr(data,k))
  m.course_ids=json.dumps(data.course_ids);audit(db,u,'knowledge_metadata',rid);db.commit();return {'ok':True}
 @app.get('/api/knowledge/literature')
 def literature(q:str='',doi:str='',u=Depends(auth)):
  teacher(u)
  if not doi and not 2<=len(q.strip())<=300:fail(422,'输入2至300字关键词或DOI')
  try:return {'items':acquisition.crossref(q,doi),'notice':'仅检索题录，不自动获取全文；题录不作为科学结论证据。'}
  except ValueError as e:fail(502,str(e))
  except Exception:fail(502,'外部文献源连接失败，请检查网络或稍后重试；可改用本地文件上传')
 @app.post('/api/knowledge/literature/import')
 def literature_import(data:DoiIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  try:w=acquisition.crossref(doi=data.doi)[0]
  except Exception:fail(502,'无法核对DOI元数据，未导入')
  raw=('文献线索，仅为题录，不包含全文和科研结论。\n'+json.dumps(w,ensure_ascii=False,indent=2)).encode()
  r,dupe=acquisition.register(db,u.id,w['title'],'citation.txt',raw,'Crossref题录元数据；全文需另行取得合法使用权',{'kind':'文献线索','topic':'农业智能科学','source':w['url'],'conditions':'仅用于发现文献；未阅读全文，不能据此推断研究结论','acquisition':'Crossref DOI','evidence_eligible':0})
  db.commit();return {'resource':resource_view(r),'duplicate':dupe}
 @app.get('/api/knowledge/inbox')
 def inbox(db=Depends(dbdep),u=Depends(auth)):
  admin(u);cfg=db.get(Setting,'inbox_config');log=db.get(Setting,'inbox_status')
  return {'available':local_test,'folder':((json.loads(cfg.value) if cfg else {}).get('folder') or str(DATA/'inbox')) if local_test else '', 'config':json.loads(cfg.value) if cfg else {'enabled':False,'rights':''},'scan':json.loads(log.value) if log else None}
 @app.put('/api/knowledge/inbox')
 def inbox_set(data:InboxIn,db=Depends(dbdep),u=Depends(auth)):
  admin(u)
  if not local_test:fail(403,'自动目录导入仅在本机测试模式开放')
  folder=Path(data.folder.strip() or DATA/'inbox')
  if not folder.is_absolute():fail(422,'请填写绝对路径，例如 D:\\教学资料')
  if folder==DATA/'inbox':folder.mkdir(exist_ok=True)
  if not folder.is_dir():fail(422,'文件夹不存在或无法访问，请先确认网盘文件已下载到本机')
  data.folder=str(folder.resolve())
  s=db.get(Setting,'inbox_config');value=json.dumps({**data.model_dump(),'owner':u.id},ensure_ascii=False)
  if s:s.value=value
  else:db.add(Setting(key='inbox_config',value=value))
  audit(db,u,'inbox_configured');db.commit();return {'ok':True}
 @app.post('/api/knowledge/inbox/preview')
 def inbox_preview(data:InboxIn,u=Depends(auth)):
  admin(u)
  if not local_test:fail(403,'仅本机模式可用')
  folder=Path(data.folder.strip() or DATA/'inbox')
  if not folder.is_absolute() or not folder.is_dir():fail(422,'请选择存在的绝对目录')
  try:
   items=[{'name':f.name,'size':f.stat().st_size,'supported':f.suffix.lower() in ('.txt','.md','.pdf','.docx')} for f in sorted(folder.iterdir())[:1000] if f.is_file() and not f.is_symlink()]
  except OSError:fail(422,'目录无法读取，请检查权限或下载网盘文件')
  return {'items':items,'notice':'只扫描顶层最多1000项；支持TXT、MD、PDF、DOCX，每份5MB以内。预览不会导入。'}
 @app.post('/api/knowledge/inbox/run')
 def inbox_run(db=Depends(dbdep),u=Depends(auth)):
  admin(u)
  if not local_test:fail(403,'仅本机模式可用')
  cfg=db.get(Setting,'inbox_config')
  if not cfg:fail(422,'请先保存导入设置')
  folder=Path((json.loads(cfg.value) if cfg else {}).get('folder') or DATA/'inbox')
  if not folder.is_dir():fail(422,'目录已不可用，请重新选择')
  acquisition.scan_inbox(force=True)
  return {'ok':True}
 @app.get('/api/chat/threads')
 def threads(db=Depends(dbdep),u=Depends(auth)):
  return [{'id':t.id,'title':t.title} for t in db.scalars(select(ChatThread).where(ChatThread.owner==u.id).order_by(ChatThread.created.desc()).limit(50))]
 @app.get('/api/chat/threads/{tid}')
 def messages(tid:str,db=Depends(dbdep),u=Depends(auth)):
  t=db.get(ChatThread,tid)
  if not t or t.owner!=u.id:fail(404,'对话不存在')
  jobs=list(db.scalars(select(Job).where(Job.owner==u.id,Job.kind=='chat').order_by(Job.created)))
  return {'id':t.id,'items':[job_view(j) for j in jobs if json.loads(j.payload).get('thread_id')==tid][-40:]}
 @app.post('/api/chat')
 def chat(data:ChatIn,db=Depends(dbdep),u=Depends(auth)):
  if data.mode not in ('学习辅导','知识问答','科研训练','平台操作'):fail(422,'对话模式不合法')
  old=db.scalar(select(Job).where(Job.owner==u.id,Job.request_key==data.request_key))
  if old:
   if old.kind!='chat':fail(409,'请求标识已用于其他任务')
   return {**job_view(old),'thread_id':json.loads(old.payload)['thread_id']}
  cfg=science.config(db)
  if not cfg:fail(409,'请先在平台管理中保存并测试模型配置，AI对话才会调用真实模型')
  q=select(Job).where(Job.owner==u.id,Job.kind.in_(['science','chat']))
  if db.scalar(select(func.count()).select_from(q.where(Job.state.in_(['queued','running'])).subquery()))>=2:fail(429,'已有两项AI任务处理中')
  if db.scalar(select(func.count()).select_from(q.where(Job.created>now()-86400).subquery()))>=50:fail(429,'今日AI任务已达50次限额')
  t=db.get(ChatThread,data.thread_id) if data.thread_id else None
  if data.thread_id and (not t or t.owner!=u.id):fail(404,'对话不存在')
  if not t:t=ChatThread(owner=u.id,title=data.question[:70]);db.add(t);db.flush()
  jobs=list(db.scalars(select(Job).where(Job.owner==u.id,Job.kind=='chat').order_by(Job.created.desc()).limit(200)))
  if any(json.loads(j.payload).get('thread_id')==t.id and j.state in ('queued','running') for j in jobs):fail(409,'请等待本轮回复完成')
  history=[]
  for j in reversed(jobs):
   p=json.loads(j.payload)
   if p.get('thread_id')==t.id and j.state=='done' and j.result:
    history.extend([{'role':'user','content':p['question'][:2000]},{'role':'assistant','content':json.loads(j.result).get('answer','')[:4000]}])
  context=''
  if data.course_id:
   c=db.get(Course,data.course_id)
   if not c or (c.owner!=u.id and u.role!='admin' and (c.state!='published' or not db.scalar(select(Enrollment.id).where(Enrollment.user_id==u.id,Enrollment.course_id==c.id)))):fail(403,'无权使用此课程上下文')
   lessons=json.loads(c.lessons)
   if not 0<=data.lesson_index<len(lessons):fail(422,'单元不存在')
   unit={k:v for k,v in lessons[data.lesson_index].items() if k not in ('quiz',)}
   context=json.dumps({'课程':c.title,'定位':data.anchor,'学生选中内容':data.selection,'单元':unit},ensure_ascii=False)[:10000]
  if data.work_id:
   w=db.get(Work,data.work_id)
   if not w or w.owner!=u.id:fail(403,'无权访问此工作稿')
   context=json.dumps({'工作稿标题':w.title,'保存版本':w.revision,'正文':w.body[:8000]},ensure_ascii=False)
  payload={'context':context,'question':data.question,'task_type':data.mode,'mode':data.mode,'thread_id':t.id,'history':history[-8:],'model':cfg}
  j=Job(owner=u.id,kind='chat',request_key=data.request_key,payload=json.dumps(payload,ensure_ascii=False));db.add(j);db.flush();audit(db,u,'chat_requested',j.id);db.commit()
  return {**job_view(j),'thread_id':t.id}
 @app.get('/api/courses/{cid}/reviews')
 def course_reviews(cid:str,db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  return [{'reviewer':db.get(User,r.reviewer).name,'decision':r.decision,'comment':r.comment,'created':r.created} for r in db.scalars(select(CourseReview).where(CourseReview.course_id==cid).order_by(CourseReview.created))]
 @app.post('/api/courses/{cid}/review')
 def course_review(cid:str,data:CourseReviewIn,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);c=db.get(Course,cid)
  if not c or c.state!='pending_review':fail(409,'课程不在待审核状态')
  if c.owner==u.id and not local_test:fail(403,'正式模式须由另一教师审核课程')
  if data.decision not in ('published','returned'):fail(422,'审核结论不正确')
  c.state='published' if data.decision=='published' else 'draft'
  db.add(CourseReview(course_id=cid,reviewer=u.id,decision=('local_test_' if local_test and c.owner==u.id else '')+data.decision,comment=data.comment));audit(db,u,'course_review_'+data.decision,cid);db.commit();return {'ok':True}
