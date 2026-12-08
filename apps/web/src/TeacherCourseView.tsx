import React,{useEffect,useState} from 'react';
import {CourseMedia} from './CourseMedia';
import {TeachingQuestions} from './PlatformHub';

export type TeacherCourse={
 id:string; title:string; summary:string; audience:string; capacity:number; enrolled_count:number;
 lessons:{id?:string;title:string;content?:string}[];
};
type Progress={
 total:number;lesson_count:number;page:number;has_more:boolean;
 students:{student:string;completed:number;reflections:{lesson_index:number;text:string}[]}[];
};
type CourseTab='info'|'enrollments'|'reflections'|'questions';
const studentTabs=[['enrollments','学生选课'],['reflections','学生的学习与思考'],['questions','学生的问题']] as const;

export function TeacherCourseView({course,api,canViewStudents,stateLabel,children}:{
 course:TeacherCourse;api:(path:string,method?:string,data?:any)=>Promise<any>;canViewStudents:boolean;stateLabel:string;children?:React.ReactNode;
}){
 const [openedUnits,setOpenedUnits]=useState<number[]>([]);
 const [tab,setTab]=useState<CourseTab>('info');
 const [page,setPage]=useState(1);
 const [progress,setProgress]=useState<Progress|null>(null);
 const [error,setError]=useState('');
 const showProgress=canViewStudents&&(tab==='enrollments'||tab==='reflections');
 useEffect(()=>{
  if(!showProgress)return;
  let current=true;
  setError('');
  setProgress(null);
  api('/courses/'+course.id+'/progress?page='+page)
   .then(result=>{if(current)setProgress(result)})
   .catch((e:Error)=>{if(current)setError(e.message)});
  return()=>{current=false};
 },[api,course.id,page,showProgress]);

 const tabs=[['info','课程信息'] as const,...(canViewStudents?studentTabs:[])];
 return <>
  <h2>{course.title}</h2>
  {children}
  <div className="lesson-tabs" aria-label="课程详情">
   {tabs.map(([id,label])=><button type="button" key={id} className={id===tab?'primary':'secondary'} aria-pressed={id===tab} onClick={()=>setTab(id)}>{label}</button>)}
  </div>

  {tab==='info'&&<section>
   <h3>课程信息</h3>
   <p>{course.audience} · {stateLabel} · {course.lessons.length} 个单元</p>
   <p className="prose">{course.summary||'暂无课程简介。'}</p>
   {canViewStudents&&<p>已选课 {course.enrolled_count} 人 · 人数上限 {course.capacity}</p>}
   {course.lessons.map((unit,index)=><details key={unit.id||index} className="reading" onToggle={e=>{const open=e.currentTarget.open;setOpenedUnits(previous=>open?[...new Set([...previous,index])]:previous.filter(n=>n!==index))}}>
    <summary>单元 {index+1} · {unit.title}</summary>
    {unit.content&&<p className="prose">{unit.content}</p>}
    {openedUnits.includes(index)&&<CourseMedia cid={course.id} index={index} api={api}/>}
   </details>)}
  </section>}

  {showProgress&&<section>
   <h3>{tab==='enrollments'?'学生选课名单':'学生的学习与思考'}</h3>
   {error?<p className="error" role="alert">{error}</p>:!progress?<p role="status">正在读取学生记录…</p>:<>
    <p>已选课 {progress.total} 人 · {progress.lesson_count} 个单元</p>
    {!progress.students.length&&<p>暂无学生选课。</p>}
    {progress.students.map((student,index)=><article className="reading" key={index}>
     <h4>{student.student}</h4>
     <p>已提交学习思考 {student.completed} / {progress.lesson_count} 个单元</p>
     {tab==='reflections'&&(student.reflections.length?student.reflections.map(entry=><details key={entry.lesson_index}>
      <summary>单元 {entry.lesson_index+1}{course.lessons[entry.lesson_index]?.title?' · '+course.lessons[entry.lesson_index].title:''}</summary>
      <p className="prose">{entry.text}</p>
     </details>):<p>尚未提交学习思考。</p>)}
    </article>)}
    {(page>1||progress.has_more)&&<div className="actions">
     <button type="button" className="secondary" disabled={page===1} onClick={()=>setPage(page-1)}>上一页</button>
     <span>第 {page} 页</span>
     <button type="button" className="secondary" disabled={!progress.has_more} onClick={()=>setPage(page+1)}>下一页</button>
    </div>}
   </>}
  </section>}

  {canViewStudents&&tab==='questions'&&<TeachingQuestions api={api} courseId={course.id}/>}
 </>;
}
