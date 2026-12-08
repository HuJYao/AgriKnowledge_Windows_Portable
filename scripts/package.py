from pathlib import Path
import zipfile,hashlib,json
root=Path(__file__).resolve().parents[1];out=root.parent/'AgriKnowledge_Platform_MVP_0_1.zip';skip={'node_modules','.venv','data','__pycache__','.pytest_cache','.git'};manifest={}
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
 for p in sorted(root.rglob('*')):
  rel=p.relative_to(root)
  if not p.is_file() or any(x in skip or x.startswith('.preview-') for x in rel.parts) or p.suffix=='.pyc' or p.name=='.env':continue
  raw=p.read_bytes();z.writestr(str(Path(root.name)/rel),raw);manifest[str(rel)]=hashlib.sha256(raw).hexdigest()
 z.writestr(root.name+'/FILE_MANIFEST.json',json.dumps(manifest,indent=2,ensure_ascii=False))
print(out,'files=',len(manifest),'bytes=',out.stat().st_size)
