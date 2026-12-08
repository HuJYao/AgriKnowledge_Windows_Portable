import os,tempfile,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
TEST_DATA=Path(tempfile.mkdtemp(prefix='agri-qa-'))
os.environ.update(AGRI_DATA_DIR=str(TEST_DATA),DATABASE_URL='sqlite:///'+str(TEST_DATA/'platform.db'),STORAGE_BACKEND='local',COOKIE_SECURE='0',PUBLIC_ORIGIN='http://testserver')
import pytest
from fastapi.testclient import TestClient
from apps.api.main import app,ph
from core.db import *
PASSWORD='Isolated-test-password-123'
HASH=ph.hash(PASSWORD)
@pytest.fixture
def clients():
 Base.metadata.drop_all(engine);init_db()
 with Session() as db:
  db.add_all([User(id=r,username=r,name=r,password=HASH,role=('student' if r=='other' else 'teacher' if r=='reviewer' else r)) for r in ('admin','teacher','reviewer','student','other')]);db.commit()
 result={}
 for role in ('admin','teacher','reviewer','student','other'):
  c=TestClient(app);v=c.post('/api/auth/login',json={'username':role,'password':PASSWORD});assert v.status_code==200,v.text;c.headers['X-CSRF-Token']=v.json()['csrf'];result[role]=c
 yield result
 for c in result.values():c.close()
@pytest.fixture(scope='session',autouse=True)
def cleanup():
 yield
 engine.dispose();shutil.rmtree(TEST_DATA,ignore_errors=True)
