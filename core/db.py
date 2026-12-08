import os,time,uuid
from pathlib import Path
from sqlalchemy import create_engine,event,String,Text,Integer,Float,ForeignKey,UniqueConstraint
from sqlalchemy.dialects.mysql import LONGTEXT, DOUBLE
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column,sessionmaker
ROOT=Path(__file__).resolve().parents[1]
DATA=Path(os.getenv('AGRI_DATA_DIR',str(ROOT/'data'))).resolve();DATA.mkdir(parents=True,exist_ok=True)
URL=os.getenv('DATABASE_URL','sqlite:///'+str(DATA/'platform.db'))
# Preserve large course documents and timestamp precision on MySQL.
Text=Text().with_variant(LONGTEXT(),'mysql')
Float=Float().with_variant(DOUBLE(),'mysql')
engine=create_engine(URL,connect_args={'check_same_thread':False,'timeout':20} if URL.startswith('sqlite:') else {},pool_pre_ping=True)
if URL.startswith('sqlite:'):
 @event.listens_for(engine,'connect')
 def configure(conn,_):conn.execute('PRAGMA foreign_keys=ON');conn.execute('PRAGMA journal_mode=WAL')
Session=sessionmaker(engine,expire_on_commit=False)
def uid():return uuid.uuid4().hex
def now():return time.time()
class Base(DeclarativeBase):pass
class User(Base):
 __tablename__='users'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 username:Mapped[str]=mapped_column(String(100),unique=True)
 name:Mapped[str]=mapped_column(String(100))
 password:Mapped[str]=mapped_column(Text)
 role:Mapped[str]=mapped_column(String(20),default='student')
 must_change:Mapped[int]=mapped_column(Integer,default=0)
class LoginSession(Base):
 __tablename__='sessions'
 token:Mapped[str]=mapped_column(String(64),primary_key=True)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 csrf:Mapped[str]=mapped_column(String(64))
 expires:Mapped[float]=mapped_column(Float)
class Audit(Base):
 __tablename__='audit'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 actor:Mapped[str]=mapped_column(String(100))
 action:Mapped[str]=mapped_column(String(80))
 target:Mapped[str]=mapped_column(String(100),default='')
 at:Mapped[float]=mapped_column(Float,default=now)
class Resource(Base):
 __tablename__='resources'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 title:Mapped[str]=mapped_column(String(200))
 filename:Mapped[str]=mapped_column(String(250))
 key:Mapped[str]=mapped_column(String(500))
 sha256:Mapped[str]=mapped_column(String(64))
 size:Mapped[int]=mapped_column(Integer)
 rights:Mapped[str]=mapped_column(String(400))
 state:Mapped[str]=mapped_column(String(20),default='parsing')
 error:Mapped[str]=mapped_column(String(300),default='')
 reviewer:Mapped[str]=mapped_column(String(32),default='')
 created:Mapped[float]=mapped_column(Float,default=now)
class Chunk(Base):
 __tablename__='chunks'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 resource_id:Mapped[str]=mapped_column(ForeignKey('resources.id'))
 anchor:Mapped[str]=mapped_column(String(100))
 text:Mapped[str]=mapped_column(Text)
class Course(Base):
 __tablename__='courses'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 title:Mapped[str]=mapped_column(String(200))
 audience:Mapped[str]=mapped_column(String(50))
 summary:Mapped[str]=mapped_column(Text)
 lessons:Mapped[str]=mapped_column(Text)
 state:Mapped[str]=mapped_column(String(20),default='draft')
 capacity:Mapped[int]=mapped_column(Integer,default=100)
 enrolled:Mapped[int]=mapped_column(Integer,default=0)
 created:Mapped[float]=mapped_column(Float,default=now)
class Enrollment(Base):
 __tablename__='enrollments'
 __table_args__=(UniqueConstraint('user_id','course_id'),)
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
class StudyNote(Base):
 __tablename__='study_notes'
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'),primary_key=True)
 lesson_id:Mapped[str]=mapped_column(String(64),primary_key=True)
 body:Mapped[str]=mapped_column(Text,default='')
class Completion(Base):
 __tablename__='completions'
 __table_args__=(UniqueConstraint('user_id','course_id','lesson_index'),)
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 lesson_index:Mapped[int]=mapped_column(Integer)
 reflection:Mapped[str]=mapped_column(Text)
 created:Mapped[float]=mapped_column(Float,default=now)
class Work(Base):
 __tablename__='works'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 title:Mapped[str]=mapped_column(String(200))
 body:Mapped[str]=mapped_column(Text,default='')
 revision:Mapped[int]=mapped_column(Integer,default=1)
 updated:Mapped[float]=mapped_column(Float,default=now)
class Submission(Base):
 __tablename__='submissions'
 __table_args__=(UniqueConstraint('work_id','revision'),)
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 work_id:Mapped[str]=mapped_column(ForeignKey('works.id'))
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 revision:Mapped[int]=mapped_column(Integer)
 title:Mapped[str]=mapped_column(String(200))
 body:Mapped[str]=mapped_column(Text)
 state:Mapped[str]=mapped_column(String(20),default='pending')
 created:Mapped[float]=mapped_column(Float,default=now)
