import os,re,json,hashlib,secrets,httpx
from pathlib import Path
from contextlib import asynccontextmanager
from urllib.parse import quote
from fastapi import FastAPI,HTTPException,Request,Response,Depends,UploadFile,File,Form
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from sqlalchemy import select,func,update,delete,text
from sqlalchemy.exc import IntegrityError
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError,InvalidHashError
from core.db import *
from core import storage,science,acquisition
from core.lessons import LessonIn,with_ids,migrate_ids,remap_attachments
from core.local_access import validate_local_mode,valid_local_request
BUILD='AKSP-KNOWLEDGE-0.5.2-20261116'
LOCAL_TEST=os.getenv('AGRI_LOCAL_TEST_MODE')=='1'
ph=PasswordHasher(time_cost=3,memory_cost=65536,parallelism=2);DUMMY=ph.hash(secrets.token_urlsafe(32))
SECURE=os.getenv('COOKIE_SECURE','0')=='1';ORIGIN=os.getenv('PUBLIC_ORIGIN','').rstrip('/')
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def fail(n,s):raise HTTPException(n,s)
def dbdep():
 with Session() as db:yield db
def audit(db,u,action,target=''):db.add(Audit(actor=u.id if isinstance(u,User) else u,action=action,target=target))
def userview(u):return {'id':u.id,'username':u.username,'name':u.name,'role':u.role,'must_change':bool(u.must_change) and not LOCAL_TEST}
def local_admin(db):
 saved=db.get(Setting,'local_test_admin_id');u=db.get(User,saved.value) if saved else None
 if not u or u.role!='admin':u=db.scalar(select(User).where(User.role=='admin').order_by(User.id).limit(1))
 if not u:
  u=User(username='local-test-'+uid()[:12],name='本机测试管理员',role='admin',password=ph.hash(secrets.token_urlsafe(48)),must_change=0);db.add(u);db.flush();audit(db,u,'local_test_identity_created')
 if saved:saved.value=u.id
 else:db.add(Setting(key='local_test_admin_id',value=u.id))
 return u
def teacher(u):
 if u.role not in ('teacher','admin'):fail(403,'需要教师权限')
def admin(u):
 if u.role!='admin':fail(403,'需要管理员权限')
def auth(request:Request,db=Depends(dbdep)):
 token=request.cookies.get('agri_session','');s=db.get(LoginSession,digest(token)) if token else None
 if not s or s.expires<now():fail(401,'请登录，或会话已过期')
 if s.csrf.startswith('local-test.') and not LOCAL_TEST:fail(401,'本机测试会话已停用，请使用正式账号登录')
 u=db.get(User,s.user_id)
 if not u:fail(401,'账号不存在')
 if request.method not in ('GET','HEAD','OPTIONS') and not secrets.compare_digest(s.csrf,request.headers.get('X-CSRF-Token','')):fail(403,'请求校验失败，请重新登录')
 if u.must_change and not LOCAL_TEST and request.url.path not in ('/api/auth/me','/api/auth/password','/api/auth/logout'):fail(403,'请先修改初始密码')
 request.state.session=s;return u
def course_access(db,cid,u,required=True):
 c=db.get(Course,cid)
 if not c:fail(404,'课程不存在')
 if c.owner==u.id or u.role=='admin' or (u.role=='teacher' and c.state=='published'):return c
 if c.state!='published':fail(403,'课程未发布')
 if required and not db.scalar(select(Enrollment.id).where(Enrollment.user_id==u.id,Enrollment.course_id==cid)):fail(403,'请先选课')
 return c
@asynccontextmanager
async def lifespan(app):
 if LOCAL_TEST:validate_local_mode()
 init_db()
 migrate_ids()
 if LOCAL_TEST:
  with Session() as db:local_admin(db);db.commit()
 if SECURE and not ORIGIN:raise RuntimeError('生产环境需配置PUBLIC_ORIGIN')
 yield
app=FastAPI(title='农业智能科学数字知识平台',version='0.1.0',lifespan=lifespan,docs_url=None,redoc_url=None)
@app.middleware('http')
async def security(request,call_next):
 if LOCAL_TEST and not valid_local_request(request.client.host if request.client else '',request.headers.get('host',''),request.headers,os.getenv('PORT','8768')):return JSONResponse({'detail':'本机测试入口仅接受127.0.0.1直接访问'},403)
 if request.method not in ('GET','HEAD','OPTIONS'):
  origin=request.headers.get('origin');expected=ORIGIN or str(request.base_url).rstrip('/')
  if origin and origin!=expected:return JSONResponse({'detail':'跨站请求被拒绝'},403)
  try:length=int(request.headers.get('content-length','0'))
  except ValueError:return JSONResponse({'detail':'请求长度无效'},400)
  limit=(513 if request.url.path.endswith('/attachments') or request.url.path=='/api/knowledge/media' else 30 if '/studio' in request.url.path else 6)*1024*1024
  if length>limit:return JSONResponse({'detail':'上传超过大小上限'},413)
 try:r=await call_next(request)
 except Exception:
  import logging
  logging.getLogger(__name__).exception('Request failed: %s',request.url.path)
  r=JSONResponse({'detail':'服务处理失败，请查看启动日志并重试','code':'INTERNAL_ERROR'},500)
 r.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'same-origin','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"})
 if request.url.path.endswith('/file') and r.headers.get('content-type','').startswith('application/pdf'):
  r.headers['X-Frame-Options']='SAMEORIGIN';r.headers['Content-Security-Policy']=r.headers['Content-Security-Policy'].replace("frame-ancestors 'none'","frame-ancestors 'self'")
 if request.url.path.startswith('/api'):r.headers['Cache-Control']='no-store'
 if SECURE:r.headers['Strict-Transport-Security']='max-age=31536000'
 return r
