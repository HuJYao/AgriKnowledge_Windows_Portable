import {CharacterCount} from './CharacterCount';
import React,{useLayoutEffect,useRef,useState} from 'react';
import{CourseMedia}from'./CourseMedia';
type O=Record<string,any>;
export type CourseEditorCloseState={busy:boolean;needsConfirmation:boolean};
function hasDraftInput(draft:O,initial:O){
 return Boolean(draft.title?.trim()||draft.summary?.trim()||
  draft.audience!==initial.audience||draft.capacity!==initial.capacity||
  draft.lessons.some((unit:O)=>['title','content','question'].some(key=>unit[key]?.trim())));
}
export function CourseEditor({initial,id,ownerId,api,onSaved,onPublish,closeState}:{initial:O,id:string,ownerId:string,api:any,onSaved:()=>void,closeState:React.RefObject<CourseEditorCloseState|null>,onPublish?:(cid:string)=>Promise<void>}){
 const draftKey=(courseId:string)=>'agri:course-edit:'+ownerId+':'+(courseId||'new:'+initial.audience);
 const[v,setV]=useState<O>(()=>{
  try{
   const stored=JSON.parse(localStorage.getItem(draftKey(id))||'null');
   if(stored?.lessons?.length>=initial.lessons.length&&initial.lessons.every((unit:O,i:number)=>unit.id===stored.lessons[i]?.id)&&(id||hasDraftInput(stored,initial)))return stored;
  }catch{}
  return structuredClone(initial);
 }),[cid,setCid]=useState(id),[msg,setMsg]=useState(''),[busy,setBusy]=useState(false),[epoch,setEpoch]=useState(0),[mediaBlocked,setMediaBlocked]=useState(false),[active,setActive]=useState(0),[step,setStep]=useState(id?1:0),[preview,setPreview]=useState(false);const activity=useRef(new Set<number>());const current=useRef(id),savedUnitCount=useRef(id?initial.lessons.length:0),pending=useRef<Promise<string>|null>(null);
 const canSave=Boolean(cid)||hasDraftInput(v,initial);
 useLayoutEffect(()=>{
  closeState.current={busy,needsConfirmation:canSave||mediaBlocked};
  return()=>{closeState.current=null};
 },[busy,canSave,closeState,mediaBlocked]);
 function updateDraft(next:O){
  setV(next);
  try{
   const key=draftKey(current.current);
   if(current.current||hasDraftInput(next,initial))localStorage.setItem(key,JSON.stringify(next));
   else localStorage.removeItem(key);
  }
  catch{setMsg('本机暂存失败，请点击「保存课程内容」。')}
 }
 async function save(forUpload=false):Promise<string>{if(pending.current)return pending.current;if(!forUpload&&!canSave)throw Error('请先填写课程内容或上传课件。');setBusy(true);pending.current=(async()=>{const data={...v,title:v.title.trim()||'未命名课程',lessons:v.lessons.map((l:O,i:number)=>({...l,title:l.title.trim()||'单元 '+(i+1)}))};const r=await api(current.current?'/courses/'+current.current:'/courses',current.current?'PUT':'POST',data);try{localStorage.removeItem(draftKey(current.current))}catch{}current.current=r.id;savedUnitCount.current=r.lessons.length;setCid(r.id);setV(r);setMsg('草稿已保存；附件上传成功后立即保存。发布前请完善标题、简介与学习思考。');onSaved();return r.id})();try{return await pending.current}finally{pending.current=null;setBusy(false)}}
 async function removeUnit(i:number){
  if(busy||mediaBlocked||v.lessons.length<=1)return;
  const saved=i<savedUnitCount.current;
  const title=v.lessons[i].title.trim()||('学习单元 '+(i+1));
  if(!confirm('删除「'+title+'」？'+(saved?'该单元将从课程草稿移除，关联的附件也将移除。':'')))return;
  const mustSave=saved&&savedUnitCount.current===1;
  const nextActive=active>i?active-1:Math.min(active,v.lessons.length-2);
  try{
   if(saved){
    const courseId=mustSave?await save():current.current;
    setBusy(true);
    const result=await api('/courses/'+courseId+'/lessons/'+i,'DELETE');
    savedUnitCount.current=result.lessons.length;
    if(mustSave)setV(result);
    onSaved();
   }
   if(!mustSave){
    updateDraft({...v,lessons:v.lessons.filter((_:O,index:number)=>index!==i)});
   }
   setActive(nextActive);
   setEpoch(x=>x+1);
   setMsg('已删除「'+title+'」。');
  }catch(e:any){setMsg(e.message)}finally{setBusy(false)}
 }
 return <section className="course-workbench"><div className="lesson-tabs">{['1 · 课程信息','2 · 单元与资料'].map((x,i)=><button className={step===i?'primary':'secondary'} disabled={busy||mediaBlocked} onClick={()=>setStep(i)} key={x}>{x}</button>)}</div><h2>{cid?'编辑课程与学习资料':'新建课程 · 直接添加学习资料'}</h2><p className="notice">可以先选择视频或PPT，无须先点击保存。系统会自动建立草稿并上传；课程不会自动发布。</p>{step===0&&<div className="course-basics"><label>课程名称<input placeholder="例如：AI辅助棉花氮素诊断" value={v.title} maxLength={200} onChange={e=>updateDraft({...v,title:e.target.value})}/></label><label>学习层次<select value={v.audience} onChange={e=>updateDraft({...v,audience:e.target.value})}>{['本科微课','研究生网络课程','全校共享课'].map(x=><option key={x}>{x}</option>)}</select></label><label>课程简介与学习目标<textarea placeholder="学完后，学生能理解什么、完成什么？可稍后补充。" value={v.summary} maxLength={2000} onChange={e=>updateDraft({...v,summary:e.target.value})}/><CharacterCount value={v.summary} minimum={10}/></label><details><summary>更多设置</summary><label>人数上限<input type="number" min={1} max={1000} value={v.capacity} onChange={e=>updateDraft({...v,capacity:Number(e.target.value)})}/></label></details><button className="primary" onClick={()=>setStep(1)}>下一步：添加单元与资料</button><p>此步骤不要求保存；在下一步选择文件即可自动建立草稿。</p></div>}{step===1&&<div className="course-editor-grid"><nav aria-label="学习单元目录" className="unit-navigation"><h3>课程目录</h3>{v.lessons.map((l:O,i:number)=><div className="unit-navigation-row" key={l.id||i}>
  <button type="button" disabled={busy||mediaBlocked} className={active===i?'primary':'secondary'} onClick={()=>setActive(i)}>{i+1}. {l.title||'待命名单元'}</button>
  <button type="button" className="secondary unit-delete" disabled={busy||mediaBlocked||v.lessons.length<=1} title={v.lessons.length<=1?'课程至少保留一个学习单元':undefined} aria-label={'删除第 '+(i+1)+' 个学习单元'} onClick={()=>void removeUnit(i)}>删除</button>
 </div>)}<p>{v.audience==='研究生网络课程'?'建议：专题讲解 → 文献评议 → 方法比较 → 研究任务':'建议：一个问题 → 教学资料 → 农业案例 → 练习与思考'}</p></nav><div>{v.lessons.map((l:O,i:number)=>active===i&&<fieldset disabled={busy} key={epoch+':'+i}><legend>学习单元 {i+1}</legend><p className="fine">学什么 → 看什么 → 做什么；不需要填写的说明可留空。</p>{['title','content','question'].map((k,j)=><label key={k}>{['学什么 · 单元标题','教学说明（可选）','做什么 · 学习思考 / 讨论任务'][j]}<textarea rows={k==='content'?4:2} maxLength={k==='content'?20000:k==='question'?500:160} value={l[k]} onChange={e=>updateDraft({...v,lessons:v.lessons.map((o:O,n:number)=>n===i?{...o,[k]:e.target.value}:o)})}/>{k==='question'&&<CharacterCount value={l[k]||''} minimum={5}/>}</label>)}<CourseMedia api={api} cid={cid} index={i} edit ensureSaved={()=>save(true)} onActivity={active=>{if(active)activity.current.add(i);else activity.current.delete(i);setMediaBlocked(activity.current.size>0)}}/></fieldset>)}</div></div>}<div className="actions editor-toolbar"><button className="secondary" disabled={busy||mediaBlocked||v.lessons.length>=30} onClick={()=>{setActive(v.lessons.length);setStep(1);updateDraft({...v,lessons:[...v.lessons,{title:'',content:'',question:''}]})}}>增加学习单元</button><button className="primary" disabled={busy||!canSave} onClick={async()=>{try{await save()}catch(e:any){setMsg(e.message)}}}>保存课程内容</button>{onPublish&&<button className="primary" disabled={busy||mediaBlocked||!canSave} onClick={async()=>{try{const c=await save();await onPublish(c)}catch(e:any){setMsg(e.message)}}}>保存并发布到学生端</button>}</div><button className="secondary" disabled={busy||mediaBlocked} onClick={()=>setPreview(!preview)}>{preview?'收起结构预览':'预览课程结构'}</button>{preview&&<section className="notice"><h3>{v.title||'未命名课程'}</h3><p>{v.summary}</p><ol>{v.lessons.map((l:O,i:number)=><li key={i}><b>{l.title||'待命名单元'}</b><p>{l.content}</p><p>{l.question}</p></li>)}</ol><p>这里预览课程结构。附件请在对应单元预览；学生端正式可见仍需审核发布。</p></section>}<p role="status">{msg}</p><p>文字修改会暂存在当前浏览器。点击「保存课程内容」可保存到平台。</p></section>
}
