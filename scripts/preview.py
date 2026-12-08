"""Isolated synthetic preview. Never the production entry point."""
import os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
data=root/'.preview-data';data.mkdir(exist_ok=True)
marker=data/'synthetic-only'
if not marker.exists() and any(data.iterdir()):raise SystemExit('Preview requires a fresh isolated directory')
marker.write_text('Synthetic demo only')
port=sys.argv[sys.argv.index('--port')+1] if '--port' in sys.argv else '4173'
os.environ.update(AGRI_DATA_DIR=str(data),DATABASE_URL='sqlite:///'+str(data/'platform.db'),STORAGE_BACKEND='local',HOST='0.0.0.0',PORT=port,AGRI_API_MODULE='scripts.preview_server:app',COOKIE_SECURE='0',PUBLIC_ORIGIN='')
os.environ['PYTHONPATH']=str(root/'.preview-deps')+os.pathsep+str(root)
os.execv(sys.executable,[sys.executable,str(root/'run.py')])
