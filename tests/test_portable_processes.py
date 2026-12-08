"""Service-process regression on the build host; not a Windows native test."""
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import json

ROOT = Path(__file__).resolve().parents[1]


def environment(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    data = tmp_path / '农业资料 中文目录'
    return {**os.environ, 'AGRI_DATA_DIR': str(data), 'DATABASE_URL': 'sqlite:///' + str(data / 'platform.db'),
            'STORAGE_BACKEND': 'local', 'HOST': '127.0.0.1', 'PORT': str(port),
            'PUBLIC_ORIGIN': f'http://127.0.0.1:{port}', 'COOKIE_SECURE': '0',
            'AGRI_API_MODULE': 'apps.api.main:app'}, data


def test_supervisor_stops_and_restarts_with_data_retained(tmp_path):
    env, data = environment(tmp_path)
    seed = 'from core.db import *; init_db(); s=Session(); s.add(User(username="portable-test",name="中文测试账号",password="synthetic-unusable-hash",role="admin")); s.commit(); s.close()'
    subprocess.run([sys.executable, '-X', 'utf8', '-c', seed], cwd=ROOT, env=env, check=True, timeout=15)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for iteration in range(2):
        with (tmp_path / f'run-{iteration}.log').open('w+') as log:
            proc = subprocess.Popen([sys.executable, '-X', 'utf8', 'run.py'], cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    assert proc.poll() is None
                    try:
                        with opener.open(env['PUBLIC_ORIGIN'] + '/api/public', timeout=1) as response:
                            public = json.load(response)
                        break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise AssertionError('Server did not start')
                assert public['initialized'] and public['storage'] == 'local' and not public['preview']
                assert public['build'] == __import__('apps.api.main',fromlist=['BUILD']).BUILD
                assert (data / 'worker.pid').exists()
            finally:
                proc.send_signal(signal.SIGTERM)
                proc.wait(timeout=15)
            assert proc.returncode == 0
            assert not (data / 'worker.pid').exists()


def test_failed_api_stops_worker_and_reports_nonzero_exit(tmp_path):
    env, data = environment(tmp_path)
    env['AGRI_API_MODULE'] = 'nonexistent_test_module:app'
    result = subprocess.run([sys.executable, '-X', 'utf8', 'run.py'], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 1
    assert '服务提前停止' in result.stderr
    assert not (data / 'worker.pid').exists()
