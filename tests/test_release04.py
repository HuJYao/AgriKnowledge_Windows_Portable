import io,base64,zipfile
from sqlalchemy import select
from core.db import *
from core.teaching_media import make_ppt,make_doc,read_office,edit_copy
from workers.main import tick
from test_local_test_mode import config,running,enter
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6w5kAAAAASUVORK5CYII=')
IMG='data:image/png;base64,'+base64.b64encode(PNG).decode()
def draft(c):
 return c.post('/api/courses',json={'title':'AI课程','summary':'基于证据分析农业监测问题的试验课程。','lessons':[{'title':'第一单元','question':'如何结合证据验证棉花氮素诊断？'}]}).json()['id']
def test_office_generation_and_copy_preserves_original():
 raw=make_ppt([{'title':'棉花氮素诊断','body':'观测证据\n独立验证','image':IMG},{'title':'研究边界','body':'不能替代实验'}]);p=read_office('x.pptx',raw)
 assert len(p['pages'])==2 and any(i['type']=='image' for i in p['pages'][0]['items'])
 from pptx import Presentation
 pres=Presentation(io.BytesIO(raw));assert len(pres.slides)==2;assert pres.slides[0].shapes[0].text=='棉花氮素诊断'
 copy=edit_copy('x.pptx',raw,{p['fields'][0]['id']:'已修订的诊断问题'})
 assert read_office('x.pptx',copy)['fields'][0]['text']=='已修订的诊断问题'
 assert read_office('x.pptx',raw)['fields'][0]['text']=='棉花氮素诊断'
 with zipfile.ZipFile(io.BytesIO(copy)) as z:assert z.read('ppt/media/studio1.png')==PNG
 doc=make_doc('课程讲义','第一段\n第二段',IMG);p=read_office('x.docx',doc);assert any(x.get('image') for x in p['pages'][0]['blocks'])
 new=edit_copy('x.docx',doc,{p['fields'][1]['id']:'修订内容'})
 from docx import Document
 assert Document(io.BytesIO(new)).paragraphs[1].text=='修订内容'
 with zipfile.ZipFile(io.BytesIO(new)) as z:assert b'xmlns:w14=' in z.read('word/document.xml')

def test_studio_routes_permissions_and_published_freeze(clients):
 t=clients['teacher'];cid=draft(t);url=f'/api/courses/{cid}/lessons/0/studio';payload={'kind':'ppt','title':'农业课件','slides':[{'title':'棉花监测','body':'证据解释与验证'}]}
 assert clients['student'].post(url,json=payload).status_code==403
 a=t.post(url,json=payload);assert a.status_code==200,a.text;a=a.json();base=f'/api/courses/{cid}/attachments/'+a['id']
 p=t.get(base+'/preview');assert p.status_code==200,p.text
 copy=t.post(base+'/studio-copy',json={'changes':{p.json()['fields'][0]['id']:'新的标题'}});assert copy.status_code==200,copy.text
 assert t.get(base+'/preview').json()['fields'][0]['text']=='棉花监测'
 assert t.post(base+'/studio-copy',json={'changes':{'../../evil':'wrong'}}).status_code==422
 assert t.post('/api/courses/'+cid+'/publish').status_code==200
 assert t.post(url,json=payload).status_code==409
 assert t.post(base+'/studio-copy',json={'changes':{}}).status_code==409
 assert clients['student'].get(base+'/preview').status_code==403
 assert clients['reviewer'].post('/api/courses/'+cid+'/review',json={'decision':'published','comment':'已经核对课程内容和附件，准予发布。'}).status_code==200
 assert clients['student'].post('/api/courses/'+cid+'/enroll').status_code==200
 assert clients['student'].get(base+'/preview').status_code==200

