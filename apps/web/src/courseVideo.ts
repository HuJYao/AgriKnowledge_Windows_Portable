type O=Record<string,any>;
function lines(ctx:CanvasRenderingContext2D,text:string,width:number){const out:string[]=[];for(const para of text.split('\n')){let row='';for(const c of para){if(ctx.measureText(row+c).width>width){out.push(row);row=c}else row+=c}out.push(row)}return out}
function paint(canvas:HTMLCanvasElement,scene:O,caption:string,index:number,total:number,ratio:number){
 const c=canvas.getContext('2d')!;c.fillStyle='#102c49';c.fillRect(0,0,1280,720);c.fillStyle='#4dd2af';c.fillRect(64,58,52,5);c.font='600 20px "Microsoft YaHei",sans-serif';c.fillStyle='#c3d9eb';c.fillText('AgriKnowledge  ·  农业智能科学',64,101);c.fillText(`${index+1} / ${total}`,1120,101);
 c.font='700 42px "Microsoft YaHei",sans-serif';c.fillStyle='#ffffff';const title=lines(c,scene.title,1120);if(title.length>2)throw Error('分镜标题过长，请缩短标题后重新生成配音。未裁切您的内容。');title.forEach((x,i)=>c.fillText(x,64,176+i*52));
 c.font='30px "Microsoft YaHei",sans-serif';c.fillStyle='#dce9f4';let rows=lines(c,scene.body,1110);const start=title.length>1?290:250;let font=30;while(rows.length*font*1.4>530-start&&font>24){font-=1;c.font=font+'px "Microsoft YaHei",sans-serif';rows=lines(c,scene.body,1110)}if(rows.length*font*1.4>530-start)throw Error('分镜“'+scene.title+'”画面要点过多，请拆成两页或移入讲稿，确保展示文字清晰。');rows.forEach((x,i)=>c.fillText(x,72,start+i*font*1.4));
 c.fillStyle='#061d30';c.fillRect(40,570,1200,104);c.font='28px "Microsoft YaHei",sans-serif';c.fillStyle='#fff';const sub=lines(c,caption,1120);sub.slice(0,2).forEach((x,i)=>c.fillText(x,80,610+i*38));c.fillStyle='#284960';c.fillRect(40,688,1200,5);c.fillStyle='#4dd2af';c.fillRect(40,688,1200*Math.min(1,ratio),5);
}
export async function renderCourseVideo(job:O,progress:(s:string)=>void,signal:AbortSignal){
 const {Output,BufferTarget,Mp4OutputFormat,WebMOutputFormat,CanvasSource,AudioBufferSource,canEncodeAudio,canEncodeVideo}=await import('mediabunny');
 const audioOK=await canEncodeAudio('aac',{sampleRate:48000,numberOfChannels:1});const videoOK=await canEncodeVideo('avc',{width:1280,height:720});const mp4=audioOK&&videoOK;
 if(!mp4&&(!(await canEncodeAudio('opus',{sampleRate:48000,numberOfChannels:1}))||!(await canEncodeVideo('vp9',{width:1280,height:720}))))throw Error('当前浏览器缺少视频编码能力，请使用较新的Edge或Chrome。配音和课程保持保存。');
 const output=new Output({format:mp4?new Mp4OutputFormat({fastStart:'in-memory'}):new WebMOutputFormat(),target:new BufferTarget()});
 const canvas=document.createElement('canvas');canvas.width=1280;canvas.height=720;
 const video=new CanvasSource(canvas,{codec:mp4?'avc':'vp9',bitrate:900000});const audio=new AudioBufferSource({codec:mp4?'aac':'opus',bitrate:96000});
 output.addVideoTrack(video);output.addAudioTrack(audio);const context=new AudioContext({sampleRate:48000});let at=0;const subtitles:O[]=[];
 try{await output.start();for(let i=0;i<job.result.segments.length;i++){
   if(signal.aborted)throw Error('已停止合成。配音片段已保留，可再次合成。');progress(`正在合成${mp4?'MP4':'WebM'} · 片段 ${i+1}/${job.result.segments.length}`);
   const response=await fetch('/api/studio/narrations/'+job.id+'/'+i+'/file',{credentials:'same-origin',signal});if(!response.ok)throw Error('配音片段读取失败，未保存不完整视频。');
   const buffer=await context.decodeAudioData(await response.arrayBuffer());const chunk=job.result.segments[i];const duration=buffer.duration;const scene=job.result.scenes[chunk.scene];subtitles.push({text:chunk.text,start:at,end:at+duration});
   await audio.add(buffer);
   for(let t=0;t<duration;t+=2){if(signal.aborted)throw Error('已停止合成。配音仍可复用。');paint(canvas,scene,chunk.text,chunk.scene,job.result.scenes.length,(i+t/duration)/job.result.segments.length);await video.add(at+t,Math.min(2,duration-t));}
   at+=duration;await new Promise(r=>setTimeout(r,0));
  }
  video.close();audio.close();await output.finalize();const data=output.target.buffer;if(!data)throw Error('视频封装未完成');
  const stamp=(t:number)=>{const m=Math.round(t*1000);return [Math.floor(m/3600000),Math.floor(m/60000)%60,Math.floor(m/1000)%60].map(x=>String(x).padStart(2,'0')).join(':')+','+String(m%1000).padStart(3,'0')};
  const srt=subtitles.map((s,i)=>`${i+1}\n${stamp(s.start)} --> ${stamp(s.end)}\n${s.text}\n`).join('\n');
  return {file:new File([data],mp4?'AI微课_配音字幕.mp4':'AI微课_配音字幕.webm',{type:mp4?'video/mp4':'video/webm'}),srt:new Blob([srt],{type:'text/plain;charset=utf-8'}),duration:at,format:mp4?'MP4':'WebM'};
 }catch(e){await output.cancel().catch(()=>{});throw e}finally{await context.close()}
}
