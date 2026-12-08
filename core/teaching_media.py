"""Offline, bounded Office reading and copy editing. Never executes document content."""
import base64,io,json,re,posixpath,zipfile,copy
from pathlib import Path
from lxml import etree as E
A='http://schemas.openxmlformats.org/drawingml/2006/main';P='http://schemas.openxmlformats.org/presentationml/2006/main';R='http://schemas.openxmlformats.org/officeDocument/2006/relationships';W='http://schemas.openxmlformats.org/wordprocessingml/2006/main';REL='http://schemas.openxmlformats.org/package/2006/relationships';CT='http://schemas.openxmlformats.org/package/2006/content-types'
NS={'a':A,'p':P,'r':R,'w':W}
for prefix,ns in NS.items():E.register_namespace(prefix,ns)
def xml(b):
 if b'<!DOCTYPE' in b.upper() or b'<!ENTITY' in b.upper():raise ValueError('不支持外部实体或XML声明')
 try:return E.fromstring(b,E.XMLParser(resolve_entities=False,no_network=True))
 except E.XMLSyntaxError:raise ValueError('XML格式无效')
def checked_zip(raw):
 z=zipfile.ZipFile(io.BytesIO(raw));infos=z.infolist()
 if len(infos)>10000 or sum(x.file_size for x in infos)>100*1024*1024:raise ValueError('文档展开过大，请拆分为较小文件')
 if any(x.flag_bits&1 for x in infos):raise ValueError('请先解除文档密码')
 return z
def relationships(z,path):
 n=posixpath.join(posixpath.dirname(path),'_rels',posixpath.basename(path)+'.rels')
 if n not in z.namelist():return {}
 out={}
 for x in xml(z.read(n)):
  if x.get('TargetMode')=='External':continue
  target=posixpath.normpath(posixpath.join(posixpath.dirname(path),x.get('Target','')))
  if not target.startswith('../') and not target.startswith('/'):out[x.get('Id')]=target
 return out
def image_uri(z,path):
 if not path or path not in z.namelist():return ''
 ext=Path(path).suffix.lower();mime={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}.get(ext)
 if not mime or z.getinfo(path).file_size>5*1024*1024:return ''
 return 'data:'+mime+';base64,'+base64.b64encode(z.read(path)).decode()
def slide_paths(z):
 if 'ppt/presentation.xml' in z.namelist():
  rel=relationships(z,'ppt/presentation.xml');paths=[rel.get(x.get('{'+R+'}id'),'') for x in xml(z.read('ppt/presentation.xml')).findall('p:sldIdLst/p:sldId',NS)]
  if paths:return paths
 return sorted([n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)],key=lambda n:int(re.search(r'slide(\d+)',n)[1]))
def read_office(name,raw):
 ext=Path(name).suffix.lower();out={'kind':'document','pages':[],'fields':[],'notice':''}
 if ext in ('.txt','.md','.csv'):
  text=raw.decode('utf-8-sig')
  if len(text)>500000:raise ValueError('文字超过50万，请拆分')
  out.update(fields=[{'id':'text','text':text}],pages=[{'text':text}],editable=True);return out
 if ext not in ('.pptx','.docx'):raise ValueError('此格式请下载打开，或另存为PDF、PPTX、DOCX后上传')
 with checked_zip(raw) as z:
  if ext=='.pptx':
   paths=slide_paths(z)
   if len(paths)>150:raise ValueError('在线阅读最多150页，请按章节拆分')
   size=xml(z.read('ppt/presentation.xml')).find('p:sldSz',NS) if 'ppt/presentation.xml' in z.namelist() else None
   width=int(size.get('cx',12192000)) if size is not None else 12192000;height=int(size.get('cy',6858000)) if size is not None else 6858000
   if width<=0 or height<=0:raise ValueError('幻灯片尺寸无效')
   out.update(kind='slides',width=width,height=height,editable=True,notice='图文阅读：保留常见文字、图片和位置；复杂图表、组合形状、母版、公式与动画可能不完整。需精确展示时另传PDF。修改文字会另存副本，原文件保留。')
   for pn,path in enumerate(paths):
    root=xml(z.read(path));rels=relationships(z,path);nodes=list(root.iter('{'+A+'}t'));ids={id(t):i for i,t in enumerate(nodes)};items=[]
    for i,t in enumerate(nodes):out['fields'].append({'id':path+'#'+str(i),'text':t.text or '', 'page':pn+1})
    for shape in root.findall('p:cSld/p:spTree/*',NS):
     box=shape.find('.//a:xfrm',NS);off=box.find('a:off',NS) if box is not None else None;extent=box.find('a:ext',NS) if box is not None else None
     x=int(off.get('x',0)) if off is not None else width*.06;y=int(off.get('y',0)) if off is not None else height*(.08+.14*len(items));cx=int(extent.get('cx',width*.88)) if extent is not None else width*.88;cy=int(extent.get('cy',height*.12)) if extent is not None else height*.12
     common={'x':100*x/width,'y':100*y/height,'w':100*cx/width,'h':100*cy/height}
     txt=list(shape.iter('{'+A+'}t'));blip=shape.find('.//a:blip',NS)
     if blip is not None:
      src=image_uri(z,rels.get(blip.get('{'+R+'}embed','')))
      if src:items.append({**common,'type':'image','src':src})
     if txt:
      paragraphs=shape.findall('.//a:p',NS);content='\n'.join(''.join(t.text or '' for t in p.iter('{'+A+'}t')) for p in paragraphs)
      if not content:content='\n'.join(t.text or '' for t in txt)
      rp=shape.find('.//a:rPr',NS);color=shape.find('.//a:rPr/a:solidFill/a:srgbClr',NS);size_pt=int(rp.get('sz','2400'))/100 if rp is not None else 24
      items.append({**common,'type':'text','text':content,'font':max(10,min(72,size_pt)),'color':'#'+color.get('val') if color is not None and re.fullmatch('[0-9a-fA-F]{6}',color.get('val','')) else '#172c43'})
    out['pages'].append({'items':items,'text':'\n'.join(t.text or '' for t in nodes)})
  else:
   root=xml(z.read('word/document.xml'));rels=relationships(z,'word/document.xml');nodes=list(root.iter('{'+W+'}t'))
   if len(nodes)>5000:raise ValueError('文档段落过多，请拆分')
   out['fields']=[{'id':'word/document.xml#'+str(i),'text':t.text or ''} for i,t in enumerate(nodes)]
   blocks=[]
   for child in root.find('w:body',NS):
    if child.tag=='{'+W+'}tbl':blocks.append({'table':[[''.join(t.text or '' for t in cell.iter('{'+W+'}t')) for cell in row.findall('w:tc',NS)] for row in child.findall('w:tr',NS)]})
    else:
     text=''.join(t.text or '' for t in child.iter('{'+W+'}t'))
     if text:blocks.append({'text':text})
     for blip in child.findall('.//a:blip',NS):
      src=image_uri(z,rels.get(blip.get('{'+R+'}embed','')))
      if src:blocks.append({'image':src})
   out.update(pages=[{'blocks':blocks}],editable=True,notice='文档阅读：展示正文、表格及常见图片，页眉页脚和复杂排版请查看原件或PDF。修改文字另存副本；修改的文字段可能重新排版。')
 if len(json.dumps(out))>20*1024*1024:raise ValueError('预览内容过大，请拆分文件或使用PDF')
 return out

