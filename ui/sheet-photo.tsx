import React,{useEffect,useRef,useState} from 'react';
import {Plus,X,Check,TriangleAlert} from 'lucide-react';
import {api,sum,Modal} from './lib';
import {useLoad,ErrorText,Busy,L,Note,inr,ddmmyyyy} from './workbench';

/* A handwritten expense sheet: the photo on one side, the lines read from it on the other.
   Nothing here is an expense yet. Accounts correct the lines, then compare them with the recorded expenses. */
const AMT=/^\d{1,6}(\.\d{1,2})?$/;
const kept=(id:number)=>'fl-sheet-photo-'+id;
const stash=(id:number,v:any)=>{try{v?localStorage.setItem(kept(id),JSON.stringify(v)):localStorage.removeItem(kept(id))}catch{/* private window: nothing is kept */}};
const unstash=(id:number)=>{try{return JSON.parse(localStorage.getItem(kept(id))||'null')}catch{return null}};

/** Our recorded amount for each line of the sheet, each recorded expense used once. */
function ours(rows:any[],recorded:any[]){
 const left=[...recorded],out:any[]=rows.map(()=>null);
 const take=(fit:(x:any,r:any)=>boolean)=>rows.forEach((x,i)=>{if(out[i])return;const n=left.findIndex(r=>r.date===x.date&&r.category===x.category&&fit(x,r));if(n>=0)out[i]=left.splice(n,1)[0]});
 take((x,r)=>Number(x.amount)===Number(r.amount));take(()=>true);
 return {out,left};
}

