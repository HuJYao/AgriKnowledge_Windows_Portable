import sys,json
try:
 import resource
 resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024));resource.setrlimit(resource.RLIMIT_CPU,(30,30))
except ImportError:pass
from core.storage import extract
try:
 raw=sys.stdin.buffer.read(50*1024*1024+1)
 if len(raw)>50*1024*1024:raise ValueError('文件超过50MB')
 print(json.dumps({'chunks':extract(sys.argv[1],raw)},ensure_ascii=False))
except Exception as e:
 print(json.dumps({'error':str(e)[:200] if isinstance(e,ValueError) else '文件格式不兼容或已损坏'},ensure_ascii=False));sys.exit(1)
