from core.db import *
def new(t):
 return t.post('/api/courses',json={'title':'智慧农业教学','summary':'结合人工智能分析棉花生产中的监测问题。','lessons':[{'title':x,'content':'教学正文','question':'应当如何核对科学证据？'} for x in ['甲','乙','丙']]}).json()['id']
def test_draft_publish_student_visibility(clients):
 t=clients['teacher'];s=clients['student'];cid=new(t);url=f'/api/courses/{cid}'
 assert cid not in [c['id'] for c in s.get('/api/courses?include_deleted=true').json()]
 assert t.post(url+'/publish').status_code==200
 assert cid not in [c['id'] for c in s.get('/api/courses').json()]
 assert clients['reviewer'].post(url+'/review',json={'decision':'published','comment':'已核对所有课程内容与学习思考，准予发布。'}).status_code==200
 assert cid in [c['id'] for c in s.get('/api/courses').json()]
 assert t.get(url).json()['enrolled_count']==0
 assert s.post(url+'/enroll').status_code==200
 assert s.get(url).status_code==200
 assert t.delete(url).status_code==409
 assert t.delete(url+'/lessons/1').status_code==409

def test_course_trash_restores_attachments(clients):
 t=clients['teacher'];cid=new(t);url=f'/api/courses/{cid}'
 a=t.post(url+'/lessons/1/attachments',files={'file':('x.txt',b'original')}).json()
 assert clients['student'].delete(url).status_code==403
 assert clients['reviewer'].delete(url).status_code==403
 assert t.delete(url).status_code==200
 assert cid not in [c['id'] for c in t.get('/api/courses').json()]
 assert cid in [c['id'] for c in t.get('/api/courses?include_deleted=true').json()]
 assert t.post(url+'/publish').status_code==409
 assert t.post(url+'/restore').status_code==200
 assert t.get(a['url']).content==b'original'
 assert t.get(url).json()['state']=='draft'

def test_delete_middle_unit_retains_following_mapping(clients):
 t=clients['teacher'];cid=new(t);url=f'/api/courses/{cid}'
 a=t.post(url+'/lessons/1/attachments',files={'file':('b.txt',b'B')}).json()
 b=t.post(url+'/lessons/2/attachments',files={'file':('c.txt',b'C')}).json()
 assert clients['student'].delete(url+'/lessons/1').status_code==403
 assert t.delete(url+'/lessons/1').status_code==200
 assert [x['title'] for x in t.get(url).json()['lessons']]==['甲','丙']
 assert t.get(url+'/lessons/1/attachments').json()[0]['id']==b['id']
 assert t.get(b['url']).content==b'C'
 assert t.get(a['url']).status_code==404
 assert t.delete(url+'/lessons/9').status_code==404
 assert t.delete(url+'/lessons/1').status_code==200
 assert t.delete(url+'/lessons/0').status_code==409
