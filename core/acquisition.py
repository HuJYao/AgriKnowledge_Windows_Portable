"""Resource intake is separate from publication. No browser-side model credentials."""
import hashlib,json,re,os
from pathlib import Path
from urllib.parse import quote
import httpx
from sqlalchemy import select
from .db import *
from . import storage
KINDS=['概念知识','农业案例','方法与算法','原始资料','文献线索']
TOPICS=['农业智能科学','农业数据与感知','作物表型与健康','农业大模型与智能体','智能决策与装备','农业资源环境','可信AI与科研方法']
def meta_view(m):
 return {'kind':m.kind,'topic':m.topic,'source':m.source,'conditions':m.conditions,'course_ids':json.loads(m.course_ids),'acquisition':m.acquisition,'evidence_eligible':bool(m.evidence_eligible)} if m else {'kind':'原始资料','topic':'农业智能科学','source':'','conditions':'','course_ids':[],'acquisition':'历史上传','evidence_eligible':True}
def register(db,owner,title,filename,raw,rights,metadata):
 sha=hashlib.sha256(raw).hexdigest()
 old=db.scalar(select(Resource).where(Resource.owner==owner,Resource.sha256==sha))
 if old:return old,True
 rid=uid();suffix=Path(filename).suffix.lower()
 if suffix not in ('.txt','.md','.pdf','.docx'):raise ValueError('仅支持TXT、MD、PDF、DOCX')
 if not raw or len(raw)>5*1024*1024:raise ValueError('文件为空或超过5MB')
 key='resources/'+rid+'/'+sha+suffix;storage.put(key,raw)
 r=Resource(id=rid,owner=owner,title=title[:200],filename=filename[:250],key=key,sha256=sha,size=len(raw),rights=rights)
 db.add(r);db.flush();db.add(KnowledgeMeta(resource_id=rid,**metadata));db.add(Job(owner=owner,kind='parse',request_key=uid(),payload=json.dumps({'resource_id':rid})))
 db.add(Audit(actor=owner,action='resource_intake',target=rid));return r,False

def crossref(query='',doi=''):
 if doi and not re.fullmatch(r'10\.\d{4,9}/[^\s?#]{1,250}',doi):raise ValueError('请输入10.开头的有效DOI，不要填写网页地址')
 url='https://api.crossref.org/works'+('/'+quote(doi,safe='') if doi else '')
 with httpx.Client(timeout=18,follow_redirects=False) as client:
  r=client.get(url,params=None if doi else {'query.bibliographic':query,'rows':8},headers={'User-Agent':'AgriKnowledge/0.2 (educational metadata lookup)'})
  if r.status_code!=200:raise ValueError('Crossref服务暂不可用，HTTP '+str(r.status_code))
  msg=r.json()['message']
 out=[]
 for w in ([msg] if doi else msg.get('items',[])):
  out.append({'doi':w.get('DOI',''),'title':str((w.get('title') or ['未命名'])[0])[:500],'authors':', '.join(' '.join(filter(None,[a.get('given'),a.get('family')])) for a in w.get('author',[])[:12]),'journal':str((w.get('container-title') or [''])[0]),'year':str((w.get('published',{}).get('date-parts') or [['']])[0][0]),'url':'https://doi.org/'+quote(w.get('DOI',''),safe='/')})
 return out

_last=0
def _scan_inbox(force=False):
 global _last
 if os.getenv('AGRI_LOCAL_TEST_MODE')!='1' or (not force and now()-_last<15):return
 _last=now()
 with Session() as db:
  s=db.get(Setting,'inbox_config')
  if not s:return
  cfg=json.loads(s.value)
  if not force and not cfg.get('enabled'):return
  u=db.get(User,cfg.get('owner',''))
  if not u or u.role!='admin':return
  folder=Path(cfg.get('folder') or DATA/'inbox');folder.mkdir(exist_ok=True) if folder==DATA/'inbox' else None;log=[]
  if not folder.is_dir():return
  seen_row=db.get(Setting,'inbox_seen');seen=json.loads(seen_row.value) if seen_row else {};processed=0
  for f in sorted(folder.iterdir())[:1000]:
   if f.is_symlink() or not f.is_file() or f.suffix.lower() not in ('.txt','.md','.pdf','.docx'):continue
   if now()-f.stat().st_mtime<10:continue
   try:
    signature=str(f.stat().st_size)+':'+str(f.stat().st_mtime_ns)
    prior=seen.get(str(f.resolve()),{})
    if prior.get('signature')==signature and db.get(Resource,prior.get('resource_id','')):
     continue
    if processed>=20:break
    processed+=1
    if f.stat().st_size>5*1024*1024:raise ValueError('超过5MB，请拆分')
    raw=f.read_bytes();r,duplicate=register(db,u.id,f.stem,f.name,raw,cfg['rights'],{'kind':'原始资料','topic':'农业智能科学','source':'本机收件目录 / '+f.name,'conditions':'待内容审核补充','acquisition':'目录自动导入'});db.commit()
    seen[str(f.resolve())]={'signature':signature,'resource_id':r.id}
    log.append({'file':f.name,'status':'已登记（去重）' if duplicate else '已导入待解析','resource_id':r.id})
   except Exception as e:
    db.rollback();log.append({'file':f.name,'status':str(e)[:160] if isinstance(e,ValueError) else '导入失败，请检查文件与存储'})
  if seen_row:seen_row.value=json.dumps(seen)
  else:db.add(Setting(key='inbox_seen',value=json.dumps(seen)))
  record=db.get(Setting,'inbox_status');value=json.dumps({'at':now(),'items':log,'registered':len(seen)},ensure_ascii=False)
  if record:record.value=value
  else:db.add(Setting(key='inbox_status',value=value))
  db.commit()


def scan_inbox(force=False):
 # Cross-process lock: API one-shot imports and the worker must not overlap.
 lock=DATA/'inbox-import.lock'
 try:
  if lock.exists() and now()-lock.stat().st_mtime>600:lock.unlink()
  fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY)
 except FileExistsError:return
 try:
  os.close(fd)
  return _scan_inbox(force)
 finally:
  lock.unlink(missing_ok=True)