def edit_copy(name,raw,changes):
 preview=read_office(name,raw);allowed={v['id'] for v in preview['fields']}
 if len(changes)>5000 or sum(len(v) for v in changes.values())>500000 or not set(changes)<=allowed:raise ValueError('修改字段无效或内容过长')
 if Path(name).suffix.lower() in ('.txt','.md','.csv'):return changes.get('text',raw.decode('utf-8-sig')).encode('utf-8')
 with checked_zip(raw) as z:
  patches={}
  for key,value in changes.items():
   path,n=key.rsplit('#',1)
   if path not in patches:patches[path]=xml(z.read(path))
   tag=A if name.lower().endswith('.pptx') else W;node=list(patches[path].iter('{'+tag+'}t'))[int(n)];node.text=value;node.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
  buf=io.BytesIO()
  with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as out:
   for info in z.infolist():out.writestr(info.filename,E.tostring(patches[info.filename],encoding='utf-8',xml_declaration=True) if info.filename in patches else z.read(info.filename))
  return buf.getvalue()

def png_jpeg(data):
 if not data:return None
 m=re.fullmatch(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/=\s]+)',data)
 if not m:raise ValueError('仅支持PNG/JPEG图片')
 raw=base64.b64decode(m[2],validate=True)
 if len(raw)>5*1024*1024 or not (raw.startswith(b'\x89PNG\r\n\x1a\n') or raw.startswith(b'\xff\xd8\xff')):raise ValueError('图片格式无效或超过5MB')
 return (raw,'png' if m[1]=='png' else 'jpg')

def make_doc(title,body,image=''):
 from docx import Document
 from docx.shared import Inches
 d=Document();d.add_heading(title,0)
 for p in body.split('\n'):d.add_paragraph(p)
 picture=png_jpeg(image)
 if picture:d.add_picture(io.BytesIO(picture[0]),width=Inches(5.7))
 b=io.BytesIO();d.save(b);return b.getvalue()
