def test_course_chronological_order_and_offset(clients):
 c=clients['teacher'];ids=[]
 for title in ['第一门课','第二门课','第三门课']:
  r=c.post('/api/courses',json={'title':title,'audience':'本科微课','summary':'测试课程','lessons':[{'title':'知识单元','content':'','question':''}]})
  assert r.status_code==200,r.text;ids.append(r.json()['id'])
 rows=c.get('/api/courses').json();assert [x['id'] for x in rows]==ids
 assert [x['id'] for x in c.get('/api/courses?offset=1').json()]==ids[1:]
 assert 'created' in rows[0]
