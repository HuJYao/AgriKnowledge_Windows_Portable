import argparse,getpass,sqlite3,zipfile,hashlib,json,tempfile,re
from pathlib import Path
from sqlalchemy import select,delete
from argon2 import PasswordHasher
from core.db import *
ph=PasswordHasher(time_cost=3,memory_cost=65536,parallelism=2)
def secret():
 a=getpass.getpass('新密码（至少12字符）：');b=getpass.getpass('再次输入：')
 if a!=b or not 12<=len(a)<=128:raise SystemExit('密码不一致或长度不符合要求，未作修改')
 return a
def backup(destination):
 if not URL.startswith('sqlite:') or os.getenv('STORAGE_BACKEND','local')!='local':raise SystemExit('本命令仅适用于SQLite+本地文件；云端备份见部署说明')
 if (DATA/'worker.pid').exists():raise SystemExit('请先停止平台与Worker，再进行离线备份')
 src=Path(engine.url.database);dst=Path(destination).resolve()
 if not src.exists() or dst.is_relative_to(DATA):raise SystemExit('源数据库不存在，或备份路径位于数据目录内部')
 dst.parent.mkdir(parents=True,exist_ok=True);manifest={}
 with tempfile.TemporaryDirectory() as tmp:
  tmp=Path(tmp)
  with sqlite3.connect(src) as a,sqlite3.connect(tmp/'platform.db') as b:a.backup(b)
  with sqlite3.connect(tmp/'platform.db') as c:
   if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise SystemExit('数据库完整性检查未通过')
  files=[(tmp/'platform.db','platform.db')]+[(p,p.relative_to(DATA).as_posix()) for folder in ['objects','inbox'] for p in (DATA/folder).rglob('*') if p.is_file() and not p.is_symlink() and p.suffix!='.upload']
  with zipfile.ZipFile(dst,'w',zipfile.ZIP_DEFLATED) as z:
   for p,n in files:
    z.write(p,n)
    with p.open('rb') as inp:manifest[n]=hashlib.file_digest(inp,'sha256').hexdigest()
   z.writestr('manifest.json',json.dumps({'schema':1,'files':manifest,'secrets_included':False}))
 print('备份已生成，含私有数据且未加密；不含模型密钥：',dst)
def verify(source,target=None):
 with zipfile.ZipFile(source) as z:
  m=json.loads(z.read('manifest.json'))
  for n,h in m['files'].items():
   if Path(n).is_absolute() or '..' in Path(n).parts or '\\' in n or ':' in n or n.startswith('/'):raise SystemExit('非法路径')
   with z.open(n) as inp:
    if hashlib.file_digest(inp,'sha256').hexdigest()!=h:raise SystemExit('哈希校验失败：'+n)
  if target:
   dst=Path(target).resolve()
   if dst.exists() and any(dst.iterdir()):raise SystemExit('只允许恢复到独立空目录，禁止覆盖现有数据')
   dst.mkdir(parents=True,exist_ok=True)
   for n in m['files']:
    p=dst/n;p.parent.mkdir(parents=True,exist_ok=True)
    import shutil
    with z.open(n) as inp,p.open('wb') as out:shutil.copyfileobj(inp,out,1024*1024)
   with sqlite3.connect(dst/'platform.db') as c:
    if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise SystemExit('恢复数据库校验失败')
    c.execute('DELETE FROM sessions');c.execute("DELETE FROM settings WHERE key='model'");c.execute("UPDATE jobs SET state='cancelled',lease='',error='恢复后需人工重新发起任务' WHERE state IN ('queued','running')");c.commit()
   print('已恢复到：',dst,'；会话撤销，模型需重新配置')
  else:print('备份校验通过，共',len(m['files']),'个文件')
def main():
 p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True);s.add_parser('init');s.add_parser('setup-teaching');r=s.add_parser('reset-password');r.add_argument('username');b=s.add_parser('backup');b.add_argument('destination');v=s.add_parser('verify-backup');v.add_argument('source');v=s.add_parser('restore');v.add_argument('source');v.add_argument('target');a=p.parse_args()
 if a.cmd=='backup':return backup(a.destination)
 if a.cmd in ('restore','verify-backup'):return verify(a.source,getattr(a,'target',None))
 init_db()
 with Session() as db:
  if a.cmd in ('init','setup-teaching'):
   if a.cmd=='init' and db.scalar(select(User.id).limit(1)):print('已有账号，未覆盖。');return
   if a.cmd=='setup-teaching' and db.scalar(select(User.id).where(User.role=='admin',~User.username.like('local-test-%')).limit(1)):
    print('已有正式管理员账号，直接登录；忘记密码请使用账号恢复命令。');(DATA/'.formal-mode').write_text('1');return
   username=input('管理员账号（字母/数字/_.@-）：').strip().lower()
   if not re.fullmatch('[a-z0-9_.@-]{3,80}',username):raise SystemExit('账号格式不正确')
   name=input('管理员姓名：').strip() or '平台管理员';db.add(User(username=username,name=name[:80],password=ph.hash(secret()),role='admin'));db.commit();print('管理员已创建，可以启动平台。')
   if a.cmd=='setup-teaching':(DATA/'.formal-mode').write_text('1')
  else:
   u=db.scalar(select(User).where(User.username==a.username.lower()))
   if not u:raise SystemExit('账号不存在')
   u.password=ph.hash(secret());u.must_change=1;db.execute(delete(LoginSession).where(LoginSession.user_id==u.id));db.add(Audit(actor='local_operator',action='password_reset',target=u.id));db.commit();print('密码已重置；旧会话已撤销，下次登录需修改。')
if __name__=='__main__':main()