@app.get('/livez')
def live():return {'ok':True,'build':BUILD}
@app.get('/readyz')
def ready(db=Depends(dbdep)):
 try:db.execute(text('SELECT 1'));return {'ok':True,'database_live_checked':True,'cos_live_checked':False,'build':BUILD}
 except Exception:return JSONResponse({'ok':False,'database_live_checked':False},503)
@app.get('/api/public')
def public(db=Depends(dbdep)):return {'build':BUILD,'initialized':bool(db.scalar(select(func.count()).select_from(User))),'storage':storage.BACKEND,'preview':getattr(app.state,'preview',False),'local_test':LOCAL_TEST}
class LocalEntry(BaseModel):role:str='teacher'
if LOCAL_TEST:
 @app.post('/api/auth/local-session')
 def local_session(request:Request,response:Response,data:LocalEntry=LocalEntry(),db=Depends(dbdep)):
  if request.headers.get('X-Agri-Local-Test')!='1':fail(403,'请通过本机平台页面进入')
  if data.role not in ('teacher','student'):fail(422,'请选择教师或学生入口')
  if data.role=='teacher':u=local_admin(db)
  else:
   saved=db.get(Setting,'local_test_student_id');u=db.get(User,saved.value) if saved else None
   if not u or u.role!='student':
    u=User(username='local-student-'+uid()[:12],name='本机学生体验',role='student',password=ph.hash(secrets.token_urlsafe(48)));db.add(u);db.flush()
    if saved:saved.value=u.id
    else:db.add(Setting(key='local_test_student_id',value=u.id))
  old=request.cookies.get('agri_session','');existing=db.get(LoginSession,digest(old)) if old else None
  if existing and existing.user_id==u.id and existing.csrf.startswith('local-test.') and existing.expires>now():return {'user':userview(u),'csrf':existing.csrf}
  if existing:db.delete(existing)
  raw=secrets.token_urlsafe(40);csrf='local-test.'+secrets.token_urlsafe(32)
  db.add(LoginSession(token=digest(raw),user_id=u.id,csrf=csrf,expires=now()+86400));db.execute(delete(LoginSession).where(LoginSession.expires<now()));audit(db,u,'local_test_session');db.commit()
  response.set_cookie('agri_session',raw,httponly=True,secure=False,samesite='strict',max_age=86400,path='/')
  return {'user':userview(u),'csrf':csrf}
class LoginIn(BaseModel):username:str=Field(min_length=1,max_length=100);password:str=Field(min_length=1,max_length=128);portal:str='' 
@app.post('/api/auth/login')
def login(data:LoginIn,request:Request,response:Response,db=Depends(dbdep)):
 username=data.username.strip().lower();actor=digest((request.client.host if request.client else '')+':'+username)
 if db.scalar(select(func.count()).select_from(Audit).where(Audit.actor==actor,Audit.action=='login_failed',Audit.at>now()-900))>=10:fail(429,'尝试过多，请15分钟后重试')
 u=db.scalar(select(User).where(User.username==username));valid=False
 try:valid=ph.verify(u.password if u else DUMMY,data.password)
 except (VerifyMismatchError,InvalidHashError):pass
 if not u or not valid:audit(db,actor,'login_failed');db.commit();fail(401,'账号或密码不正确')
 if data.portal and ((data.portal=='student' and u.role!='student') or (data.portal=='teacher' and u.role not in ('teacher','admin'))):fail(403,'账号角色与所选入口不一致，请切换入口')
 raw=secrets.token_urlsafe(40);csrf=secrets.token_urlsafe(32);db.add(LoginSession(token=digest(raw),user_id=u.id,csrf=csrf,expires=now()+86400));db.execute(delete(LoginSession).where(LoginSession.expires<now()));audit(db,u,'login');db.commit()
 response.set_cookie('agri_session',raw,httponly=True,secure=SECURE,samesite='strict',max_age=86400,path='/');return {'user':userview(u),'csrf':csrf}
@app.get('/api/auth/me')
def me(request:Request,u=Depends(auth)):return {'user':userview(u),'csrf':request.state.session.csrf}
@app.post('/api/auth/logout')
def logout(request:Request,response:Response,db=Depends(dbdep),u=Depends(auth)):
 db.execute(delete(LoginSession).where(LoginSession.token==request.state.session.token));db.commit();response.delete_cookie('agri_session',path='/');return {'ok':True}
