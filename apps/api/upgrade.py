import json
from fastapi import Depends
from pydantic import BaseModel,Field
from sqlalchemy import select
from core.db import *
class Appearance(BaseModel):
 font:int=Field(default=16,ge=14,le=24)
 theme:str='green'
class Title(BaseModel):title:str=Field(min_length=1,max_length=200)
def install_upgrade(app,auth,dbdep,admin,teacher,audit,fail,course_access,course_view):
 @app.get('/api/preferences')
 def pref(db=Depends(dbdep),u=Depends(auth)):
  s=db.get(Setting,'appearance:'+u.id);return json.loads(s.value) if s else {'font':16,'theme':'blue'}
 @app.put('/api/preferences')
 def pref_set(data:Appearance,db=Depends(dbdep),u=Depends(auth)):
  if data.theme not in ('green','blue','indigo','warm','contrast'):fail(422,'未知界面风格')
  k='appearance:'+u.id;s=db.get(Setting,k);v=json.dumps(data.model_dump())
  if s:s.value=v
  else:db.add(Setting(key=k,value=v))
  db.commit();return data
 @app.post('/api/courses/{cid}/revise')
 def revise(cid:str,db=Depends(dbdep),u=Depends(auth)):
  teacher(u);old=db.get(Course,cid)
  if not old or (old.owner!=u.id and u.role!='admin'):fail(403,'仅负责人可创建修订版')
  if old.state=='draft':return course_view(old,u,db,True)
  c=Course(owner=u.id,title=(old.title+'（修订版）')[:200],audience=old.audience,summary=old.summary,capacity=old.capacity,lessons=old.lessons);db.add(c);db.flush()
  for a in db.scalars(select(CourseAttachment).where(CourseAttachment.course_id==cid)):
   db.add(CourseAttachment(course_id=c.id,lesson_index=a.lesson_index,filename=a.filename,mime=a.mime,size=a.size,key=a.key,sha=a.sha))
  audit(db,u,'course_revision_from_'+cid,c.id);db.commit();return course_view(c,u,db,True)
 @app.get('/api/admin/migration-info')
 def migration(u=Depends(auth)):
  admin(u);return {'database':'SQLite','files':'data/objects','backup':'备份数据.cmd','restore':'恢复数据.cmd','notice':'关闭平台后备份完整数据库和附件；新电脑完整解压程序并运行恢复数据.cmd。备份不含模型API Key，需重新配置；备份含私有资料，妥善保管。'}
