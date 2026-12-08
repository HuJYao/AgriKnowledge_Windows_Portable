import {CharacterCount} from './CharacterCount';
import React,{useEffect,useState} from 'react';
import{BookOpen,GraduationCap,ArrowRight,Plus}from'lucide-react';
type O=Record<string,any>;
export function PlatformHub({api,teacher,local,courses,go,openCourse,onRefresh,onCreate,onEdit}:{api:any,teacher:boolean,local:boolean,courses:O[],go:(x:string)=>void,openCourse:(c:O)=>void,onRefresh:()=>Promise<void>,onCreate:()=>void,onEdit:(course:O)=>void}){
 const[data,setData]=useState<O>({}),[sample,setSample]=useState<O|null>(null),[checked,setChecked]=useState(false),[busy,setBusy]=useState(false),[msg,setMsg]=useState('');
 useEffect(()=>{let live=true;api('/hub').then((v:O)=>{if(live)setData(v)}).catch((e:Error)=>{if(live)setMsg(e.message)});return()=>{live=false}},[api,courses.length,teacher]);
 async function preview(){try{setSample(await api('/pilot/catalog'))}catch(e:any){setMsg(e.message)}}
 async function install(){setBusy(true);try{await api('/pilot/install','POST',{acknowledged:checked,activate:local});setData(await api('/hub'));setSample(null);await onRefresh();setMsg(local?'示范课程与知识已启用，可切换学生入口学习。':'已导入课程与知识草稿，请安排教师审核后发布。')}catch(e:any){setMsg(e.message)}finally{setBusy(false)}}
 const [filter,setFilter]=useState('全部');
 const recent=courses.filter(c=>teacher?c.state!=='deleted_draft':c.enrolled).slice().reverse();
 const status=(course:O)=>course.completed.length>=course.lesson_count?'已完成':course.started||course.completed.length?'正在学习':'将要学习';
 const visible=teacher?recent.slice(0,4):recent.filter(course=>filter==='全部'||status(course)===filter);
 const nextCourse=recent.find(c=>c.completed.length<c.lesson_count);
 return <div className="hub">
 <section className="card workspace-start">
  <h1>{teacher?'教学工作台':'我的课程'}</h1>
  <p>{teacher?'用已有的 PPT、视频或文档创建课程。':'从尚未完成的单元继续，或浏览可选课程。'}</p>
  <div className="actions">
   {teacher?<button className="primary" onClick={onCreate}><Plus size={18}/>用已有课件建课</button>:nextCourse?<button className="primary" onClick={()=>openCourse(nextCourse)}>继续学习<ArrowRight size={16}/></button>:<button className="primary" onClick={()=>go('courses')}>课程学习<ArrowRight size={16}/></button>}
   {(teacher||nextCourse)&&<button className="secondary" onClick={()=>go('courses')}>{teacher?'管理课程':'课程学习'}</button>}
  </div>
 </section>
 <section className="card workspace-recent">
  <div className="section-heading">
   <h2>{teacher?'最近创建的课程':'已选课程'}</h2>
   <button className="link" onClick={()=>go(teacher?'teacher':'academic')}>{teacher?'审核与批改':'作业与反馈'}<ArrowRight size={16}/></button>
  </div>
  {!teacher&&<div className="lesson-tabs">{['全部','正在学习','将要学习','已完成'].map(label=><button key={label} aria-pressed={filter===label} className={filter===label?'primary':'secondary'} onClick={()=>setFilter(label)}>{label}</button>)}</div>}
  {!teacher&&recent.length>0&&!visible.length&&<p>此分类暂无课程。</p>}
  {visible.map(c=><div className="hub-course" key={c.id}>
   <span className="mini-icon">{c.audience.includes('研究生')?<GraduationCap/>:<BookOpen/>}</span>
   <div><h3>{c.title}</h3><small>{c.audience} · {teacher?(c.state==='published'?'已发布':c.state==='pending_review'?'待审核':'草稿'):c.completed.length+'/'+c.lesson_count+' 个单元已完成'}</small></div>
   <button className="secondary" onClick={()=>teacher&&c.state==='draft'?onEdit(c):openCourse(c)}>{teacher?(c.state==='draft'?'编辑草稿':'查看课程'):c.completed.length>=c.lesson_count?'复习':'继续学习'}</button>
  </div>)}
  {!recent.length&&<p className="muted">{teacher?'创建课程后，可以在这里继续编辑。':'选课后，可以在这里查看学习进度。'}</p>}
 </section>
 {teacher&&<details className="card workspace-samples" open={sample?true:undefined}><summary>示范课程与知识</summary>
  {data.pilot?<p>示范内容已导入，可在课程和专业知识库中查看。</p>:<><p>导入原创示范课程和知识卡，体验备课与学习流程。</p><button className="secondary" disabled={busy} onClick={preview}>预览并导入示范内容</button></>}
  {msg&&<p className="notice" role="status">{msg}</p>}
 </details>}
 {sample&&<section className="card pilot-preview"><div className="section-heading"><h2>核对示范内容</h2><button className="secondary" onClick={()=>setSample(null)}>收起</button></div><p className="notice">{sample.notice}</p>{['micro','graduate'].map(k=><details key={k}><summary>{sample[k].title} · {sample[k].lessons.length}个学习单元</summary>{sample[k].lessons.map((l:O,i:number)=><div className="reading" key={i}><h3>{l.title}</h3><p className="prose">{l.content}</p><p className="prose">{l.knowledge_card}</p><p className="prose">{l.case}</p><details><summary>查看课件讲稿与练习</summary>{l.scenes.map((s:O,n:number)=><p key={n}><b>{s.title}</b><br/>{s.narration}</p>)}{l.quiz.map((q:O,n:number)=><p key={n}>{q.question}<br/>答案：{q.options[q.answer]}<br/>{q.explanation}</p>)}</details></div>)}</details>)}<details><summary>{sample.knowledge.length}项农业智能科学知识卡</summary>{sample.knowledge.map((k:O,i:number)=><article key={i}><h3>{k.title}</h3><p>{k.body}</p><small>{k.conditions}</small></article>)}</details><label className="check-label"><input type="checkbox" checked={checked} onChange={e=>setChecked(e.target.checked)}/>我已核对样例说明，{local?'在本机测试中启用课程与知识':'作为草稿导入，后续安排审核'}</label><button className="primary" disabled={!checked||busy} onClick={install}>{busy?'正在导入…':local?'确认导入并启用示范课程':'确认导入草稿'}</button><p className="fine">重复导入不会重复创建，不覆盖您已有的课程与资料。</p></section>}
 </div>
}