class PasswordIn(BaseModel):old_password:str=Field(max_length=128);new_password:str=Field(min_length=12,max_length=128)
@app.post('/api/auth/password')
def password(data:PasswordIn,response:Response,db=Depends(dbdep),u=Depends(auth)):
 try:ph.verify(u.password,data.old_password)
 except (VerifyMismatchError,InvalidHashError):fail(400,'原密码不正确')
 u.password=ph.hash(data.new_password);u.must_change=0;db.execute(delete(LoginSession).where(LoginSession.user_id==u.id));audit(db,u,'password_changed');db.commit();response.delete_cookie('agri_session',path='/');return {'ok':True}
class UserIn(BaseModel):username:str;name:str=Field(min_length=1,max_length=80);role:str='student'
@app.post('/api/admin/users')
def create_user(data:UserIn,db=Depends(dbdep),u=Depends(auth)):
 admin(u);name=data.username.lower().strip()
 if not re.fullmatch('[a-z0-9_.@-]{3,80}',name) or data.role not in ('student','teacher','admin'):fail(422,'账号格式或角色不正确')
 pw=secrets.token_urlsafe(16);v=User(username=name,name=data.name,role=data.role,password=ph.hash(pw),must_change=1);db.add(v)
 try:db.flush();audit(db,u,'user_created',v.id);db.commit()
 except IntegrityError:db.rollback();fail(409,'账号已存在')
 return {'user':userview(v),'temporary_password':pw}
@app.get('/api/admin/users')
def users(db=Depends(dbdep),u=Depends(auth)):
 admin(u);return [userview(v) for v in db.scalars(select(User).limit(200))]
@app.get('/api/dashboard')
def dashboard(db=Depends(dbdep),u=Depends(auth)):
 def count(model,*where):return db.scalar(select(func.count()).select_from(model).where(*where))
 return {'enrolled':count(Enrollment,Enrollment.user_id==u.id),'completed':count(Completion,Completion.user_id==u.id),'works':count(Work,Work.owner==u.id),'pending':count(Submission,Submission.owner==u.id,Submission.state=='pending'),'resources':count(Resource,Resource.state=='published'),'storage':storage.BACKEND,'ai_configured':bool(science.config(db))}
def resource_view(r):return {k:getattr(r,k) for k in ('id','owner','title','filename','size','sha256','rights','state','error','reviewer','created')}
@app.get('/api/resources')
def resources(q:str='',page:int=1,kind:str='',topic:str='',state:str='',db=Depends(dbdep),u=Depends(auth)):
 query=select(Resource).outerjoin(KnowledgeMeta)
 if state in ('published','draft','withdrawn','failed','parsing'):query=query.where(Resource.state==state)
 if kind:query=query.where(func.coalesce(KnowledgeMeta.kind,'原始资料')==kind)
 if topic:query=query.where(func.coalesce(KnowledgeMeta.topic,'农业智能科学')==topic)
 if u.role=='student':query=query.where(Resource.state=='published')
 if q:query=query.where(Resource.title.ilike('%'+q[:100]+'%') | Resource.id.in_(select(Chunk.resource_id).where(Chunk.text.ilike('%'+q[:100]+'%'))))
 total=db.scalar(select(func.count()).select_from(query.subquery()));page=max(1,page)
 return {'items':[resource_view(r) for r in db.scalars(query.order_by(Resource.created.desc()).offset((page-1)*12).limit(12))],'total':total,'page':page}
@app.post('/api/resources')
async def upload(title:str=Form(...),rights:str=Form(...),file:UploadFile=File(...),db=Depends(dbdep),u=Depends(auth)):
 teacher(u)
 if not title.strip() or len(title)>200 or not rights.strip() or len(rights)>400:fail(422,'请填写资源标题和授权说明')
 filename=Path(file.filename or '').name;suffix=Path(filename).suffix.lower()
 if suffix not in ('.txt','.md','.pdf','.docx'):fail(422,'仅支持TXT、MD、PDF、DOCX')
 raw=await file.read(5*1024*1024+1)
 if not raw or len(raw)>5*1024*1024:fail(413,'文件为空或超过5MB')
 rid=uid();sha=hashlib.sha256(raw).hexdigest();key='resources/'+rid+'/'+sha+suffix
 try:storage.put(key,raw)
 except Exception:fail(503,'存储写入失败，未登记资源')
 r=Resource(id=rid,owner=u.id,title=title.strip(),filename=filename[:250],key=key,sha256=sha,size=len(raw),rights=rights);db.add(r);db.add(Job(owner=u.id,kind='parse',request_key=uid(),payload=json.dumps({'resource_id':rid})));audit(db,u,'resource_uploaded',rid);db.commit();return resource_view(r)
def resource_access(db,rid,u):
 r=db.get(Resource,rid)
 if not r:fail(404,'资源不存在')
 if r.state!='published' and u.role=='student':fail(403,'资源尚未发布')
 return r