def make_ppt(slides):
 template=Path(__file__).parent/'templates/blank.pptx'
 with zipfile.ZipFile(template) as z:files={n:z.read(n) for n in z.namelist()}
 prs=xml(files['ppt/presentation.xml']);lst=prs.find('p:sldIdLst',NS);lst.clear();rels=xml(files['ppt/_rels/presentation.xml.rels']);ct=xml(files['[Content_Types].xml'])
 for x in list(rels):
  if x.get('Type','').endswith('/slide'):rels.remove(x)
 for x in list(ct):
  if x.get('PartName','').startswith('/ppt/slides/slide'):ct.remove(x)
 for n in list(files):
  if n.startswith('ppt/slides/'):del files[n]
 def sub(parent,ns,tag,attrs={}):return E.SubElement(parent,'{'+ns+'}'+tag,{k:str(v) for k,v in attrs.items()})
 def tx(tree,sid,text,x,y,w,h,size,color):
  s=sub(tree,P,'sp');nv=sub(s,P,'nvSpPr');sub(nv,P,'cNvPr',{'id':sid,'name':'Text '+str(sid)});sub(nv,P,'cNvSpPr',{'txBox':1});sub(nv,P,'nvPr');sp=sub(s,P,'spPr');xf=sub(sp,A,'xfrm');sub(xf,A,'off',{'x':x,'y':y});sub(xf,A,'ext',{'cx':w,'cy':h});g=sub(sp,A,'prstGeom',{'prst':'rect'});sub(g,A,'avLst');sub(sp,A,'noFill');body=sub(s,P,'txBody');sub(body,A,'bodyPr',{'wrap':'square'});sub(body,A,'lstStyle')
  for line in text.split('\n'):
   p=sub(body,A,'p');r=sub(p,A,'r');pr=sub(r,A,'rPr',{'lang':'zh-CN','sz':size*100});sub(sub(pr,A,'solidFill'),A,'srgbClr',{'val':color});sub(pr,A,'latin',{'typeface':'Microsoft YaHei'});sub(pr,A,'ea',{'typeface':'Microsoft YaHei'});sub(r,A,'t').text=line
 for i,slide in enumerate(slides,1):
  rid='slide'+str(i);sub(lst,P,'sldId',{'id':255+i,'{'+R+'}id':rid});sub(rels,REL,'Relationship',{'Id':rid,'Type':R+'/slide','Target':f'slides/slide{i}.xml'});sub(ct,CT,'Override',{'PartName':f'/ppt/slides/slide{i}.xml','ContentType':'application/vnd.openxmlformats-officedocument.presentationml.slide+xml'})
  root=E.Element('{'+P+'}sld');cs=sub(root,P,'cSld');tree=sub(cs,P,'spTree');nv=sub(tree,P,'nvGrpSpPr');sub(nv,P,'cNvPr',{'id':1,'name':''});sub(nv,P,'cNvGrpSpPr');sub(nv,P,'nvPr');grp=sub(tree,P,'grpSpPr');x=sub(grp,A,'xfrm')
  for tag,attrs in [('off',{'x':0,'y':0}),('ext',{'cx':0,'cy':0}),('chOff',{'x':0,'y':0}),('chExt',{'cx':0,'cy':0})]:sub(x,A,tag,attrs)
  picture=png_jpeg(slide.get('image',''));tx(tree,2,slide['title'],600000,400000,10900000,1000000,32,'174A7E');tx(tree,3,slide['body'],650000,1600000,6400000 if picture else 10800000,4600000,22,'223B53')
  sr=E.Element('{'+REL+'}Relationships');sub(sr,REL,'Relationship',{'Id':'rId1','Type':R+'/slideLayout','Target':'../slideLayouts/slideLayout7.xml'})
  if picture:
   raw,ext=picture
   from docx.image.image import Image
   img=Image.from_blob(raw);scale=min(3900000/img.px_width,3900000/img.px_height);iw=round(img.px_width*scale);ih=round(img.px_height*scale)
   path=f'ppt/media/studio{i}.{ext}';files[path]=raw;sub(sr,REL,'Relationship',{'Id':'image1','Type':R+'/image','Target':f'../media/studio{i}.{ext}'})
   if not any(x.get('Extension')==ext for x in ct):sub(ct,CT,'Default',{'Extension':ext,'ContentType':'image/'+('jpeg' if ext=='jpg' else ext)})
   pic=sub(tree,P,'pic');np=sub(pic,P,'nvPicPr');sub(np,P,'cNvPr',{'id':4,'name':'课程图片'});sub(np,P,'cNvPicPr');sub(np,P,'nvPr');bf=sub(pic,P,'blipFill');sub(bf,A,'blip',{'{'+R+'}embed':'image1'});sub(sub(bf,A,'stretch'),A,'fillRect');pp=sub(pic,P,'spPr');xf=sub(pp,A,'xfrm');sub(xf,A,'off',{'x':7450000+(3900000-iw)//2,'y':1700000+(3900000-ih)//2});sub(xf,A,'ext',{'cx':iw,'cy':ih});sub(sub(pp,A,'prstGeom',{'prst':'rect'}),A,'avLst')
  sub(sub(root,P,'clrMapOvr'),A,'masterClrMapping');files[f'ppt/slides/slide{i}.xml']=E.tostring(root,encoding='utf-8',xml_declaration=True);files[f'ppt/slides/_rels/slide{i}.xml.rels']=E.tostring(sr,encoding='utf-8',xml_declaration=True)
 files['ppt/presentation.xml']=E.tostring(prs,encoding='utf-8',xml_declaration=True);files['ppt/_rels/presentation.xml.rels']=E.tostring(rels,encoding='utf-8',xml_declaration=True);files['[Content_Types].xml']=E.tostring(ct,encoding='utf-8',xml_declaration=True)
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
  for n,v in files.items():z.writestr(n,v)
 return b.getvalue()