def test_knowledge_media_original_vs_verified_evidence(clients):
 t=clients['teacher'];r=t.post('/api/knowledge/media',data={'title':'棉花观测图片','rights':'团队原创有权用于教学'},files={'file':('image.png',PNG,'image/png')});assert r.status_code==200,r.text;rid=r.json()['id']
 assert t.post('/api/knowledge/media',data={'title':'重复图片','rights':'团队原创有权用于教学'},files={'file':('same.png',PNG)}).json()['duplicate']
 assert clients['student'].get(f'/api/resources/{rid}/file').status_code==403
 assert clients['reviewer'].post(f'/api/resources/{rid}/review',json={'decision':'published'}).status_code==200
 with Session() as db:
  assert not db.get(KnowledgeMeta,rid).evidence_eligible
  assert not db.scalar(select(Chunk.id).where(Chunk.resource_id==rid))
 assert clients['student'].get(f'/api/resources/{rid}/file').content==PNG
 payload={'text':'第1页 | 棉花氮素诊断需要独立验证、核对观测方法与适用条件。','source_note':'人工对照原始图片核对文字说明。','checked':True}
 assert t.put(f'/api/resources/{rid}/transcript',json=payload).status_code==409
 assert t.post(f'/api/resources/{rid}/review',json={'decision':'withdrawn'}).status_code==200
 assert clients['student'].put(f'/api/resources/{rid}/transcript',json=payload).status_code==403
 assert t.put(f'/api/resources/{rid}/transcript',json={**payload,'checked':False}).status_code==422
 assert t.put(f'/api/resources/{rid}/transcript',json=payload).status_code==200
 with Session() as db:
  assert db.get(Resource,rid).state=='draft';assert db.get(KnowledgeMeta,rid).evidence_eligible
  assert '第1页' in db.scalar(select(Chunk).where(Chunk.resource_id==rid)).anchor
 assert clients['reviewer'].post(f'/api/resources/{rid}/review',json={'decision':'published'}).status_code==200

def test_knowledge_ppt_parse_and_pdf_headers(clients):
 t=clients['teacher'];raw=make_ppt([{'title':'农业智能','body':'知识证据需要结合农业条件进行验证。'}])
 r=t.post('/api/knowledge/media',data={'title':'PPT知识','rights':'原创内容授权教学使用'},files={'file':('x.pptx',raw)});assert r.status_code==200,r.text;rid=r.json()['id'];tick()
 assert t.get(f'/api/resources/{rid}/text').json()['resource']['state']=='draft'
 assert t.get(f'/api/resources/{rid}/preview').json()['kind']=='slides'
 from pypdf import PdfWriter
 w=PdfWriter();w.add_blank_page(300,300);b=io.BytesIO();w.write(b);cid=draft(t)
 a=t.post(f'/api/courses/{cid}/lessons/0/attachments',files={'file':('x.pdf',b.getvalue())}).json()
 res=t.get(a['url']);assert res.headers['x-frame-options']=='SAMEORIGIN'
 assert "frame-ancestors 'self'" in res.headers['content-security-policy']
 assert t.get('/api/public').headers['x-frame-options']=='DENY'

def test_local_role_switch_persists_and_revokes_previous_session(tmp_path):
 env=config(tmp_path/'data')
 with running(env,tmp_path/'server.log') as c:
  teacher=enter(c);old=c.cookies.get('agri_session');cid=draft(c)
  r=c.post('/api/auth/local-session',headers={'X-Agri-Local-Test':'1'},json={'role':'student'});assert r.status_code==200,r.text
  student=r.json();c.headers['X-CSRF-Token']=student['csrf'];assert student['user']['role']=='student'
  assert c.get('/api/auth/me').json()['user']['id']==student['user']['id'];assert c.get('/api/admin/model').status_code==403
  assert c.post('/api/courses',json={'title':'bad','lessons':[{'title':'bad'}]}).status_code==403
  r=c.post('/api/auth/local-session',headers={'X-Agri-Local-Test':'1'},json={'role':'teacher'});assert r.json()['user']['id']==teacher['user']['id'];c.headers['X-CSRF-Token']=r.json()['csrf']
  assert c.get('/api/courses/'+cid).status_code==200
  import httpx
  with httpx.Client(base_url=env['PUBLIC_ORIGIN'],trust_env=False,cookies={'agri_session':old}) as stale:assert stale.get('/api/auth/me').status_code==401
  assert c.post('/api/auth/local-session',headers={'X-Agri-Local-Test':'1'},json={'role':'admin'}).status_code==422

def test_additional_themes_and_bounded_parser(clients):
 c=clients['student']
 for theme in ('blue','indigo','warm'):
  assert c.put('/api/preferences',json={'font':20,'theme':theme}).status_code==200
  assert c.get('/api/preferences').json()['theme']==theme
 import pytest
 from core.teaching_media import xml
 with pytest.raises(ValueError):xml(b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>')