@app.get('/api/resources/{rid}/text')
def resource_text(rid:str,db=Depends(dbdep),u=Depends(auth)):
 r=resource_access(db,rid,u);return {'resource':resource_view(r),'metadata':acquisition.meta_view(db.get(KnowledgeMeta,rid)),'chunks':[{'id':c.id,'anchor':c.anchor,'text':c.text} for c in db.scalars(select(Chunk).where(Chunk.resource_id==rid).limit(600))]}
@app.get('/api/resources/{rid}/download')
def download(rid:str,db=Depends(dbdep),u=Depends(auth)):
 r=resource_access(db,rid,u)
 try:raw=storage.get(r.key)
 except Exception:fail(503,'原件暂时不可读取')
 return Response(raw,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(r.filename)})
class ReviewIn(BaseModel):decision:str
@app.post('/api/resources/{rid}/review')
def review_resource(rid:str,data:ReviewIn,db=Depends(dbdep),u=Depends(auth)):
 teacher(u);r=resource_access(db,rid,u)
 if data.decision=='published':
  if r.owner==u.id and not LOCAL_TEST:fail(403,'上传者不能自审，请由另一教师审核')
  meta=db.get(KnowledgeMeta,rid)
  if r.state not in ('draft','withdrawn') or (not db.scalar(select(Chunk.id).where(Chunk.resource_id==rid)) and not (meta and not meta.evidence_eligible)):fail(409,'缺少正文，请补充人工核对文本或仅作为原件资料保存')
 elif data.decision=='withdrawn':
  if u.id not in (r.owner,r.reviewer) and u.role!='admin':fail(403,'无撤回权限')
 else:fail(422,'状态不合法')
 r.state=data.decision;r.reviewer=u.id;audit(db,u,('local_test_' if LOCAL_TEST and r.owner==u.id else '')+'resource_'+data.decision,rid);db.commit();return resource_view(r)
class CourseIn(BaseModel):title:str=Field(min_length=1,max_length=200);audience:str=Field(default='本科微课',max_length=50);summary:str=Field(default='',max_length=2000);capacity:int=Field(default=100,ge=1,le=1000);lessons:list[LessonIn]=Field(min_length=1,max_length=30)
def course_view(c,u,db,detail=False,started_ids=None):
 lessons=json.loads(c.lessons);done=list(db.scalars(select(Completion.lesson_index).where(Completion.user_id==u.id,Completion.course_id==c.id)))
 if u.role=='student':
  for l in lessons:
   l['quiz']=[{k:v for k,v in q.items() if k not in ('answer','explanation')} for q in l.get('quiz',[])]
 started=bool(done)
 if u.role=='student' and not started:
  started=(c.id in started_ids) if started_ids is not None else any(db.scalar(select(table.course_id).where(table.user_id==u.id,table.course_id==c.id).limit(1)) for table in (LearningPosition,QuizAttempt,StudyNote,LessonQuestion))
 return {'started':started,'id':c.id,'owner':c.owner,'title':c.title,'audience':c.audience,'summary':c.summary,'state':c.state,'capacity':c.capacity,'enrolled_count':c.enrolled,'enrolled':bool(db.scalar(select(Enrollment.id).where(Enrollment.user_id==u.id,Enrollment.course_id==c.id))),'completed':done,'lesson_count':len(lessons),'lessons':lessons if detail else [],'created':c.created,'credit_type':'OPEN_NON_CREDIT'}
@app.get('/api/courses')
def courses(include_deleted:bool=False,offset:int=0,db=Depends(dbdep),u=Depends(auth)):
 q=select(Course).order_by(Course.created.asc(),Course.id.asc())
 if u.role=='student':q=q.where(Course.state=='published')
 elif not include_deleted:q=q.where(Course.state!='deleted_draft')
 rows=list(db.scalars(q.offset(max(0,offset)).limit(200)))
 started_ids=set()
 if rows and u.role=='student':
  ids=[c.id for c in rows]
  for table in (LearningPosition,QuizAttempt,StudyNote,LessonQuestion):
   started_ids.update(db.scalars(select(table.course_id).distinct().where(table.user_id==u.id,table.course_id.in_(ids))))
 return [course_view(c,u,db,started_ids=started_ids) for c in rows]
@app.post('/api/courses')
def course_create(data:CourseIn,db=Depends(dbdep),u=Depends(auth)):
 teacher(u)
 try:lessons=with_ids([v.model_dump() for v in data.lessons])
 except ValueError as e:fail(422,str(e))
 c=Course(owner=u.id,title=data.title,audience=data.audience,summary=data.summary,capacity=data.capacity,lessons=json.dumps(lessons,ensure_ascii=False));db.add(c);db.flush();audit(db,u,'course_created',c.id);db.commit();return course_view(c,u,db,True)
