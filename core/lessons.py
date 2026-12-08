"""Stable unit identity layered on the existing SQLite schema, without dropping data."""
import json
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from .db import Course, CourseAttachment, Completion, Session, uid

class QuizIn(BaseModel):
 question: str=Field(min_length=3,max_length=800)
 options: list[str]=Field(min_length=2,max_length=6)
 answer: int=Field(ge=0,le=5)
 explanation: str=Field(min_length=5,max_length=2000)
 @model_validator(mode='after')
 def check_answer(self):
  if self.answer>=len(self.options) or any(not s.strip() or len(s)>500 for s in self.options):raise ValueError('练习答案或选项不合法')
  return self

class SceneIn(BaseModel):
 title: str=Field(min_length=1,max_length=100)
 body: str=Field(min_length=1,max_length=700)
 narration: str=Field(default='',max_length=5000)
 sources: list[str]=Field(default_factory=list,max_length=12)

class LessonIn(BaseModel):
 id: str=Field(default='',max_length=40,pattern=r'^[a-zA-Z0-9_-]*$')
 title: str=Field(min_length=1,max_length=160)
 content: str=Field(default='',max_length=20000)
 question: str=Field(default='',max_length=500)
 objectives: list[str]=Field(default_factory=list,max_length=8)
 minutes: int=Field(default=15,ge=1,le=180)
 knowledge_ids: list[str]=Field(default_factory=list,max_length=20)
 knowledge_card: str=Field(default='',max_length=5000)
 case: str=Field(default='',max_length=6000)
 quiz: list[QuizIn]=Field(default_factory=list,max_length=10)
 scenes: list[SceneIn]=Field(default_factory=list,max_length=20)
 training: str=Field(default='',max_length=10000)

def with_ids(lessons):
 out=[];seen=set()
 for value in lessons:
  row=dict(value);lid=row.get('id') or uid()
  if lid in seen:raise ValueError('学习单元ID重复')
  row['id']=lid;seen.add(lid);out.append(row)
 return out

def migrate_ids():
 """Idempotent additive migration; legacy index references retain their meaning."""
 with Session() as db:
  for c in db.scalars(select(Course)):
   rows=json.loads(c.lessons)
   if any(not x.get('id') for x in rows):c.lessons=json.dumps(with_ids(rows),ensure_ascii=False)
  db.commit()

def remap_attachments(db,c,new):
 old=json.loads(c.lessons);mapping={x.get('id'):i for i,x in enumerate(new)}
 if len(mapping)!=len(new):raise ValueError('学习单元ID重复')
 old_ids={x.get('id') for x in old}
 if db.scalar(select(Completion.id).where(Completion.course_id==c.id)) and [x.get('id') for x in old]!=[x.get('id') for x in new]:raise ValueError('已有学习记录的课程不能重排，请先创建修订版')
 for a in db.scalars(select(CourseAttachment).where(CourseAttachment.course_id==c.id)):
  lid=old[a.lesson_index].get('id') if 0<=a.lesson_index<len(old) else None
  if lid not in mapping:raise ValueError('被删除单元仍有附件，请使用单元旁的删除按钮')
  a.lesson_index=mapping[lid]
 return new
