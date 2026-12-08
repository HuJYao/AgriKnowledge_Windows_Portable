"""Optional offline Windows narration. Audio is real speech, never a silent stand-in."""
import hashlib,json,os,re,subprocess,sys,wave
from pathlib import Path
from .db import DATA
from . import storage

def segments(scenes):
 result=[]
 for i,s in enumerate(scenes):
  text=re.sub(r'\[S\d+\]','',s.get('narration','')).strip()
  if not text:raise ValueError('每段课件需先填写配音讲稿')
  chunks=re.findall(r'[^。！？；\n]+[。！？；]?|[^。！？；\n]+$',text)
  for line in chunks:
   for n in range(0,len(line),55):
    caption=line[n:n+55].strip()
    if caption:result.append({'scene':i,'text':caption})
 if not result or len(result)>350:raise ValueError('讲稿为空或过长，请拆分单元')
 return result

SCRIPT=r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$plan = Get-Content -Raw -LiteralPath $args[0] -Encoding UTF8 | ConvertFrom-Json
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice = $speaker.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'zh-*' } | Select-Object -First 1
if (!$voice) { throw 'NO_CHINESE_VOICE' }
$speaker.SelectVoice($voice.VoiceInfo.Name)
$speaker.Rate = -1
foreach ($segment in $plan) {
  if (!(Test-Path -LiteralPath $segment.path)) {
    $speaker.SetOutputToWaveFile($segment.path)
    $speaker.Speak([string]$segment.text)
    $speaker.SetOutputToNull()
  }
}
$speaker.Dispose()
'''

def create(p):
 if sys.platform!='win32':raise ValueError('自动配音使用Windows中文语音；此环境不可用。原课件和讲稿已保留，可继续上传自己的视频或录屏。')
 chunks=segments(p['scenes']);digest=hashlib.sha256(json.dumps(chunks,ensure_ascii=False).encode()).hexdigest()
 folder=DATA/'narration-cache'/digest;folder.mkdir(parents=True,exist_ok=True)
 plan=[{**x,'path':str(folder/f'{i:03}.wav')} for i,x in enumerate(chunks)]
 manifest=folder/'plan.json';manifest.write_text(json.dumps(plan,ensure_ascii=False),encoding='utf-8-sig')
 script=folder/'speak.ps1';script.write_text(SCRIPT,encoding='utf-8-sig')
 powershell=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
 try:
  proc=subprocess.run([str(powershell),'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),str(manifest)],capture_output=True,timeout=240,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 except subprocess.TimeoutExpired:raise ValueError('本机配音超时；已经完成的片段已缓存，可以重试。')
 if proc.returncode:
  detail=proc.stderr.decode('utf-8',errors='ignore')
  if 'NO_CHINESE_VOICE' in detail:raise ValueError('Windows未检测到可用中文语音，请在系统语言设置安装中文语音；也可使用已有配音视频。')
  raise ValueError('Windows配音未完成，请检查系统语音组件。课程与已有讲稿保持不变。')
 timeline=0;out=[]
 for i,x in enumerate(chunks):
  path=folder/f'{i:03}.wav'
  try:
   with wave.open(str(path)) as wav:duration=wav.getnframes()/wav.getframerate()
  except (OSError,wave.Error):path.unlink(missing_ok=True);raise ValueError('配音文件不完整，请重试缺失片段')
  if duration<=0:raise ValueError('配音文件为空，未生成替代音频')
  raw=path.read_bytes();key=f'narration/{digest}/{i:03}.wav';storage.put(key,raw)
  out.append({**x,'key':key,'start':timeline,'duration':duration});timeline+=duration
 return {'segments':out,'duration':timeline,'scenes':p['scenes'],'course_id':p['course_id'],'lesson_id':p['lesson_id'],'lesson_index':p['lesson_index'],'input_hash':p['input_hash'],'notice':'本机中文语音配音；字幕按每段实际音频时长定位，需教师试听校对术语。'}
