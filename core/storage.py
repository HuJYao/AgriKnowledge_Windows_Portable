import os,io,zipfile
from pathlib import Path
from .db import DATA
BACKEND=os.getenv('STORAGE_BACKEND','local')
def client():
 from qcloud_cos import CosConfig,CosS3Client
 return CosS3Client(CosConfig(Region=os.environ['COS_REGION'],SecretId=os.environ['COS_SECRET_ID'],SecretKey=os.environ['COS_SECRET_KEY'],Token=os.getenv('COS_SESSION_TOKEN'),Scheme='https'))
def local_path(key):
 base=(DATA/'objects').resolve();p=(base/key).resolve()
 if not p.is_relative_to(base):raise ValueError('Invalid storage key')
 return p
def put(key,data):
 if BACKEND=='cos':client().put_object(Bucket=os.environ['COS_BUCKET'],Key='agri-knowledge/'+key,Body=data,EnableMD5=True)
 else:p=local_path(key);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
def get(key):
 if BACKEND=='cos':return client().get_object(Bucket=os.environ['COS_BUCKET'],Key='agri-knowledge/'+key)['Body'].get_raw_stream().read()
 return local_path(key).read_bytes()
def probe():
 if BACKEND=='cos':client().head_bucket(Bucket=os.environ['COS_BUCKET']);return '桶可达；尚未验证写入'
 p=DATA/'objects';p.mkdir(exist_ok=True);f=p/'.probe';f.write_text('ok');f.unlink();return '本地读写通过'
def extract(filename,data):
 suffix=Path(filename).suffix.lower()
 if suffix=='.pdf':
  from pypdf import PdfReader
  pdf=PdfReader(io.BytesIO(data))
  if len(pdf.pages)>150:raise ValueError('PDF超过150页，请按章节拆分')
  pages=[(f'第{i+1}页',p.extract_text() or '') for i,p in enumerate(pdf.pages)]
 elif suffix=='.pptx':
  from .teaching_media import checked_zip,slide_paths,xml,A
  with checked_zip(data) as z:
   paths=slide_paths(z)
   if len(paths)>150:raise ValueError('PPT超过150页，请拆分')
   pages=[(f'第{i+1}页','\n'.join(t.text or '' for t in xml(z.read(n)).iter('{'+A+'}t'))) for i,n in enumerate(paths)]
 elif suffix=='.docx':
  with zipfile.ZipFile(io.BytesIO(data)) as z:
   if sum(x.file_size for x in z.infolist())>30*1024*1024:raise ValueError('解压后超过30MB限制')
  from docx import Document
  d=Document(io.BytesIO(data));pages=[(f'段落{i+1}',p.text) for i,p in enumerate(d.paragraphs)]
  for i,t in enumerate(d.tables):pages.extend((f'表{i+1}行{j+1}',' | '.join(c.text for c in r.cells)) for j,r in enumerate(t.rows))
 else:pages=[('文本段',data.decode('utf-8-sig'))]
 if sum(len(t) for _,t in pages)>500000:raise ValueError('正文超过50万字，请拆分')
 chunks=[(f'{a} · 片段{i//900+1}',t[i:i+900]) for a,t in pages for i in range(0,len(t),900) if t[i:i+900].strip()]
 if not chunks:raise ValueError('未提取文字，扫描件请先OCR')
 return chunks