export function SheetReview({id,opts,close,compared}:any){
 const [d,err,load]=useLoad<any>('supervisor-submissions/photo-sheet/'+id,[id]);
 const [rows,setRows]=useState<any[]|null>(null),[focus,F]=useState(-1),[dates,D]=useState<string[]|null>(null),[wide,W]=useState(false);
 const reading=d&&['Waiting','Reading'].includes(d.state);
 const pane=useRef<HTMLDivElement>(null);
 useEffect(()=>{if(!reading)return;const t=setInterval(()=>void load(),4000);return()=>clearInterval(t)},[reading]);
 useEffect(()=>{if(!d||reading||!d.period_start)return;const old=unstash(id);setRows(old?.key===d.period_start+d.period_end+d.state?old.rows:d.rows)},[d]);
 useEffect(()=>{const x=rows?.[focus];if(x?.box&&pane.current){const k=pane.current.scrollWidth/d.width;pane.current.scrollTo({top:x.box[1]*k-120,left:x.box[0]*k-160,behavior:'smooth'})}},[focus]);
 const edit=(next:any[])=>{setRows(next);stash(id,{key:d.period_start+d.period_end+d.state,rows:next})};
 const put=(i:number,p:any)=>edit(rows!.map((x,j)=>j===i?{...x,...p}:x));
 const span=(a:string,b:string)=>ddmmyyyy(a)+' to '+ddmmyyyy(b);
 const setDates=async(v:string[])=>{await api(`supervisor-submissions/photo-sheet/${id}/dates`,{period_start:v[0],period_end:v[1]});stash(id,null);D(null);await load()};
 if(!d)return <Modal title="Handwritten expense sheet" onClose={close} wide><div className="pad">{err?<ErrorText e={err}/>:'Loading…'}</div></Modal>;
 const pick=dates||(d.period_start?null:['','']);
 const bad=(x:any)=>!x.date||x.date<d.period_start||x.date>d.period_end||!x.category||!AMT.test(x.amount)||!(Number(x.amount)>0);
 const list=rows||[],match=ours(list,d.recorded||[]);
 const good=list.filter(x=>AMT.test(x.amount));
 const cats=[...new Set([...d.totals.map((t:any)=>t.category),...good.map(x=>x.category)])].filter(Boolean) as string[];
 const written=(c:string)=>d.totals.find((t:any)=>t.category===c)?.written||'';
 const added=(c:string)=>sum(good.filter(x=>x.category===c).map(x=>x.amount));
 const src=d.flat?`/api/supervisor-submissions/photo-sheet/${id}/flat`:`/api/supervisor-expenses/bills/${id}/file`;
 return <Modal title={`${d.sup_name} · handwritten expense sheet`} sub={d.period_start?span(d.period_start,d.period_end):d.name} onClose={close} wide>
  <div className="pad">
   {pick?<div className="wb-note"><b>Which dates does this sheet cover?</b> They are written at the top of the sheet.
     <div className="row gap wrap mt">{d.cycles.map((c:string[])=><Busy key={c[0]} cls="soft small" label={span(c[0],c[1])} run={()=>setDates(c)}/>)}</div>
     <div className="row gap wrap mt"><L label="Or from"><input type="date" value={pick[0]} onChange={e=>D([e.target.value,pick[1]])}/></L><L label="to"><input type="date" value={pick[1]} onChange={e=>D([pick[0],e.target.value])}/></L>
      <Busy label="Use these dates" disabled={!pick[0]||!pick[1]} run={()=>setDates(pick)}/>{d.period_start&&<button className="textbtn small" onClick={()=>D(null)}>Cancel</button>}</div></div>
    :<div className="row gap wrap"><button className="textbtn small" onClick={()=>D([d.period_start,d.period_end])}>Change dates</button>
      {!reading&&<Busy cls="textbtn small" label={d.state?'Read the photo again':'Read the photo'} confirm={rows?.length?'Read the photo again? The lines below are replaced.':undefined} run={async()=>{await api(`supervisor-submissions/photo-sheet/${id}/read`,{});stash(id,null);setRows(null);await load()}}/>}</div>}
   {d.compared&&<Note kind="warn">A sheet for these dates is already compared or waiting. <button className="textbtn small" onClick={()=>compared(d.compared)}>Open that comparison</button></Note>}
   {reading&&<Note><span role="status">Reading the photo on this computer. It takes about a minute; you can close this and come back.</span></Note>}
   {d.state==='Failed'&&<Note kind="warn">{d.error} Type the lines beside the photo, or ask for a flat, bright photo of the whole sheet.</Note>}
   {d.problem&&<Note kind="warn">{d.problem}</Note>}
   <div className={'sheetphoto'+(wide?' big':'')}>
    <div><div className="row gap"><button className="soft small" aria-pressed={wide} onClick={()=>W(!wide)}>{wide?'Smaller photo':'Larger photo'}</button><a className="textbtn small" href={`/api/supervisor-expenses/bills/${id}/file`} target="_blank" rel="noopener">Original photo</a></div>
     <div className="sheetpane" ref={pane}>{!d.flat&&/\.pdf$/i.test(d.name)?<iframe src={src} title={d.name}/>:<div className="sheetimg"><img src={src} alt={'Expense sheet of '+d.sup_name}/>
      {d.flat&&d.width>0&&list.map((x,i)=>x.box&&<button type="button" tabIndex={-1} key={i} aria-label={`Line ${i+1} on the photo`} className={'sheetbox'+(i===focus?' on':'')+(x.check?' look':'')} onClick={()=>{F(i);document.getElementById('sr-'+i)?.focus()}}
       style={{left:x.box[0]/d.width*100+'%',top:x.box[1]/d.height*100+'%',width:(x.box[2]-x.box[0])/d.width*100+'%',height:(x.box[3]-x.box[1])/d.height*100+'%'}}/>)}</div>}</div></div>
    {!pick&&!reading&&rows&&<div>
     <p className="small"><b>{list.length} line{list.length===1?'':'s'}</b>{list.some(x=>x.check)&&<> · <b className="warn">{list.filter(x=>x.check).length} to look at closely</b></>}. Handwriting is not always read correctly, so check each line with the photo and add what is missing.</p>
     <div className="dt-wrap"><table className="dt sheetrows"><thead><tr><th>Date</th><th>Type</th><th>₹</th><th>What for</th><th>Paid by</th><th>Ours</th><th/></tr></thead><tbody>
      {list.map((x,i)=>{const r=match.out[i];return <React.Fragment key={i}><tr className={(x.check?'fs-undecided':'')+(i===focus?' onrow':'')} onFocus={()=>F(i)}>
       <td><input aria-label="Expense date" type="date" min={d.period_start} max={d.period_end} value={x.date} onChange={e=>put(i,{date:e.target.value,check:''})}/></td>
       <td><select aria-label="Expense category" value={x.category} onChange={e=>put(i,{category:e.target.value})}><option value="">Choose…</option>{opts.categories.map((c:string)=><option key={c}>{c}</option>)}</select></td>
       <td><input id={'sr-'+i} aria-label="Expense amount" className="fs-amt" inputMode="decimal" value={x.amount} onChange={e=>put(i,{amount:e.target.value.replace(/[^\d.]/g,''),check:''})}/></td>
       <td><input aria-label="What for" value={x.description||''} onChange={e=>put(i,{description:e.target.value})}/></td>
       <td><select aria-label="Paid by" value={x.paid||'me'} onChange={e=>put(i,{paid:e.target.value})}><option value="me">Supervisor</option><option value="company">Company QR</option></select></td>
       <td>{!r?<small>New</small>:Number(r.amount)===Number(x.amount)?<span className="ok"><Check size={13}/>Same</span>:<b>{inr(r.amount)}</b>}</td>
       <td><button type="button" className="iconbtn" aria-label={'Remove line '+(i+1)} onClick={()=>edit(list.filter((_,j)=>j!==i))}><X size={14}/></button></td></tr>
       {x.check&&<tr className="fs-undecided why"><td colSpan={7}><TriangleAlert size={13}/>{x.check} <button type="button" className="textbtn small" onClick={()=>put(i,{check:''})}>It is right</button></td></tr>}</React.Fragment>})}
     </tbody></table></div>
     <button className="soft small mt" onClick={()=>{edit([...list,{date:list.at(-1)?.date||d.period_start,category:'',amount:'',description:'',paid:'me',check:''}]);F(list.length)}}><Plus size={13}/>Add a line</button>
     {match.left.length>0&&<p className="small mt"><b>{match.left.length} recorded expense{match.left.length===1?' is':'s are'} not on this sheet:</b> {match.left.map((r:any)=>`${ddmmyyyy(r.date)} ${r.category} ${inr(r.amount)}`).join(', ')}. You decide on {match.left.length===1?'it':'them'} in the comparison.</p>}
     {cats.length>0&&<><h3 className="mt">Check with the total row</h3><div className="dt-wrap"><table className="dt"><thead><tr><th>Type</th><th className="num">These lines add up to</th><th className="num">Total written on the sheet</th></tr></thead><tbody>
      {cats.map(c=>{const w=written(c),same=w&&Number(w)===Number(added(c));return <tr key={c} className={w&&!same?'fs-undecided':''}><td>{c}</td><td className="num">{inr(added(c))}</td><td className="num">{w?<>{inr(w)} {same?<Check size={13} className="ok" aria-label="agrees"/>:<b className="warn">differs</b>}</>:<small>Not read</small>}</td></tr>})}
      <tr className="fs-final"><td><b>Total</b></td><td className="num"><b>{inr(sum(good.map(x=>x.amount)))}</b></td><td/></tr></tbody></table></div></>}
     <div className="row gap mt"><Busy label="Compare with our expenses" disabled={!list.length||list.some(bad)||!!d.compared} run={async()=>{const r=await api('supervisor-submissions/photo-sheet/'+id,{entries:list.map(({date,category,amount,description,paid}:any)=>({date,category,amount,description,paid}))});stash(id,null);compared(r.id)}}/>
      {list.some(bad)&&<small className="warn">Every line needs a date inside the period, a type and an amount.</small>}</div>
    </div>}
   </div>
  </div>
 </Modal>;
}
