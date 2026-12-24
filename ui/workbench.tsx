import React,{useEffect,useMemo,useState} from 'react';
import {ArrowDownUp,Search,RefreshCw} from 'lucide-react';
import {api,money} from './lib';

export const ddmmyyyy=(d?:string|null)=>{if(!d)return '—';const s=String(d).slice(0,10);const m=s.match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?`${m[3]}/${m[2]}/${m[1]}`:s};
/** A stored time is UTC. It is always shown in Indian time, for example 16/11/2026 10:30 am. */
export const stamp=(d?:string|null)=>{if(!d)return '—';const s=String(d);if(s.length<=10)return ddmmyyyy(s);const t=new Date(/(Z|[+-]\d\d:?\d\d)$/.test(s)?s:s.replace(' ','T')+'Z');
 return isNaN(t.getTime())?ddmmyyyy(s):t.toLocaleString('en-IN',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:true,timeZone:'Asia/Kolkata'}).replace(',','')};
export const inr=(v:any)=>v===null||v===undefined||v===''?'—':money(v);
/** An amount that may be minus: shown in red with the sign, with an optional short note under it. */
export const Signed=({v,note}:any)=>Number(v)<0?<b className="nowrap" style={{color:'#b42318'}}>− {inr(String(v).replace('-',''))}{note&&<small style={{fontWeight:400}}>{note}</small>}</b>:<>{inr(v)}</>;

const tone:Record<string,string>={Connected:'good',Succeeded:'good',Approved:'good',Confirmed:'good',Verified:'good',Mapped:'good',Current:'good',Settled:'good','Fully allocated':'good',Paid:'good',
 'Coordinator confirmed':'blue',Submitted:'blue',Synchronizing:'blue',Running:'blue',Queued:'blue','Cached data available':'blue','Partially allocated':'blue',
 Draft:'grey','Not tested':'grey','Not configured':'grey',Superseded:'grey',Revised:'grey',Retired:'grey',
 Proposed:'amber','Pending confirmation':'amber','Needs review':'amber',Unverified:'amber',Unallocated:'amber','Partially failed':'amber','Last synchronization failed':'red',
 Failed:'red',Rejected:'red',Missing:'red',Unmapped:'red'};
export function Pill({v}:{v:any}){const text=String(v??'—');const key=Object.keys(tone).find(k=>text===k||text.startsWith(k+':')||(k==='Unmapped'&&text.startsWith('Unmapped'))||(k==='Failed'&&text.startsWith('Overdue')));return <span className={'pill '+(key?tone[key]:text.startsWith('Overdue')?'red':'grey')}>{text}</span>}

export function useLoad<T=any>(path:string|null,deps:any[]=[]):[T|null,string,()=>Promise<void>]{
 const [data,setData]=useState<T|null>(null),[error,setError]=useState('');
 const request=React.useRef(0);
 const current=React.useRef(path);
 const loaded=React.useRef<string|null>(null);
 const load=async()=>{
  const url=current.current;
  if(!url)return;
  const id=++request.current;
  setError('');
  try{
   const value=await api(url);
   if(request.current===id){loaded.current=url;setData(value)}
  }catch(e:any){if(request.current===id)setError(e.message)}
 };
 useEffect(()=>{
  if(!path||loaded.current!==path)setData(null);
  current.current=path;
  void load();
  return ()=>{current.current=null;request.current++};
 },[path,...deps]);
 return [path&&loaded.current===path?data:null,error,load];
}

