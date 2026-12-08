"""Self-contained Windows launcher. Never installs packages or uses system Python."""
import argparse
from datetime import datetime
import hashlib
from importlib import metadata
import json
import os
import signal
from pathlib import Path
import struct
import subprocess
import sys
import threading
import traceback
import urllib.request
import webbrowser

from scripts.local_start import exclusive_local_start, local_environment, open_when_ready, port_available, open_platform_browser

APP = Path(__file__).resolve().parents[1]
HOME_DIR = APP.parent
BUILD = 'AKSP-WINDOWS-PORTABLE-0.5.2-20261116'


def check_runtime():
    if sys.platform != 'win32' or struct.calcsize('P') != 8:
        raise RuntimeError('此包面向 Windows 10/11 的 Intel/AMD 64位系统。')
    if Path(sys.executable).resolve() != (HOME_DIR / 'runtime/python.exe').resolve():
        raise RuntimeError('请双击主目录的“启动平台.cmd”，使用包内运行环境。')
    if sys.version_info[:3] != (3, 14, 10):
        raise RuntimeError('包内运行环境版本不匹配，请重新完整解压。')
    missing = []
    for line in (APP / 'requirements-portable-lock.txt').read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):
            continue
        name, expected = line.split('==')
        try:
            if metadata.version(name) != expected:
                missing.append(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
    if missing:
        raise RuntimeError('包内依赖不完整：' + ', '.join(missing) + '。请重新解压完整程序包。')
    # Verify real Windows extension loads before asking the user to create an account.
    import sqlite3
    import ssl
    import fastapi
    import pydantic_core
    import uvicorn
    from argon2 import PasswordHasher
    from lxml import etree
    from sqlalchemy import create_engine, text
    from docx import Document
    from pypdf import PdfReader
    checker = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
    assert checker.verify(checker.hash('local-runtime-check'), 'local-runtime-check')
    assert etree.fromstring(b'<local/>').tag == 'local'
    engine = create_engine('sqlite:///:memory:')
    with engine.connect() as conn:
        assert conn.execute(text('SELECT 1')).scalar() == 1
    engine.dispose()
    return {'python': sys.version.split()[0], 'sqlite': sqlite3.sqlite_version,
            'openssl': ssl.OPENSSL_VERSION, 'dependency_check': 'passed'}


def read_public(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url + '/api/public', timeout=2) as response:
        return json.load(response)


def existing_platform(url):
    try:
        public = read_public(url)
        return (isinstance(public, dict) and
                public.get('build') == 'AKSP-KNOWLEDGE-0.5.2-20261116' and
                public.get('storage') == 'local' and not public.get('preview'))
    except (OSError, ValueError):
        return False


def select_local_port(requested):
    # Never kill another process or weaken loopback restrictions.
    for candidate in range(requested, min(requested + 21, 65536)):
        if port_available(candidate):
            return candidate, False
        if existing_platform(f'http://127.0.0.1:{candidate}'):
            return candidate, True
    raise RuntimeError(f'{requested}起连续21个端口均不可用；未停止任何其他程序。')


def save_open_link(url):
    (HOME_DIR / '打开平台.url').write_bytes(('[InternetShortcut]\r\nURL=' + url + '/\r\n').encode('ascii'))


def diagnose(data, port):
    result = {'schema': 'agri-portable-diagnostic-v1', 'build': BUILD,
              'time': datetime.now().isoformat(timespec='seconds'),
              'data_dir': str(data), 'url': f'http://127.0.0.1:{port}',
              'scope': 'runtime_and_file_integrity_no_passwords_or_research_content'}
    try:
        result.update(check_runtime())
    except Exception as error:
        result['runtime_error'] = str(error)
    manifest_path = HOME_DIR / 'PACKAGE_MANIFEST.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        wrong = []
        for name, expected in manifest['files'].items():
            path = HOME_DIR / name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                wrong.append(name)
        result['package_checked_files'] = len(manifest['files'])
        result['package_mismatch'] = wrong
    else:
        result['manifest_error'] = '缺少程序包校验清单'
    result['port_available'] = port_available(port)
    result['services'] = []
    for candidate in range(port, min(port+21,65536)):
        if not port_available(candidate):
            try:
                info=read_public(f'http://127.0.0.1:{candidate}')
                result['services'].append({'port':candidate,'build':info.get('build'),'local_test':info.get('local_test')})
            except Exception:
                result['services'].append({'port':candidate,'state':'occupied_or_unresponsive'})
    result['database_exists'] = (data / 'platform.db').is_file()
    logs = HOME_DIR / 'logs'
    logs.mkdir(exist_ok=True)
    output = logs / 'AgriKnowledge_Portable_Diagnostic.json'
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('诊断记录已保存：' + str(output))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result.get('runtime_error') or result.get('manifest_error') or result.get('package_mismatch')))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', nargs='?', choices=['start', 'backup', 'diagnose'], default='start')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--port', type=int, default=8768)
    parser.add_argument('--data-dir', type=Path)
    parser.add_argument('--account-login', action='store_true', help='以后恢复正式账号登录时使用')
    args = parser.parse_args()
    data = (args.data_dir or HOME_DIR / 'data').resolve()
    env, data, port = local_environment({**os.environ, 'AGRI_DATA_DIR': str(data), 'PORT': str(args.port)})
    # Do not inherit a cloud database, object store or preview API configuration.
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    # This personal test release uses sidebar role switching; formal entry is deferred.
    env['AGRI_LOCAL_TEST_MODE'] = '0' if args.account_login else '1'
    env['ALLOW_LOCAL_MODEL']='1'
    try:
        if args.action == 'diagnose':
            return diagnose(data, port)
        check_runtime()
        if not (APP / 'dist/index.html').is_file():
            raise RuntimeError('缺少网页界面文件，请完整解压程序包。')
        try:
            with exclusive_local_start(data):
                if args.action == 'backup':
                    destination = HOME_DIR / 'backups' / ('AgriKnowledge_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.zip')
                    subprocess.run([sys.executable, '-X', 'utf8', '-B', str(APP / 'manage.py'), 'backup', str(destination)], cwd=APP, env=env, check=True)
                    print('备份含私有资料，请妥善保管；模型密钥不包含在备份中。')
                    return 0
                selected, already_running = select_local_port(port)
                env, data, port = local_environment({**env, 'PORT': str(selected)})
                save_open_link(env['PUBLIC_ORIGIN'])
                if already_running:
                    if read_public(env['PUBLIC_ORIGIN']).get('local_test') != (env['AGRI_LOCAL_TEST_MODE']=='1'):raise RuntimeError('正在运行的版本与账号模式不同，请先停止旧服务再启动')
                    print('发现本机已有知识平台服务，打开该服务；未另行启动。其资料以正在运行的版本为准。', flush=True)
                    print('访问地址：' + env['PUBLIC_ORIGIN'] + '/', flush=True)
                    if not args.no_browser:
                        open_platform_browser(env['PUBLIC_ORIGIN'])
                    return 0
                if selected != args.port:
                    print(f'端口 {args.port} 当前不可用，改用空闲端口 {selected}；仍使用原数据目录。', flush=True)
                print('农业智能科学数字知识平台 · Windows 免安装版\n' + BUILD, flush=True)
                print('运行环境和依赖已内置，无需安装或下载。', flush=True)
                if args.account_login:
                    subprocess.run([sys.executable, '-X', 'utf8', '-B', str(APP / 'manage.py'), 'setup-teaching'], cwd=APP, env=env, check=True)
                else:
                    print('本机免登录测试：无需填写账号、姓名或密码，页面将直接进入管理员工作区。', flush=True)
                print(f"\n本地数据：{data}\n访问地址：{env['PUBLIC_ORIGIN']}/\n请保持窗口开启；停止平台请在此窗口按 Ctrl+C。\n", flush=True)
                stop = threading.Event()
                if not args.no_browser:
                    threading.Thread(target=open_when_ready, args=(env['PUBLIC_ORIGIN'], stop), daemon=True).start()
                try:
                    child = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', str(APP / 'run.py')], cwd=APP, env=env)
                    try:
                        return child.wait()
                    except KeyboardInterrupt:
                        # Windows delivers Ctrl+C to the whole console process group.
                        # Keep the data lock until the supervisor has stopped its children.
                        if sys.platform != 'win32':
                            child.send_signal(signal.SIGINT)
                        try:
                            child.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            child.terminate()
                            child.wait(timeout=5)
                        print('平台已停止，数据已保留。')
                        return 0
                finally:
                    stop.set()
        except RuntimeError as error:
            if args.action == 'start' and '已在运行' in str(error):
                for candidate in range(port, min(port + 21, 65536)):
                    url = f'http://127.0.0.1:{candidate}'
                    if existing_platform(url):
                        save_open_link(url)
                        print('已有知识平台服务运行，打开现有服务：' + url, flush=True)
                        if not args.no_browser:
                            open_platform_browser(url)
                        return 0
                raise RuntimeError('此资料目录的平台正在启动或尚未就绪，请保留原启动窗口；未启动第二份服务。') from None
            raise
    except KeyboardInterrupt:
        print('\n平台已停止，数据保留在 data 文件夹。')
        return 0
    except Exception as error:
        print('\n未能完成：' + str(error), file=sys.stderr)
        print('请双击“运行诊断.cmd”，查看 logs 中的诊断记录。', file=sys.stderr)
        logs = HOME_DIR / 'logs'
        try:
            logs.mkdir(exist_ok=True)
            (logs / 'startup-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