@app.put('/api/courses/{cid}')
def course_edit(cid:str,data:CourseIn,db=Depends(dbdep),u=Depends(auth)):
 teacher(u);c=db.get(Course,cid)
 if not c or (c.owner!=u.id and u.role!='admin'):fail(403,'仅课程负责人可编辑')
 if c.state!='draft':fail(409,'只能编辑草稿或退回的课程，已发布版本保持不变')
 if db.scalar(select(CourseAttachment.id).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index>=len(data.lessons))):fail(409,'请先移除被删单元的附件')
 old=json.loads(c.lessons);rows=[v.model_dump() for v in data.lessons]
 for i,row in enumerate(rows):
  if not row.get('id') and i<len(old):row['id']=old[i].get('id','')
 try:rows=remap_attachments(db,c,with_ids(rows))
 except ValueError as e:fail(409,str(e))
 c.title=data.title;c.audience=data.audience;c.summary=data.summary;c.capacity=data.capacity;c.lessons=json.dumps(rows,ensure_ascii=False)
 audit(db,u,'course_edited',cid);db.commit();return course_view(c,u,db,True)
def editable_course(db,cid,u):
 teacher(u);c=db.get(Course,cid)
 if not c or (c.owner!=u.id and u.role!='admin'):fail(403,'仅课程负责人可操作')
 return c
@app.delete('/api/courses/{cid}')
def trash_course(cid:str,db=Depends(dbdep),u=Depends(auth)):
 c=editable_course(db,cid,u)
 if c.state!='draft':fail(409,'仅草稿可移入回收站；审核中或已发布课程不可删除')
 if c.enrolled or db.scalar(select(Enrollment.id).where(Enrollment.course_id==cid)):fail(409,'存在学习记录，不能删除')
 c.state='deleted_draft';audit(db,u,'course_trashed',cid);db.commit();return {'ok':True}
@app.post('/api/courses/{cid}/restore')
def restore_course(cid:str,db=Depends(dbdep),u=Depends(auth)):
 c=editable_course(db,cid,u)
 if c.state!='deleted_draft':fail(409,'该课程不在回收站')
 c.state='draft';audit(db,u,'course_restored',cid);db.commit();return course_view(c,u,db,True)
@app.delete('/api/courses/{cid}/lessons/{index}')
def remove_lesson(cid:str,index:int,db=Depends(dbdep),u=Depends(auth)):
 c=editable_course(db,cid,u)
 if c.state!='draft':fail(409,'只能删除草稿中的单元，已发布课程请先创建修订版')
 lessons=json.loads(c.lessons)
 if len(lessons)<=1:fail(409,'课程至少保留一个学习单元；整门不用时可删除课程草稿')
 if not 0<=index<len(lessons):fail(404,'单元不存在')
 if c.enrolled or db.scalar(select(Completion.id).where(Completion.course_id==cid)):fail(409,'存在学习记录，不能改变单元顺序')
 attached=list(db.scalars(select(CourseAttachment).where(CourseAttachment.course_id==cid)))
 for a in attached:
  if a.lesson_index==index:db.delete(a)
  elif a.lesson_index>index:a.lesson_index-=1
 lessons.pop(index);c.lessons=json.dumps(lessons,ensure_ascii=False)
 audit(db,u,'course_lesson_removed',cid);db.commit()
 # File bytes are retained for backup/recovery; no shared original is physically removed.
 return course_view(c,u,db,True)
@app.get('/api/courses/{cid}')
def course_get(cid:str,db=Depends(dbdep),u=Depends(auth)):
 c=db.get(Course,cid)
 if c and c.state=='pending_review' and u.role in ('teacher','admin'):return course_view(c,u,db,True)
 return course_view(course_access(db,cid,u),u,db,True)
@app.get('/api/courses/{cid}/progress')
def course_progress(cid:str,page:int=1,db=Depends(dbdep),u=Depends(auth)):
 teacher(u);c=db.get(Course,cid)
 if not c or c.owner!=u.id:fail(403,'仅任课教师可查看课程学情')
 page=max(1,page);enrollments=list(db.scalars(select(Enrollment).where(Enrollment.course_id==cid).order_by(Enrollment.id).offset((page-1)*100).limit(101)))
 has_more=len(enrollments)>100;enrollments=enrollments[:100];ids=[e.user_id for e in enrollments];rows=[]
 for sid in ids:
  reflections=list(db.scalars(select(Completion).where(Completion.user_id==sid,Completion.course_id==cid)))
  feedbacks=db.execute(select(Feedback,Submission).join(Submission).where(Submission.owner==sid,Submission.course_id==cid).order_by(Feedback.created.desc())).all()
  rows.append({'student':db.get(User,sid).name,'completed':len(reflections),'reflections':[{'lesson_index':r.lesson_index,'text':r.reflection} for r in reflections],'evaluations':[{'title':s.title,'revision':s.revision,'decision':f.decision,'score':f.score} for f,s in feedbacks]})
 return {'course_id':cid,'title':c.title,'lesson_count':len(json.loads(c.lessons)),'total':c.enrolled,'page':page,'has_more':has_more,'students':rows,'notice':'以提交思考和教师评价反映学习过程，不以停留时长认定掌握或正式学分。'}
