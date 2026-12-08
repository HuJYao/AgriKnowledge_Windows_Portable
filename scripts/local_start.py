"""Local-only launcher. Cloud deployments use run.py with explicit configuration."""
import argparse
from contextlib import contextmanager
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'requirements-local-lock.txt'


def local_environment(source):
    env = dict(source)
    data = Path(env.get('AGRI_DATA_DIR') or ROOT / 'data').expanduser().resolve()
    try:
        port = int(env.get('PORT', '8000'))
    except ValueError:
        raise ValueError('PORT 必须是 1024—65535 之间的整数') from None
    if not 1024 <= port <= 65535:
        raise ValueError('PORT 必须是 1024—65535 之间的整数')
    env.update(AGRI_DATA_DIR=str(data), DATABASE_URL='sqlite:///' + data.as_posix() + '/platform.db',
               STORAGE_BACKEND='local', HOST='127.0.0.1', PORT=str(port), COOKIE_SECURE='0',
               PUBLIC_ORIGIN=f'http://127.0.0.1:{port}', AGRI_API_MODULE='apps.api.main:app',
               PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    return env, data, port


def missing_dependencies():
    missing = []
    for raw in LOCK.read_text(encoding='utf-8').splitlines():
        raw = raw.strip()
        if not raw or raw.startswith('#'):
            continue
        if ';' in raw:
            raw, marker = raw.split(';', 1)
            if marker.strip() != 'sys_platform == "win32"':
                raise ValueError('依赖清单含未知平台条件，请联系维护人员')
            if sys.platform != 'win32':
                continue
        name, expected = (s.strip() for s in raw.split('==', 1))
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            actual = None
        if actual != expected:
            missing.append(name)
    return missing


def port_available(port):
    try:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                return False
        with socket.socket() as sock:
            # Match the server's restart semantics; TIME_WAIT is not a live listener.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
    except OSError:
        return False
    return True


@contextmanager
def exclusive_local_start(data):
    data.mkdir(parents=True, exist_ok=True)
    with (data / '.local-start.lock').open('a+b') as handle:
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if sys.platform == 'win32':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError('此数据目录的平台已在运行，请使用已打开的窗口。') from None
        try:
            yield
        finally:
            handle.seek(0)
            if sys.platform == 'win32':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_UN)


def install_dependencies():
    marker = Path(sys.prefix) / '.agri-local-dependencies'
    fingerprint = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    current = marker.read_text().strip() if marker.exists() else ''
    if current == fingerprint and not missing_dependencies():
        print('运行依赖已就绪，直接启动。', flush=True)
        return
    print('首次启动或依赖有变化，正在安装本地版依赖（需要联网）……', flush=True)
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                    '-r', str(LOCK)], cwd=ROOT, check=True)
    missing = missing_dependencies()
    if missing:
        raise RuntimeError('依赖未完整安装：' + ', '.join(missing))
    marker.write_text(fingerprint, encoding='ascii')


def open_platform_browser(url):
    """Browser failure must never be reported as server failure or re-polled."""
    try:
        if sys.platform == 'win32':
            os.startfile(url + '/')
            return True
        if webbrowser.open(url + '/'):
            return True
    except (OSError, webbrowser.Error):
        pass
    print('平台服务可用，但未能自动打开浏览器。请复制地址到 Edge：' + url + '/', flush=True)
    return False


def open_when_ready(url, stop):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 45
    last_error = '等待服务响应'
    while not stop.is_set() and time.monotonic() < deadline:
        try:
            with opener.open(url + '/readyz', timeout=2) as response:
                status = json.load(response)
            if status.get('ok') and status.get('database_live_checked'):
                if not stop.is_set():
                    print('平台已启动，数据库检查通过。访问地址：' + url + '/', flush=True)
                    open_platform_browser(url)
                return
            last_error = '数据库尚未就绪'
        except (OSError, ValueError) as error:
            last_error = str(error)
        stop.wait(0.5)
    if not stop.is_set():
        print('45秒内未确认服务就绪：' + last_error + '。请保留本窗口查看错误。地址：' + url, flush=True)


def main():
    parser = argparse.ArgumentParser(description='农业智能科学数字知识平台 · 本地启动')
    parser.add_argument('--check', action='store_true', help='只检查版本、依赖与端口，不写入或启动服务')
    parser.add_argument('--no-browser', action='store_true', help='不自动打开浏览器')
    args = parser.parse_args()
    try:
        if sys.version_info[:2] != (3, 12):
            raise RuntimeError('本版使用 Python 3.12，请安装对应版本；不自动删除已有环境或数据。')
        if sys.prefix == sys.base_prefix:
            raise RuntimeError('请通过启动脚本运行，以使用独立虚拟环境。')
        env, data, port = local_environment(os.environ)
        if not (ROOT / 'dist' / 'index.html').is_file():
            raise RuntimeError('缺少界面文件。请完整解压程序包，不要只复制启动脚本。')
        if args.check:
            missing = missing_dependencies()
            free = port_available(port)
            print(json.dumps({'python': sys.version.split()[0], 'data_dir': str(data),
                              'url': env['PUBLIC_ORIGIN'], 'storage': 'local',
                              'missing_dependencies': missing, 'port_available': free}, ensure_ascii=False))
            return 0 if not missing and free else 1
        with exclusive_local_start(data):
            if not port_available(port):
                raise RuntimeError(f'端口 {port} 已被占用。请关闭重复启动窗口，或设置另一个 PORT；未启动第二个服务。')
            install_dependencies()
            subprocess.run([sys.executable, 'manage.py', 'init'], cwd=ROOT, env=env, check=True)
            print(f"\n本地数据：{data}\n访问地址：{env['PUBLIC_ORIGIN']}/\n请保持本窗口开启，按 Ctrl+C 可停止。\n", flush=True)
            stop = threading.Event()
            if not args.no_browser:
                threading.Thread(target=open_when_ready, args=(env['PUBLIC_ORIGIN'], stop), daemon=True).start()
            try:
                return subprocess.call([sys.executable, 'run.py'], cwd=ROOT, env=env)
            finally:
                stop.set()
    except KeyboardInterrupt:
        print('\n平台已停止。数据保留在原目录。')
        return 0
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print('启动未完成：' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
