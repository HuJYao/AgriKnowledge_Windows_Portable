"""Synthetic-only QA harness: production uses apps.api.main, never this module."""
import secrets,json
from sqlalchemy import select
from core.db import *
if DATA.name!='.preview-data' or not (DATA/'synthetic-only').exists():raise RuntimeError('Refusing to register preview routes outside synthetic sandbox')
from apps.api.main import app,ph,digest,Response,BaseModel,HTTPException
init_db();app.state.preview=True
with Session() as db:
 if not db.scalar(select(User.id)):
  for role,name in [('teacher','示例教师'),('student','示例学习者'),('admin','演示管理员')]:db.add(User(id='preview-'+role,username='preview.'+role,name=name,role=role,password=ph.hash(secrets.token_urlsafe(32))))
  db.commit()
  from core.curriculum import install_pilot
  install_pilot(db,'preview-teacher',True);db.commit()
class PreviewIn(BaseModel):role:str
@app.post('/api/preview/session')
def preview_session(data:PreviewIn,response:Response):
 if data.role not in ('teacher','student','admin'):raise HTTPException(400,'Unknown demo role')
 raw=secrets.token_urlsafe(40)
 with Session() as db:db.add(LoginSession(token=digest(raw),user_id='preview-'+data.role,csrf=secrets.token_urlsafe(32),expires=now()+3600));db.commit()
 response.set_cookie('agri_session',raw,httponly=True,samesite='strict',max_age=3600,path='/');return {'ok':True}
