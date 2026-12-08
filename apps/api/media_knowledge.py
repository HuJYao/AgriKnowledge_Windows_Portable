"""Keep multimedia originals distinct from human-verified, citable transcripts."""
import os,hashlib,json
from pathlib import Path
from fastapi import Depends,UploadFile,File,Form
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from sqlalchemy import select,delete
from core.db import Resource,KnowledgeMeta,Chunk,Job,uid
from core import storage
from apps.api.course_media import TYPES
from core.teaching_media import read_office
class Transcript(BaseModel):
 text:str=Field(min_length=10,max_length=200000)
 source_note:str=Field(min_length=5,max_length=2000)
 checked:bool=False

def install_knowledge_media(app,auth,dbdep,teacher,audit,fail,resource_access,resource_view):
 @app.post('/api/knowledge/media')
 async def upload(title:str=Form(...),rights:str=Form(...),file:UploadFile=File(...),db=Depends(dbdep),u=Depends(auth)):
  teacher(u)
  if not 1<=len(title.strip())<=200 or not 5<=len(rights.strip())<=400:fail(422,'请填写资源标题及授权说明（至少5字）')
  if storage.BACKEND!='local':fail(409,'多媒体知识原件当前支持本地存储')
  name=Path((file.filename or '').replace('\\','/')).name[:220];ext=Path(name).suffix.lower()
  if ext not in TYPES:fail(415,'请选择视频、音频、图片、PDF、Office或文本文件')
  limit=(512 if TYPES[ext].startswith(('video/','audio/')) else 50)*1024*1024
  rid=uid();key=f'resources/{rid}/source{ext}';path=storage.local_path(key);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.upload');sha=hashlib.sha256();size=0
  try:
   with tmp.open('xb') as out:
    while chunk:=await file.read(1024*1024):
     size+=len(chunk)
     if size>limit:fail(413,'音视频最大512MB，文档图片最大50MB')
     sha.update(chunk);out.write(chunk)
   if not size:fail(422,'不能上传空文件')
   old=db.scalar(select(Resource).where(Resource.owner==u.id,Resource.sha256==sha.hexdigest()))
   if old:return {**resource_view(old),'duplicate':True}
   os.replace(tmp,path);parse=ext in ('.txt','.md','.csv','.pdf','.docx','.pptx')
   r=Resource(id=rid,owner=u.id,title=title.strip(),filename=name,key=key,sha256=sha.hexdigest(),size=size,rights=rights,state='parsing' if parse else 'draft');db.add(r);db.flush()
   db.add(KnowledgeMeta(resource_id=rid,acquisition='多媒体上传',evidence_eligible=1 if parse else 0,conditions='待核对来源和适用范围；媒体原件需补充有定位的人工核对文本'))
   if parse:db.add(Job(owner=u.id,kind='parse',request_key=uid(),payload=json.dumps({'resource_id':rid})))
   audit(db,u,'knowledge_media_uploaded',rid);db.commit();return resource_view(r)
  except BaseException:db.rollback();path.unlink(missing_ok=True);raise
  finally:tmp.unlink(missing_ok=True);await file.close()
 @app.get('/api/resources/{rid}/file')
 def file(rid:str,db=Depends(dbdep),u=Depends(auth)):
  r=resource_access(db,rid,u);mime=TYPES.get(Path(r.filename).suffix.lower(),'application/octet-stream')
  if storage.BACKEND!='local':fail(409,'云端媒体预览尚未启用')
  path=storage.local_path(r.key)
  if not path.is_file():fail(404,'原件缺失')
  return FileResponse(path,media_type=mime,filename=r.filename,content_disposition_type='inline' if mime.startswith(('image/','video/','audio/')) or mime=='application/pdf' else 'attachment')
 @app.get('/api/resources/{rid}/preview')
 def preview(rid:str,db=Depends(dbdep),u=Depends(auth)):
  r=resource_access(db,rid,u)
  try:return read_office(r.filename,storage.get(r.key))
  except Exception:fail(422,'此格式请查看原件；扫描图片/音视频需补充核对文本，不能直接据此推演')
 @app.put('/api/resources/{rid}/transcript')
 def transcript(rid:str,data:Transcript,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);r=resource_access(db,rid,u)
  if r.owner!=u.id and u.role!='admin':fail(403,'仅资源负责人可整理原件内容')
  if r.state not in ('draft','withdrawn','failed'):fail(409,'请等待解析结束，已发布资源须先撤回再修改')
  if len(data.text.strip())<10:fail(422,'请填写实际核对正文')
  if not data.checked:fail(422,'请先逐项核对文字与原件一致')
  # Replace only text index; retain immutable original and source hash.
  db.execute(delete(Chunk).where(Chunk.resource_id==rid))
  for i,line in enumerate(data.text.splitlines()):
   if not line.strip():continue
   anchor,sep,body=line.partition('|')
   if not sep:anchor,body='人工核对段'+str(i+1),line
   for j in range(0,len(body),900):
    if body[j:j+900].strip():db.add(Chunk(resource_id=rid,anchor=(anchor.strip()[:70]+f' · 片段{j//900+1}'),text=body[j:j+900]))
  m=db.get(KnowledgeMeta,rid)
  if not m:m=KnowledgeMeta(resource_id=rid);db.add(m)
  m.evidence_eligible=1;m.source=data.source_note;m.acquisition='原件＋人工核对文本';r.state='draft';r.error='';r.reviewer='';audit(db,u,'transcript_verified_draft',rid);db.commit();return resource_view(r)