@app.post('/api/courses/{cid}/publish')
def course_publish(cid:str,db=Depends(dbdep),u=Depends(auth)):
 teacher(u);c=course_access(db,cid,u)
 if c.owner!=u.id and u.role!='admin':fail(403,'不是课程负责人')
 if c.state=='published':return course_view(c,u,db)
 if c.state!='draft':fail(409,'仅课程草稿可提交审核')
 if c.title=='未命名课程' or len(c.summary.strip())<10:fail(422,'发布前请完善课程标题和简介（至少10字）')
 for i,l in enumerate(json.loads(c.lessons)):
  if len(l.get('question','').strip())<5:fail(422,'发布前请为每个单元填写学习思考问题（至少5字）')
  if not l.get('content','').strip() and not db.scalar(select(CourseAttachment.id).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==i)):fail(422,'每个单元至少填写教学内容或上传一个附件')
 c.state='pending_review';audit(db,u,'course_submitted_review',cid);db.commit();return course_view(c,u,db)
@app.post('/api/courses/{cid}/enroll')
def enroll(cid:str,db=Depends(dbdep),u=Depends(auth)):
 c=course_access(db,cid,u,False)
 if c.state!='published':fail(409,'课程未发布')
 if db.scalar(select(Enrollment.id).where(Enrollment.user_id==u.id,Enrollment.course_id==cid)):return {'ok':True,'already_enrolled':True}
 changed=db.execute(update(Course).where(Course.id==cid,Course.enrolled<Course.capacity).values(enrolled=Course.enrolled+1))
 if not changed.rowcount:fail(409,'课程名额已满')
 db.add(Enrollment(user_id=u.id,course_id=cid))
 try:audit(db,u,'enrolled',cid);db.commit()
 except IntegrityError:db.rollback();return {'ok':True,'already_enrolled':True}
 return {'ok':True}
class CompleteIn(BaseModel):reflection:str=Field(min_length=30,max_length=3000)
@app.post('/api/courses/{cid}/lessons/{index}/complete')
def complete(cid:str,index:int,data:CompleteIn,db=Depends(dbdep),u=Depends(auth)):
 c=course_access(db,cid,u)
 if not 0<=index<len(json.loads(c.lessons)):fail(404,'单元不存在')
 if not db.scalar(select(Completion.id).where(Completion.user_id==u.id,Completion.course_id==cid,Completion.lesson_index==index)):
  db.add(Completion(user_id=u.id,course_id=cid,lesson_index=index,reflection=data.reflection));audit(db,u,'reflection_submitted',cid)
  try:db.commit()
  except IntegrityError:db.rollback()
 return {'ok':True}
def work_view(w,detail=True):
 with Session() as db:p=db.get(WorkProfile,w.id);track=p.track if p else '科研基础训练'
 return {'track':track,** {k:getattr(w,k) for k in (('id','course_id','title','revision','updated','body') if detail else ('id','course_id','title','revision','updated'))}}
def owned_work(db,wid,u):
 w=db.get(Work,wid)
 if not w or w.owner!=u.id:fail(404,'工作稿不存在')
 return w
@app.get('/api/works')
def works(db=Depends(dbdep),u=Depends(auth)):return [work_view(w,False) for w in db.scalars(select(Work).where(Work.owner==u.id).order_by(Work.updated.desc()).limit(100))]
@app.get('/api/works/{wid}')
def work_get(wid:str,db=Depends(dbdep),u=Depends(auth)):return work_view(owned_work(db,wid,u))
class WorkIn(BaseModel):title:str=Field(min_length=1,max_length=200);course_id:str;track:str='科研基础训练'
@app.post('/api/works')
def work_create(data:WorkIn,db=Depends(dbdep),u=Depends(auth)):
 course_access(db,data.course_id,u)
 if data.track!='课程作业' and data.track not in TRACKS:fail(422,'训练类型不正确')
 w=Work(owner=u.id,course_id=data.course_id,title=data.title,body=TRACKS.get(data.track,''));db.add(w);db.flush();db.add(WorkProfile(work_id=w.id,track=data.track));audit(db,u,'work_created',w.id);db.commit();return work_view(w)
class WorkEdit(BaseModel):revision:int=Field(ge=1);title:str=Field(min_length=1,max_length=200);body:str=Field(max_length=100000)
@app.put('/api/works/{wid}')
def work_save(wid:str,data:WorkEdit,db=Depends(dbdep),u=Depends(auth)):
 w=owned_work(db,wid,u);r=db.execute(update(Work).where(Work.id==wid,Work.revision==data.revision).values(title=data.title,body=data.body,revision=Work.revision+1,updated=now()))
 if not r.rowcount:fail(409,'其他设备已保存新版本；请导出本机草稿后重新打开对照，系统不会覆盖新稿')
 audit(db,u,'work_saved',wid);db.commit();db.refresh(w);return work_view(w)
