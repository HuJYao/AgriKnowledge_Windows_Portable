"""Course attachments are private files, distinct from reviewed RAG evidence."""
import hashlib,json,os,zipfile,re
from xml.etree import ElementTree as ET
from pydantic import BaseModel,Field
from pathlib import Path
from fastapi import Depends,UploadFile,File,Form
from fastapi.responses import FileResponse
from sqlalchemy import select
from core.db import Course,CourseAttachment,Job,uid
from core import storage
TYPES={'.mp4':'video/mp4','.webm':'video/webm','.mp3':'audio/mpeg','.wav':'audio/wav','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.pdf':'application/pdf','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.doc':'application/msword','.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation','.ppt':'application/vnd.ms-powerpoint','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.xls':'application/vnd.ms-excel','.txt':'text/plain','.md':'text/plain','.csv':'text/csv'}
def install_media(app,auth,dbdep,teacher,audit,fail,course_access):
 def access(db,cid,u,edit=False):
  c=db.get(Course,cid)
  if not c:fail(404,'课程不存在')
  if edit:
   teacher(u)
   if c.owner!=u.id and u.role!='admin':fail(403,'仅课程负责人可编辑附件')
   if c.state!='draft':fail(409,'课程已提交审核或发布，附件已冻结')
  elif not (c.state=='pending_review' and u.role in ('teacher','admin')):course_access(db,cid,u)
  return c
 def row(a):return {'id':a.id,'filename':a.filename,'mime':a.mime,'size':a.size,'lesson_index':a.lesson_index,'url':f'/api/courses/{a.course_id}/attachments/{a.id}/file'}
 @app.get('/api/courses/{cid}/lessons/{index}/attachments')
 def listing(cid:str,index:int,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u)
  return [row(a) for a in db.scalars(select(CourseAttachment).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==index).order_by(CourseAttachment.created))]
 @app.post('/api/courses/{cid}/lessons/{index}/attachments')
 async def upload(cid:str,index:int,file:UploadFile=File(...),source_job_id:str=Form(''),db=Depends(dbdep),u=Depends(auth)):
  c=access(db,cid,u,True)
  def verify_source():
   if not source_job_id:return
   j=db.get(Job,source_job_id)
   if not j or j.owner!=u.id or j.kind!='course_video' or j.state!='done':fail(409,'对应配音任务不可用')
   r=json.loads(j.result);lessons=json.loads(c.lessons)
   if r['course_id']!=cid or not 0<=index<len(lessons) or lessons[index].get('id')!=r['lesson_id']:fail(409,'单元位置已经变化，请重新打开制作任务')
   digest=hashlib.sha256(json.dumps(lessons[index].get('scenes'),ensure_ascii=False,sort_keys=True).encode()).hexdigest()
   if digest!=r['input_hash']:fail(409,'课件讲稿已修改，请重新生成对应配音与视频，旧视频仍可下载')
  verify_source()
  if not 0<=index<len(json.loads(c.lessons)):fail(422,'请先保存这个单元，再上传附件')
  if storage.BACKEND!='local':fail(409,'本次课程附件支持本地存储；云端附件需另行配置')
  name=Path((file.filename or '').replace('\\','/')).name[:220];ext=Path(name).suffix.lower()
  if ext not in TYPES:fail(415,'不支持此格式，请使用MP4/WebM、图片、PDF、Office或文本文件')
  if len(list(db.scalars(select(CourseAttachment.id).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==index))))>=30:fail(422,'单元最多30个附件')
  limit=(512 if TYPES[ext].startswith(('video/','audio/')) else 50)*1024*1024
  aid=uid();key=f'course-media/{cid}/{aid}{ext}';path=storage.local_path(key);path.parent.mkdir(parents=True,exist_ok=True)
  tmp=path.with_suffix('.upload');total=0;sha=hashlib.sha256()
  try:
   with tmp.open('xb') as out:
    while chunk:=await file.read(1024*1024):
     total+=len(chunk)
     if total>limit:fail(413,'视频/音频限512MB，文档/图片限50MB')
     out.write(chunk);sha.update(chunk)
   if not total:fail(422,'不能上传空文件')
   db.refresh(c)
   if c.state!='draft':fail(409,'上传期间课程已提交或发布，未修改冻结附件')
   verify_source()
   duplicate=db.scalar(select(CourseAttachment).where(CourseAttachment.course_id==cid,CourseAttachment.lesson_index==index,CourseAttachment.sha==sha.hexdigest()))
   if duplicate:return row(duplicate)
   os.replace(tmp,path)
   a=CourseAttachment(id=aid,course_id=cid,lesson_index=index,filename=name,mime=TYPES[ext],size=total,key=key,sha=sha.hexdigest());db.add(a);audit(db,u,'course_attachment_uploaded',aid);db.commit();return row(a)
  except BaseException:
   db.rollback();path.unlink(missing_ok=True);raise
  finally:
   tmp.unlink(missing_ok=True);await file.close()
 @app.get('/api/courses/{cid}/attachments/{aid}/file')
 def download(cid:str,aid:str,download:bool=False,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  path=storage.local_path(a.key)
  if not path.is_file():fail(404,'附件文件缺失，请从备份恢复')
  inline=a.mime.startswith(('video/','audio/','image/')) or a.mime=='application/pdf'
  return FileResponse(path,media_type=a.mime,filename=a.filename,content_disposition_type='inline' if inline and not download else 'attachment')
 @app.delete('/api/courses/{cid}/attachments/{aid}')
 def remove(cid:str,aid:str,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u,True);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  key=a.key;db.delete(a);audit(db,u,'course_attachment_removed',aid);db.commit()
  if not db.scalar(select(CourseAttachment.id).where(CourseAttachment.key==key)):storage.local_path(key).unlink(missing_ok=True)
  return {'ok':True}

 class Rename(BaseModel):name:str=Field(min_length=1,max_length=200)
 @app.patch('/api/courses/{cid}/attachments/{aid}')
 def rename(cid:str,aid:str,data:Rename,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u,True);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  name=Path(data.name.replace('\\','/')).name
  if Path(name).suffix.lower()!=Path(a.filename).suffix.lower():fail(422,'重命名须保留原扩展名')
  a.filename=name;audit(db,u,'attachment_renamed',aid);db.commit();return row(a)
 @app.get('/api/courses/{cid}/attachments/{aid}/slides')
 def slides(cid:str,aid:str,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  if Path(a.filename).suffix.lower()!='.pptx':fail(422,'PPT旧格式请下载打开或另传PDF；PPTX可查看逐页文字')
  try:
   with zipfile.ZipFile(storage.local_path(a.key)) as z:
    names=sorted([n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml',n)],key=lambda n:int(re.search(r'slide([0-9]+)',n).group(1)))
    if len(names)>300 or sum(i.file_size for i in z.infolist())>100*1024*1024:fail(422,'PPTX过大，请拆分')
    items=[]
    for i,n in enumerate(names):
     raw=z.read(n)
     if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:fail(422,'不支持的XML声明')
     root=ET.fromstring(raw);texts=[x.text or '' for x in root.iter('{http://schemas.openxmlformats.org/drawingml/2006/main}t')]
     items.append({'number':i+1,'text':'\n'.join(texts)[:20000] or '本页无可提取文字，请查看原PPT。'})
    return {'slides':items,'notice':'文字阅读模式，不还原版式、动画、图表或图片。完整效果请下载原PPT，或另传PDF查看。'}
  except (zipfile.BadZipFile,ET.ParseError,KeyError):fail(422,'PPTX文件无法解析，请下载原文件检查')

 # Local authoring creates immutable copies, never overwrites published files.
 from core.teaching_media import read_office,edit_copy,make_ppt,make_doc
 class SlideIn(BaseModel):
  title:str=Field(max_length=140)
  body:str=Field(default='',max_length=2000)
  image:str=Field(default='',max_length=7500000)
 class StudioIn(BaseModel):
  kind:str
  title:str=Field(min_length=1,max_length=160)
  body:str=Field(default='',max_length=100000)
  image:str=Field(default='',max_length=7500000)
  slides:list[SlideIn]=Field(default_factory=list,max_length=60)
 class CopyIn(BaseModel):changes:dict[str,str]
 def stored_copy(c,index,name,raw,db,u):
  if not 0<=index<len(json.loads(c.lessons)):fail(422,'单元不存在')
  if storage.BACKEND!='local':fail(409,'课件制作当前仅支持本地版')
  if len(raw)>50*1024*1024:fail(413,'生成文件超过50MB')
  if len(list(db.scalars(select(CourseAttachment.id).where(CourseAttachment.course_id==c.id,CourseAttachment.lesson_index==index))))>=30:fail(422,'单元附件已满，请先整理')
  aid=uid();ext=Path(name).suffix.lower();key=f'course-media/{c.id}/{aid}{ext}';path=storage.local_path(key);path.parent.mkdir(parents=True,exist_ok=True)
  try:
   path.write_bytes(raw);a=CourseAttachment(id=aid,course_id=c.id,lesson_index=index,filename=name,mime=TYPES[ext],size=len(raw),key=key,sha=hashlib.sha256(raw).hexdigest());db.add(a);audit(db,u,'teaching_studio_copy',aid);db.commit();return row(a)
  except BaseException:db.rollback();path.unlink(missing_ok=True);raise
 @app.get('/api/courses/{cid}/attachments/{aid}/preview')
 def preview(cid:str,aid:str,db=Depends(dbdep),u=Depends(auth)):
  access(db,cid,u);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  try:return read_office(a.filename,storage.local_path(a.key).read_bytes())
  except (ValueError,zipfile.BadZipFile,ET.ParseError,KeyError,UnicodeError) as e:fail(422,str(e)[:200] if isinstance(e,ValueError) else '文档格式无法预览，请打开原件')
 @app.post('/api/courses/{cid}/attachments/{aid}/studio-copy')
 def copy_edit(cid:str,aid:str,data:CopyIn,db=Depends(dbdep),u=Depends(auth)):
  c=access(db,cid,u,True);a=db.get(CourseAttachment,aid)
  if not a or a.course_id!=cid:fail(404,'附件不存在')
  try:raw=edit_copy(a.filename,storage.local_path(a.key).read_bytes(),data.changes)
  except (ValueError,zipfile.BadZipFile,ET.ParseError,KeyError,UnicodeError):fail(422,'内容或文档格式不符合要求，原件未修改')
  return stored_copy(c,a.lesson_index,Path(a.filename).stem[:120]+'（文字修订）'+Path(a.filename).suffix,raw,db,u)
 @app.post('/api/courses/{cid}/lessons/{index}/studio')
 def create_studio(cid:str,index:int,data:StudioIn,db=Depends(dbdep),u=Depends(auth)):
  c=access(db,cid,u,True);title=Path(data.title.replace('\\','/')).name[:140]
  try:
   if data.kind=='ppt':
    if not data.slides:fail(422,'至少需要一页课件')
    raw=make_ppt([s.model_dump() for s in data.slides]);name=title+'.pptx'
   elif data.kind=='document':raw=make_doc(data.title,data.body,data.image);name=title+'.docx'
   else:fail(422,'请选择PPT或文档')
  except (ValueError,KeyError,ET.ParseError):fail(422,'文字或图片格式不符合要求')
  return stored_copy(c,index,name,raw,db,u)