export function KnowledgeConnections({api,onOpen}:{api:any,onOpen:(r:O)=>void}){
 const[data,setData]=useState<O>({nodes:[]}),[error,setError]=useState('');useEffect(()=>{api('/knowledge/map').then(setData).catch((e:Error)=>setError(e.message))},[]);
 return <section className="card"><h2>知识与课程关联</h2><p>{data.notice}</p>{error&&<p role="alert">{error}</p>}<div className="knowledge-grid">{data.nodes.map((n:O)=><button className="knowledge-tile" key={n.id} onClick={()=>onOpen(n)}><small>{n.kind} · {n.topic}</small><h3>{n.title}</h3><p>{n.conditions}</p><b>{n.courses.length} 门关联课程 · 查看来源</b></button>)}</div>{!data.nodes.length&&<p>发布知识后，这里将显示可供课程引用的专业条目。</p>}</section>
}

export function TeachingQuestions({api,courseId}:{api:any,courseId?:string}){
 const[items,setItems]=useState<O[]>([]),[drafts,setDrafts]=useState<O>({}),[msg,setMsg]=useState(''),[loadError,setLoadError]=useState(''),[busy,setBusy]=useState(''),[loading,setLoading]=useState(true),[page,setPage]=useState(1),[hasMore,setHasMore]=useState(false);
 async function load(next=page){
  setLoading(true);
  setLoadError('');
  try{
   const result=await api(courseId?'/teaching/questions?course_id='+encodeURIComponent(courseId)+'&page='+next:'/teaching/questions');
   // Older services return the full list and ignore the course filter.
   const legacy=Array.isArray(result);
   const rows=legacy?result:result?.items;
   if(!Array.isArray(rows)||rows.some(row=>!row||typeof row.id!=='string')){
    throw Error('提问数据无法读取，请点击「刷新」重试。');
   }
   setItems(legacy&&courseId?rows.filter(row=>row.course_id===courseId):rows);
   setPage(legacy?1:next);
   setHasMore(!legacy&&Boolean(courseId)&&result.has_more===true);
  }catch(e:any){setLoadError(e.message)}finally{setLoading(false)}
 }
 useEffect(()=>{void load(1)},[courseId]);
 return <section className={courseId?undefined:'card lower'}>
  <div className="section-heading"><h2>{courseId?'学生的问题':'学生在课件与视频中的提问'}</h2><button className="secondary" disabled={loading||!!busy} onClick={()=>void load()}>刷新</button></div>
  {msg&&<p role="status">{msg}</p>}
  {loadError&&<p className="error" role="alert">{loadError}</p>}
  {loading&&<p role="status">正在读取学生提问…</p>}
  {!loading&&!loadError&&!items.length&&<p className="muted">暂无学生提问。</p>}
  {items.map(q=><article className="reading" key={q.id}>
   <small>{q.student} · {courseId?'':q.course_title+' · '}{q.anchor||'单元内容'}</small><p>{q.question}</p>
   {q.answer?<div className="feedback">教师回复：{q.answer}</div>:<form onSubmit={async e=>{
    e.preventDefault();setBusy(q.id);setMsg('');
    try{await api('/teaching/questions/'+q.id+'/answer','POST',{answer:drafts[q.id]||''});await load();setMsg('回复已保存，学生可在原问题处查看。')}
    catch(e:any){setMsg(e.message)}finally{setBusy('')}
   }}><textarea aria-label="教师回复" value={drafts[q.id]||''} minLength={3} required onChange={e=>setDrafts({...drafts,[q.id]:e.target.value})}/><CharacterCount value={drafts[q.id]||''} minimum={3} trim={false}/><button className="primary" disabled={!!busy}>保存回复</button></form>}
  </article>)}
  {courseId&&(page>1||hasMore)&&<div className="actions"><button className="secondary" disabled={page===1||loading||!!busy} onClick={()=>void load(page-1)}>上一页</button><span>第 {page} 页</span><button className="secondary" disabled={!hasMore||loading||!!busy} onClick={()=>void load(page+1)}>下一页</button></div>}
 </section>;
}
