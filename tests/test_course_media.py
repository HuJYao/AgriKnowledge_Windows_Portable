from core.db import *

def create(c):
 r=c.post('/api/courses',json={'title':'视频课程','summary':'以真实农业案例开展智慧农业教学。','lessons':[{'title':'视频学习','content':'','question':'本节有哪些科学问题？'}]});assert r.status_code==200,r.text;return r.json()['id']
def test_attachment_course_flow(clients):
 c=clients;t=c['teacher'];cid=create(t);base=f'/api/courses/{cid}/lessons/0/attachments'
 assert t.post(f'/api/courses/{cid}/publish').status_code==422
 r=t.post(base,files={'file':('lesson.mp4',b'video-test-bytes','video/mp4')});assert r.status_code==200,r.text
 a=r.json();assert t.get(a['url'],headers={'Range':'bytes=0-4'}).status_code==206
 assert t.get(a['url']).content==b'video-test-bytes'
 assert c['other'].get(a['url']).status_code==403
 assert c['reviewer'].post(base,files={'file':('x.txt',b'x')}).status_code==403
 assert t.post(base,files={'file':('lesson.mp4',b'video-test-bytes')}).json()['id']==a['id']
 assert len(t.get(base).json())==1
 assert t.post(base,files={'file':('x.html',b'<script>')}).status_code==415
 assert t.post(base,files={'file':('x.pdf',b'')}).status_code==422
 assert t.post(f'/api/courses/{cid}/publish').status_code==200
 assert t.post(base,files={'file':('x.txt',b'x')}).status_code==409
 assert c['reviewer'].get(a['url']).status_code==200
 assert c['reviewer'].post(f'/api/courses/{cid}/review',json={'decision':'published','comment':'已经检查课程内容和视频资料，审核通过。'}).status_code==200
 assert c['student'].post(f'/api/courses/{cid}/enroll').status_code==200
 assert c['student'].get(a['url']).status_code==200
 assert t.delete(f'/api/courses/{cid}/attachments/'+a['id']).status_code==409

def test_attachment_remove_and_legacy(clients):
 t=clients['teacher'];cid=create(t);base=f'/api/courses/{cid}/lessons/0/attachments'
 a=t.post(base,files={'file':('讲义.pdf',b'%PDF-test')}).json()
 assert t.delete(f'/api/courses/{cid}/attachments/'+a['id']).status_code==200
 assert t.get(a['url']).status_code==404
 assert t.get(base).json()==[]
 assert t.post(base.replace('/0/','/9/'),files={'file':('x.txt',b'x')}).status_code==422
 # Table upgrade must preserve existing courses.
 CourseAttachment.__table__.drop(engine);init_db()
 with Session() as db:assert db.get(Course,cid)
