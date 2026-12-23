import React,{useState} from 'react';
import {X,ChevronDown,Inbox} from 'lucide-react';
export const blank={people:[],claims:[],documents:[],payments:[],rates:[],beneficiaries:[],mappings:[]};
export async function api(path:string,data?:any){
 const options:any={};
 if(data!==undefined){options.method='POST';if(data instanceof FormData) options.body=data;else{options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(data)}}
 const res=await fetch('/api/'+path,options);const body=await res.json();if(!res.ok)throw Error(typeof body.detail==='string'?body.detail:'Request could not be completed.');return body;
}
export const dateStr=(dt=new Date())=>[dt.getFullYear(),String(dt.getMonth()+1).padStart(2,'0'),String(dt.getDate()).padStart(2,'0')].join('-');
/** The day in India. Saved times are in UTC, so late-night work would otherwise show the day before; a date alone stays as it is. */
export const indiaDay=(d:any)=>{const s=String(d||'');if(s.length>10&&/(Z|[+-]\d\d:?\d\d)$/.test(s)){const t=new Date(s);if(!isNaN(t.getTime()))return new Date(t.getTime()+330*60000).toISOString().slice(0,10)}return s.slice(0,10)};
export function shortDate(d){if(!d)return '—';const m=indiaDay(d).match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?`${m[3]}/${m[2]}/${m[1]}`:String(d)}
export function money(v){const [a,b]=String(v??'0').split('.');return (a.startsWith('-')?'−₹':'₹')+BigInt(a.replace('-','')||'0').toLocaleString('en-IN')+(b?'.'+b:'')}
export function sum(values){const scale=Math.max(0,...values.map(v=>(String(v).split('.')[1]||'').length));const n=values.reduce((a,v)=>{let [h,f='']=String(v).split('.');return a+BigInt(h+f.padEnd(scale,'0'))},0n);const negative=n<0n;let s=String(negative?-n:n).padStart(scale+1,'0');return (negative?'-':'')+(scale?s.slice(0,-scale)+'.'+s.slice(-scale):s)}
export const formData=e=>Object.fromEntries(new FormData(e.currentTarget).entries());
export function Field({label,name,type='text',options,required=true,value,onChange,placeholder,initial,min,full=false,disabled=false}:any){
 const props:any={name,required,onChange,placeholder,defaultValue:initial,disabled};if(value!==undefined){props.value=value;delete props.defaultValue}
 return <label className={'field '+(full?'full':'')}><span>{label}{!required&&<small>Optional</small>}</span>{options?<span className="selectwrap"><select {...props}><option value="">Select…</option>{options.map(o=>{let [v,l]=Array.isArray(o)?o:[o,o];return <option key={v} value={v}>{l}</option>})}</select><ChevronDown size={15}/></span>:type==='textarea'?<textarea {...props} rows={3}/>:<input {...props} type={type==='decimal'?'text':type} inputMode={type==='decimal'?'decimal':undefined} pattern={type==='decimal'?'[0-9]+([.][0-9]+)?':undefined} minLength={type==='text'?min:undefined} min={type==='number'?0:undefined} step={type==='number'?1:undefined}/>}</label>
}
export function Modal({title,sub,onClose,children,wide=false}:any){React.useEffect(()=>{let fn=e=>{if(e.key==='Escape'&&!document.fullscreenElement?.classList.contains('expense-matrix'))onClose()};window.addEventListener('keydown',fn);const prev=document.body.style.overflow;document.body.style.overflow='hidden';return()=>{window.removeEventListener('keydown',fn);document.body.style.overflow=prev}},[]);return <div className="veil"><section role="dialog" aria-modal="true" aria-label={title} className={'dialog '+(wide?'wide':'')}><header><div><h2>{title}</h2>{sub&&<p>{sub}</p>}</div><button className="iconbtn" onClick={onClose} aria-label="Close"><X/></button></header>{children}</section></div>}
export function Empty({title,sub,action,icon:Icon=Inbox}:any){return <div className="empty"><div className="emptyIcon"><Icon size={25}/></div><strong>{title}</strong>{sub&&<p>{sub}</p>}{action}</div>}
export const badge=v=><span className={'badge '+( ['Paid','Approved','Ready for review','Verified','Connected','Configured'].includes(v)?'good':['On hold','Needs attention','Proposed','Submitted','Awaiting approval','Requires setup'].includes(v)?'amber':'')}>{v}</span>
export function Form({onSave,children,label='Save',cancel}:any){const [error,setError]=useState(''),[busy,setBusy]=useState(false);return <form onSubmit={async e=>{e.preventDefault();if(busy)return;const d=formData(e);setBusy(true);setError('');try{await onSave(d)}catch(x){setError(x.message)}finally{setBusy(false)}}}><div className="formbody">{children}{error&&<p className="error full" role="alert">{error}</p>}</div><footer>{cancel&&<button type="button" className="soft" onClick={cancel}>Cancel</button>}<button className="primary" disabled={busy}>{busy?'Saving…':label}</button></footer></form>}