class Feedback(Base):
 __tablename__='feedback'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 submission_id:Mapped[str]=mapped_column(ForeignKey('submissions.id'))
 teacher:Mapped[str]=mapped_column(ForeignKey('users.id'))
 comment:Mapped[str]=mapped_column(Text)
 decision:Mapped[str]=mapped_column(String(20))
 score:Mapped[int|None]=mapped_column(Integer,nullable=True)
 created:Mapped[float]=mapped_column(Float,default=now)
class Job(Base):
 __tablename__='jobs'
 __table_args__=(UniqueConstraint('owner','request_key'),)
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 kind:Mapped[str]=mapped_column(String(20))
 request_key:Mapped[str]=mapped_column(String(80))
 payload:Mapped[str]=mapped_column(Text)
 result:Mapped[str]=mapped_column(Text,default='')
 state:Mapped[str]=mapped_column(String(20),default='queued')
 error:Mapped[str]=mapped_column(String(300),default='')
 lease:Mapped[str]=mapped_column(String(32),default='')
 deadline:Mapped[float]=mapped_column(Float,default=0)
 created:Mapped[float]=mapped_column(Float,default=now)
class Setting(Base):
 __tablename__='settings'
 key:Mapped[str]=mapped_column(String(80),primary_key=True)
 value:Mapped[str]=mapped_column(Text)
def init_db():
 Base.metadata.create_all(engine)
 with Session() as db:
  s=db.get(Setting,'schema_version')
  if s and s.value!='1':raise RuntimeError('数据库结构版本不兼容；未执行自动迁移')
  if not s:db.add(Setting(key='schema_version',value='1'));db.commit()

class KnowledgeMeta(Base):
 __tablename__='knowledge_meta'
 resource_id:Mapped[str]=mapped_column(ForeignKey('resources.id'),primary_key=True)
 kind:Mapped[str]=mapped_column(String(40),default='原始资料')
 topic:Mapped[str]=mapped_column(String(100),default='农业智能科学')
 source:Mapped[str]=mapped_column(Text,default='')
 conditions:Mapped[str]=mapped_column(Text,default='')
 course_ids:Mapped[str]=mapped_column(Text,default='[]')
 acquisition:Mapped[str]=mapped_column(String(40),default='文件上传')
 evidence_eligible:Mapped[int]=mapped_column(Integer,default=1)
class WorkProfile(Base):
 __tablename__='work_profiles'
 work_id:Mapped[str]=mapped_column(ForeignKey('works.id'),primary_key=True)
 track:Mapped[str]=mapped_column(String(40),default='科研基础训练')
class CourseReview(Base):
 __tablename__='course_reviews'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 reviewer:Mapped[str]=mapped_column(ForeignKey('users.id'))
 decision:Mapped[str]=mapped_column(String(30))
 comment:Mapped[str]=mapped_column(Text)
 created:Mapped[float]=mapped_column(Float,default=now)
class ChatThread(Base):
 __tablename__='chat_threads'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 owner:Mapped[str]=mapped_column(ForeignKey('users.id'))
 title:Mapped[str]=mapped_column(String(100))
 created:Mapped[float]=mapped_column(Float,default=now)

class CourseAttachment(Base):
 __tablename__='course_attachments'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 lesson_index:Mapped[int]=mapped_column(Integer)
 filename:Mapped[str]=mapped_column(String(240))
 mime:Mapped[str]=mapped_column(String(100))
 size:Mapped[int]=mapped_column(Integer)
 key:Mapped[str]=mapped_column(Text)
 sha:Mapped[str]=mapped_column(String(64))
 created:Mapped[float]=mapped_column(Float,default=now)

class LearningPosition(Base):
 __tablename__='learning_positions'
 __table_args__=(UniqueConstraint('user_id','course_id','lesson_id'),)
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 lesson_id:Mapped[str]=mapped_column(String(40))
 position:Mapped[str]=mapped_column(Text,default='{}')
 updated:Mapped[float]=mapped_column(Float,default=now)

class LessonQuestion(Base):
 __tablename__='lesson_questions'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 lesson_id:Mapped[str]=mapped_column(String(40))
 anchor:Mapped[str]=mapped_column(String(200),default='')
 question:Mapped[str]=mapped_column(Text)
 answer:Mapped[str]=mapped_column(Text,default='')
 teacher:Mapped[str]=mapped_column(String(32),default='')
 created:Mapped[float]=mapped_column(Float,default=now)
 answered:Mapped[float]=mapped_column(Float,default=0)

class QuizAttempt(Base):
 __tablename__='quiz_attempts'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 user_id:Mapped[str]=mapped_column(ForeignKey('users.id'))
 course_id:Mapped[str]=mapped_column(ForeignKey('courses.id'))
 lesson_id:Mapped[str]=mapped_column(String(40))
 answers:Mapped[str]=mapped_column(Text)
 result:Mapped[str]=mapped_column(Text)
 created:Mapped[float]=mapped_column(Float,default=now)
