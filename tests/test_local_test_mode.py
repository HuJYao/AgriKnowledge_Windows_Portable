"""Real HTTP regression for explicit, temporary loopback-only test sessions."""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import socket
import sqlite3
import subprocess
import sys
import time

import httpx
import pytest
from core.local_access import validate_local_mode, valid_local_request

ROOT = Path(__file__).resolve().parents[1]


def config(data):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    return {**os.environ, 'AGRI_LOCAL_TEST_MODE': '1', 'AGRI_DATA_DIR': str(data),
            'DATABASE_URL': 'sqlite:///' + str(data / 'platform.db'), 'STORAGE_BACKEND': 'local',
            'HOST': '127.0.0.1', 'PORT': str(port), 'PUBLIC_ORIGIN': f'http://127.0.0.1:{port}',
            'COOKIE_SECURE': '0', 'AGRI_API_MODULE': 'apps.api.main:app'}


@contextmanager
def running(env, log_path):
    with log_path.open('w+') as log:
        proc = subprocess.Popen([sys.executable, '-X', 'utf8', 'run.py'], cwd=ROOT, env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        client = httpx.Client(base_url=env['PUBLIC_ORIGIN'], trust_env=False, timeout=3)
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    log.seek(0)
                    pytest.fail(log.read())
                try:
                    if client.get('/readyz').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                pytest.fail('Service did not become ready without console input')
            yield client
        finally:
            client.close()
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                proc.wait(timeout=15)


def enter(client):
    response = client.post('/api/auth/local-session', headers={'X-Agri-Local-Test': '1'}, json={})
    assert response.status_code == 200, response.text
    identity = response.json()
    client.headers['X-CSRF-Token'] = identity['csrf']
    return identity


def test_fresh_start_requires_no_input_preserves_session_and_data(tmp_path):
    data = tmp_path / '全新测试资料'
    env = config(data)
    with running(env, tmp_path / 'first.log') as client:
        assert client.get('/api/public').json()['local_test'] is True
        assert client.post('/api/auth/local-session').status_code == 403
        identity = enter(client)
        assert identity['user']['role'] == 'admin'
        assert identity['user']['must_change'] is False
        assert client.get('/api/admin/status').status_code == 200
        assert enter(client)['csrf'] == identity['csrf']
        response = client.post('/api/resources', data={'title':'中文免登录测试资料','rights':'测试原创'},
                               files={'file':('棉花测试.txt','棉花氮素诊断需要有明确证据并进行人工核验。'.encode(),'text/plain')})
        assert response.status_code == 200, response.text
        resource_id = response.json()['id']
    with running(env, tmp_path / 'restart.log') as client:
        again = enter(client)
        assert again['user']['id'] == identity['user']['id']
        assert resource_id in [r['id'] for r in client.get('/api/resources').json()['items']]
        with sqlite3.connect(data / 'platform.db') as db:
            assert db.execute('SELECT count(*) FROM users').fetchone()[0] == 1


def test_local_access_rejects_cross_origin_proxy_and_wrong_host(tmp_path):
    env = config(tmp_path / 'boundary-data')
    with running(env, tmp_path / 'boundary.log') as client:
        assert client.get('/api/public', headers={'Host':'attacker.invalid'}).status_code == 403
        assert client.get('/api/public', headers={'X-Forwarded-For':'127.0.0.1'}).status_code == 403
        assert client.post('/api/auth/local-session', headers={'X-Agri-Local-Test':'1','Origin':'https://attacker.invalid'}, json={}).status_code == 403
        enter(client)
        csrf = client.headers.pop('X-CSRF-Token')
        assert client.post('/api/admin/storage-probe').status_code == 403
        client.headers['X-CSRF-Token'] = csrf
        assert client.post('/api/admin/storage-probe').status_code == 200
    assert not valid_local_request('192.168.1.2', '127.0.0.1:8768', {}, 8768)


def test_existing_admin_unchanged_and_local_session_invalid_after_disable(tmp_path):
    data = tmp_path / 'existing-data'
    env = config(data)
    seed = 'from core.db import *; from argon2 import PasswordHasher; init_db(); s=Session(); s.add(User(id="existing-admin",username="owner",name="原管理员",password=PasswordHasher().hash("Existing-password-123"),role="admin",must_change=1));s.commit();s.close()'
    subprocess.run([sys.executable,'-X','utf8','-c',seed],cwd=ROOT,env=env,check=True,timeout=15)
    with sqlite3.connect(data / 'platform.db') as db:
        original = db.execute('SELECT password,must_change FROM users').fetchone()
    with running(env, tmp_path / 'existing.log') as client:
        identity = enter(client)
        assert identity['user']['id'] == 'existing-admin'
        assert not identity['user']['must_change']
        assert client.get('/api/dashboard').status_code == 200
        cookie = client.cookies.get('agri_session')
    with sqlite3.connect(data / 'platform.db') as db:
        assert db.execute('SELECT password,must_change FROM users').fetchone() == original
    env['AGRI_LOCAL_TEST_MODE'] = '0'
    with running(env, tmp_path / 'normal.log') as client:
        assert not client.get('/api/public').json()['local_test']
        client.cookies.set('agri_session', cookie)
        assert client.get('/api/auth/me').status_code == 401
        assert client.post('/api/auth/local-session',headers={'X-Agri-Local-Test':'1'},json={}).status_code in (404,405)
        response = client.post('/api/auth/login', json={'username':'owner','password':'Existing-password-123'})
        assert response.status_code == 200 and response.json()['user']['must_change']


def test_local_mode_rejects_cloud_configuration(tmp_path):
    env = config(tmp_path / 'forbidden')
    assert validate_local_mode(env)
    for key, value in [('HOST','0.0.0.0'),('PUBLIC_ORIGIN','https://example.com'),
                       ('STORAGE_BACKEND','cos'),('DATABASE_URL','postgresql://cloud/db'),('COOKIE_SECURE','1')]:
        with pytest.raises(RuntimeError,match='仅允许本机'):
            validate_local_mode({**env,key:value})
    result = subprocess.run([sys.executable,'run.py'], cwd=ROOT, env={**env,'HOST':'0.0.0.0'},
                            capture_output=True,text=True,timeout=15)
    assert result.returncode != 0 and '仅允许本机' in result.stderr
    assert not (tmp_path / 'forbidden/worker.pid').exists()
