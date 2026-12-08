"""Run API and worker together; report startup failures to the desktop launcher."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import threading

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
from core.db import DATA, init_db
from core.local_access import validate_local_mode


def main():
    validate_local_mode()
    init_db()
    stopping = False
    processes = []
    def request_stop(*args):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    log_dir=ROOT.parent/'logs'
    log_dir.mkdir(exist_ok=True)
    log_file=log_dir/'service.log'
    if log_file.exists() and log_file.stat().st_size>2*1024*1024:log_file.replace(log_dir/'service.previous.log')
    def capture(proc,label):
        with log_file.open('a',encoding='utf-8') as out:
            for line in proc.stdout:
                out.write(label+': '+line);out.flush()
                print(line.rstrip(),flush=True)
    def launch(command,label):
        proc=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        threading.Thread(target=capture,args=(proc,label),daemon=True).start()
        return proc
    python = [sys.executable, '-X', 'utf8', '-B']
    try:
        worker = launch(python + ['-m', 'workers.main'],'worker')
        processes.append(worker)
        (DATA / 'worker.pid').write_text(str(worker.pid), encoding='ascii')
        api = launch(python + ['-m', 'uvicorn', os.getenv('AGRI_API_MODULE', 'apps.api.main:app'),
                                        '--host', os.getenv('HOST', '127.0.0.1'),
                                        '--port', os.getenv('PORT', '8000'), '--no-use-colors', '--no-access-log', '--no-proxy-headers'],'api')
        processes.append(api)
        while not stopping and all(p.poll() is None for p in processes):
            time.sleep(0.2)
        if not stopping:
            print('服务提前停止，请查看上方启动错误。', file=sys.stderr)
            return 1
        return 0
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in processes:
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        (DATA / 'worker.pid').unlink(missing_ok=True)


if __name__ == '__main__':
    raise SystemExit(main())
