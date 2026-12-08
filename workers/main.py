import json,time,logging,subprocess,sys
from sqlalchemy import select,update,delete
from core.db import *
from core import storage,science,acquisition,curriculum,narration
log=logging.getLogger('agri.worker')
def beat(db):
 s=db.get(Setting,'worker_heartbeat')
 if s:s.value=str(now())
 else:db.add(Setting(key='worker_heartbeat',value=str(now())))
def tick():
 with Session() as db:
  beat(db)
  for j in db.scalars(select(Job).where(Job.state=='running',Job.deadline<now())):
   j.state='failed';j.error='任务租约过期，未自动重试以避免重复消费';j.lease=''
   if j.kind=='parse':
    r=db.get(Resource,json.loads(j.payload)['resource_id'])
    if r:r.state='failed';r.error=j.error
  db.commit();j=db.scalar(select(Job).where(Job.state=='queued').order_by(Job.created).limit(1))
  if not j:return False
  token=uid();jid=j.id;kind=j.kind;p=json.loads(j.payload)
  changed=db.execute(update(Job).where(Job.id==jid,Job.state=='queued').values(state='running',lease=token,deadline=now()+300));db.commit()
  if not changed.rowcount:return True
 result=None;chunks=None;error=''
 try:
  if kind=='parse':
   with Session() as db:r=db.get(Resource,p['resource_id']);key=r.key;filename=r.filename
   proc=subprocess.run([sys.executable,'-X','utf8','-B','-m','workers.parse_file',filename],input=storage.get(key),capture_output=True,timeout=40)
   try:decoded=json.loads(proc.stdout)
   except (ValueError,UnicodeDecodeError):raise ValueError('解析已停止，格式异常或超出资源限制')
   if proc.returncode or 'error' in decoded:raise ValueError(decoded.get('error','解析失败'))
   chunks=decoded['chunks'];result={'chunks':len(chunks)}
  elif kind=='course_design':result=curriculum.generate_course(p)
  elif kind=='course_video':result=narration.create(p)
  elif kind=='chat':result=science.run_chat(p)
  else:result=science.run_science(p)
 except Exception as e:
  error=str(e)[:250] if isinstance(e,ValueError) else '任务处理失败，请核对服务和文件；未生成替代内容';log.warning('Job %s: %s',jid,type(e).__name__)
 with Session() as db:
  changed=db.execute(update(Job).where(Job.id==jid,Job.state=='running',Job.lease==token,Job.deadline>=now()).values(state='failed' if error else 'done',error=error,result=json.dumps(result,ensure_ascii=False) if result else '',lease=''))
  if not changed.rowcount:db.rollback();return True
  if kind=='parse':
   r=db.get(Resource,p['resource_id']);r.state='failed' if error else 'draft';r.error=error
   if chunks:db.execute(delete(Chunk).where(Chunk.resource_id==r.id));db.add_all([Chunk(resource_id=r.id,anchor=a,text=t) for a,t in chunks])
  beat(db);db.commit()
 return True
def main():
 init_db();logging.basicConfig(level=logging.INFO)
 while True:
  try:acquisition.scan_inbox();busy=tick()
  except Exception:log.exception('Queue failure');busy=False
  time.sleep(.3 if busy else 2)
if __name__=='__main__':main()