export type Col={key:string,label:string,render?:(row:any)=>any,num?:boolean,money?:boolean,date?:boolean,cls?:(row:any)=>string};
export function DataTable({rows,cols,empty='No records',onRow,search=true,initialSort,pageSize=200,toolbar}:{rows:any[],cols:Col[],empty?:string,onRow?:(r:any)=>void,search?:boolean,initialSort?:string,pageSize?:number,toolbar?:any}){
 const [q,Q]=useState(''),[sort,S]=useState<string>(initialSort||''),[dir,D]=useState(1),[limit,L]=useState(pageSize);
 const shown=useMemo(()=>{let out=rows||[];if(q){const t=q.toLowerCase();out=out.filter(r=>cols.some(c=>String(r[c.key]??'').toLowerCase().includes(t)))}
  if(sort){const c=cols.find(x=>x.key===sort);out=[...out].sort((a,b)=>{const k=c?.sortBy||sort;let x=a[k],y=b[k];if(c?.num||c?.money){x=Number(x??-Infinity);y=Number(y??-Infinity)}else{x=String(x??'');y=String(y??'')}return (x<y?-1:x>y?1:0)*dir})}return out},[rows,q,sort,dir]);
 return <div>{((search&&(rows?.length>7||q))||toolbar)&&<div className="dt-toolbar">{search&&(rows?.length>7||q)&&<label className="dt-search"><Search size={14}/><input value={q} onChange={e=>Q(e.target.value)} placeholder="Search, filter…" aria-label="Search table"/></label>}{q&&<span className="muted small" role="status">{shown.length} of {rows?.length||0}</span>}{toolbar}</div>}
 {shown.length?<div className="dt-wrap dt-cards"><table className="dt"><thead><tr>{cols.map(c=><th key={c.key} aria-sort={sort===c.key?(dir>0?'ascending':'descending'):undefined} className={c.num||c.money?'num':''}>{!c.label&&<span className="sr">Action</span>}{c.label&&<button className={'dt-sort'+(sort===c.key?' on':'')} onClick={()=>{if(sort===c.key)D(-dir);else{S(c.key);D(1)}}}>{c.label}{sort===c.key?(dir>0?' ▲':' ▼'):<ArrowDownUp size={11}/>}</button>}</th>)}</tr></thead>
 <tbody>{shown.slice(0,limit).map((r,i)=><tr key={r.id??i} tabIndex={onRow?0:undefined} onKeyDown={e=>{if(onRow&&e.target===e.currentTarget&&e.key==='Enter')onRow(r)}} onClick={onRow?()=>onRow(r):undefined} className={onRow?'clickable':''}>{cols.map(c=><td key={c.key} data-label={c.label||undefined} className={[c.num||c.money?'num':'',c.cls?c.cls(r):''].join(' ')}>{c.render?c.render(r):c.money?inr(r[c.key]):c.date?ddmmyyyy(r[c.key]):(r[c.key]??'—')}</td>)}</tr>)}</tbody></table>
 {shown.length>limit&&<button className="soft small" onClick={()=>L(limit+pageSize)}>Show more</button>}</div>:<p className="muted pad">{q?'No matches. Try a different search.':empty}</p>}</div>
}

/** A titled block. `step` numbers it when the blocks on a page are done one after another. */
export function Section({title,sub,actions,children,step}:any){return <section className="panel wb-section"><header className="wb-head"><div><h2>{step&&<span className="stepno" aria-hidden="true">{step}</span>}{title}</h2>{sub&&<p className="muted">{sub}</p>}</div>{actions&&<div className="row gap">{actions}</div>}</header><div className="wb-body">{children}</div></section>}
export function Note({kind='info',children}:any){return <p className={'wb-note '+kind}>{children}</p>}
export function ErrorText({e}:{e:string}){return e?<p className="error" role="alert">{e}</p>:null}
export function Busy({run,label,cls='primary',disabled=false,confirm}:{run:()=>Promise<any>,label:string,cls?:string,disabled?:boolean,confirm?:string}){const [b,B]=useState(false),[e,E]=useState('');return <span className="busywrap"><button className={cls} disabled={b||disabled} onClick={async()=>{if(confirm&&!window.confirm(confirm))return;B(true);E('');try{await run()}catch(x:any){E(x.message)}finally{B(false)}}}>{b?'Working…':label}</button>{e&&<small className="error inline" role="alert">{e}</small>}</span>}
export function Reload({load}:{load:()=>any}){return <button className="soft small" onClick={load}><RefreshCw size={14}/>Refresh</button>}
export function L({label,children,wide=false}:any){return <label className={'field'+(wide?' full':'')}><span>{label}</span>{children}</label>}