class RevisionIn(BaseModel):revision:int
@app.post('/api/works/{wid}/submit')
def submit(wid:str,data:RevisionIn,db=Depends(dbdep),u=Depends(auth)):
 w=owned_work(db,wid,u)
 if w.revision!=data.revision:fail(409,'版本变化，请先保存并确认')
 if len(w.body.strip())<30:fail(422,'正文至少30字')
 c=course_access(db,w.course_id,u)
 if c.owner==u.id and not LOCAL_TEST:fail(403,'不能向自己的课程提交待审作业')
 old=db.scalar(select(Submission).where(Submission.work_id==wid,Submission.revision==w.revision))
 if old:return {'id':old.id,'state':old.state}
 s=Submission(work_id=w.id,owner=u.id,course_id=w.course_id,title=w.title,body=w.body,revision=w.revision);db.add(s)
 try:db.flush();audit(db,u,'submitted',s.id);db.commit()
 except IntegrityError:
  db.rollback();s=db.scalar(select(Submission).where(Submission.work_id==wid,Submission.revision==w.revision))
 return {'id':s.id,'state':s.state}
def sub_view(s,db,detail=False):
 out={k:getattr(s,k) for k in ('id','work_id','course_id','owner','revision','title','state','created')};out.update(student_name=db.get(User,s.owner).name,course_title=db.get(Course,s.course_id).title)
 if detail:out.update(body=s.body,feedback=[{'teacher':db.get(User,f.teacher).name,'comment':f.comment,'score':f.score,'decision':f.decision,'created':f.created} for f in db.scalars(select(Feedback).where(Feedback.submission_id==s.id).order_by(Feedback.created))])
 return out
@app.get('/api/submissions')
def submissions(review:bool=False,db=Depends(dbdep),u=Depends(auth)):
 q=select(Submission)
 if review:teacher(u);q=q.join(Course).where(Course.owner==u.id)
 else:q=q.where(Submission.owner==u.id)
 return [sub_view(s,db) for s in db.scalars(q.order_by(Submission.created.desc()).limit(200))]
@app.get('/api/submissions/{sid}')
def sub_get(sid:str,db=Depends(dbdep),u=Depends(auth)):
 s=db.get(Submission,sid)
 if not s:fail(404,'提交不存在')
 if s.owner!=u.id and db.get(Course,s.course_id).owner!=u.id:fail(403,'仅本人和任课教师可访问')
 return sub_view(s,db,True)
class FeedbackIn(BaseModel):comment:str=Field(min_length=10,max_length=5000);decision:str;score:int|None=Field(default=None,ge=0,le=100)
@app.post('/api/submissions/{sid}/feedback')
def feedback(sid:str,data:FeedbackIn,db=Depends(dbdep),u=Depends(auth)):
 teacher(u);s=db.get(Submission,sid)
 if not s:fail(404,'提交不存在')
 if db.get(Course,s.course_id).owner!=u.id or (s.owner==u.id and not LOCAL_TEST):fail(403,'只有任课教师可批复，且不能自审')
 if data.decision not in ('accepted','returned'):fail(422,'批复结论不正确')
 if data.decision=='accepted' and data.score is None:fail(422,'通过时需登记平台内部评价分')
 if data.decision=='returned' and data.score is not None:fail(422,'退回时不登记成绩')
 if not db.execute(update(Submission).where(Submission.id==sid,Submission.state=='pending').values(state=data.decision)).rowcount:fail(409,'此版本已批复，不可覆盖历史')
 db.add(Feedback(submission_id=sid,teacher=u.id,comment=data.comment,decision=data.decision,score=data.score));audit(db,u,('local_test_' if LOCAL_TEST and s.owner==u.id else '')+'teacher_'+data.decision,sid);db.commit();return {'ok':True}
class TaskIn(BaseModel):question:str=Field(min_length=5,max_length=4000);task_type:str=Field(default='科学问题凝练',max_length=60);request_key:str=Field(min_length=16,max_length=80)
def job_view(j):
 p=json.loads(j.payload);return {'id':j.id,'kind':j.kind,'question':p.get('question',''),'task_type':p.get('task_type',''),'state':j.state,'error':j.error,'result':json.loads(j.result) if j.result else None,'created':j.created}
@app.get('/api/tasks')
def tasks(db=Depends(dbdep),u=Depends(auth)):return [job_view(j) for j in db.scalars(select(Job).where(Job.owner==u.id,Job.kind=='science').order_by(Job.created.desc()).limit(30))]
@app.post('/api/tasks')
def task_create(data:TaskIn,db=Depends(dbdep),u=Depends(auth)):
 cfg=science.config(db)
 if not cfg:fail(409,'尚未配置AI；学习、作业与反馈功能仍可用')
 old=db.scalar(select(Job).where(Job.owner==u.id,Job.request_key==data.request_key))
 if old:return job_view(old)
 if db.scalar(select(func.count()).select_from(Job).where(Job.owner==u.id,Job.kind.in_(['science','chat']),Job.state.in_(['queued','running'])))>=2:fail(429,'已有两项任务处理中')
 if db.scalar(select(func.count()).select_from(Job).where(Job.owner==u.id,Job.kind.in_(['science','chat']),Job.created>now()-86400))>=50:fail(429,'达到每日50次任务限额')
 j=Job(owner=u.id,kind='science',request_key=data.request_key,payload=json.dumps({'question':data.question,'task_type':data.task_type,'model':cfg},ensure_ascii=False));db.add(j)
 try:db.flush();audit(db,u,'task_created',j.id);db.commit()
 except IntegrityError:db.rollback();j=db.scalar(select(Job).where(Job.owner==u.id,Job.request_key==data.request_key))
 return job_view(j)
@app.post('/api/tasks/{jid}/cancel')
def cancel(jid:str,db=Depends(dbdep),u=Depends(auth)):
 if not db.execute(update(Job).where(Job.id==jid,Job.owner==u.id,Job.state.in_(['queued','running'])).values(state='cancelled',lease='')).rowcount:fail(409,'任务已完成或不存在')
 audit(db,u,'task_cancelled',jid);db.commit();return {'ok':True,'notice':'已发出的模型请求可能仍计费，结果不再入库'}
class ModelIn(BaseModel):base:str;model:str;key:str=Field(default='',max_length=1000)
@app.get('/api/admin/model')
def model_get(db=Depends(dbdep),u=Depends(auth)):
 admin(u);c=science.config(db);return {'configured':bool(c),'base':c['base'] if c else '', 'model':c['model'] if c else '', 'key_saved':bool(c),'allowed_bases':science.bases()}
@app.put('/api/admin/model')
def model_put(data:ModelIn,db=Depends(dbdep),u=Depends(auth)):
 admin(u)
 try:c=science.configure(db,data.base,data.model,data.key)
 except ValueError as e:fail(422,str(e))
 audit(db,u,'model_configured',c['version']);db.commit();return {'ok':True}
@app.post('/api/admin/model/test')
def model_test(db=Depends(dbdep),u=Depends(auth)):
 admin(u);c=science.config(db)
 if not c:fail(409,'请先保存配置')
 start=now()
 try:reply=science.call_model(c,[{'role':'user','content':'请仅回复：连接成功'}])
 except ValueError as e:fail(502,str(e))
 except httpx.HTTPError:fail(502,'模型网络连接失败')
 audit(db,u,'model_test',c['version']);db.commit();return {'ok':True,'model':c['model'],'milliseconds':int((now()-start)*1000),'reply':reply[:200]}
@app.get('/api/admin/status')
def status(db=Depends(dbdep),u=Depends(auth)):
 admin(u);beat=db.get(Setting,'worker_heartbeat')
 return {'build':BUILD,'database':'SQLite（本地试点）' if URL.startswith('sqlite:') else ('MySQL' if engine.dialect.name=='mysql' else engine.dialect.name),'database_live_checked':bool(db.execute(text('SELECT 1')).scalar()),'storage':storage.BACKEND,'worker_ready':bool(beat and now()-float(beat.value)<150),'ai_configured':bool(science.config(db)),'formal_academic_integration':False,'audit':[{'action':a.action,'target':a.target,'at':a.at} for a in db.scalars(select(Audit).order_by(Audit.at.desc()).limit(40))]}
@app.post('/api/admin/storage-probe')
def probe(db=Depends(dbdep),u=Depends(auth)):
 admin(u)
 try:r=storage.probe()
 except Exception:fail(503,'存储实测未通过，请核对配置和权限')
 audit(db,u,'storage_probe');db.commit();return {'result':r}
@app.get('/api/me/export')
def export(db=Depends(dbdep),u=Depends(auth)):
 data={'schema':'agri-learning-export-v1','user':userview(u),'works':[work_view(w) for w in db.scalars(select(Work).where(Work.owner==u.id))],'submissions':[sub_view(s,db,True) for s in db.scalars(select(Submission).where(Submission.owner==u.id))],'courses':[course_view(db.get(Course,e.course_id),u,db) for e in db.scalars(select(Enrollment).where(Enrollment.user_id==u.id))],'note':'平台学习档案，非正式成绩单'}
 return Response(json.dumps(data,ensure_ascii=False,indent=2),media_type='application/json',headers={'Content-Disposition':'attachment; filename="Agri_Learning_Portfolio.json"'})
from apps.api.extensions import install,TRACKS
install(app,auth,dbdep,teacher,admin,audit,fail,resource_access,resource_view,job_view,LOCAL_TEST)
from apps.api.upgrade import install_upgrade
install_upgrade(app,auth,dbdep,admin,teacher,audit,fail,course_access,course_view)
from apps.api.media_knowledge import install_knowledge_media
install_knowledge_media(app,auth,dbdep,teacher,audit,fail,resource_access,resource_view)
from apps.api.course_media import install_media
install_media(app,auth,dbdep,teacher,audit,fail,course_access)
from apps.api.learning import install_learning
install_learning(app,auth,dbdep,teacher,admin,audit,fail,course_access,course_view,job_view,LOCAL_TEST)
DIST=ROOT/'dist'
if (DIST/'assets').exists():app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')
@app.get('/{path:path}')
def frontend(path:str):
 if path.startswith('api/'):fail(404,'接口不存在')
 if (DIST/'index.html').exists():return FileResponse(DIST/'index.html',headers={'Cache-Control':'no-cache'})
 return JSONResponse({'detail':'前端未构建，请执行npm run build'},503)
