import React,{useEffect,useState} from 'react';
import {ChevronLeft,ChevronRight,Download,Plus,Upload} from 'lucide-react';
import {api,Modal,sum} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,inr,stamp,ddmmyyyy} from './workbench';
import {BankForm,bankLabel} from './bank';
import {PAY_MODES,REF_LABEL} from './supervisor-settlement';
import {plainText} from './plain';

/* Weekly fooding advance: who gets fooding, the week's list, approvals, leave and payment. */

const MEALS=[['breakfast','Breakfast'],['lunch','Lunch'],['dinner','Dinner']] as const;
const iso=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
export const mondayOf=(d=new Date())=>{const x=new Date(d);x.setDate(x.getDate()-((x.getDay()+6)%7));return iso(x)};
const shift=(week:string,weeks:number)=>{const x=new Date(week+'T12:00:00');x.setDate(x.getDate()+7*weeks);return iso(x)};
export const weekLabel=(start:string)=>{const x=new Date(start+'T12:00:00');x.setDate(x.getDate()+6);return `${ddmmyyyy(start)} to ${ddmmyyyy(iso(x))}`};
const people=(n:number)=>`${n} ${n===1?'person':'people'}`;
const TONE:any={Draft:'grey','With coordinator':'blue','Coordinator approved':'blue','Approved for payment':'amber',Paid:'good','Nothing to pay':'good','Held by Accounts':'red','Held by coordinator':'red',Cancelled:'grey'};
const isHeld=(r:any)=>r.status.startsWith('Held');

async function download(path:string,name:string){
 const r=await fetch('/api/'+path);
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'The file could not be prepared.');
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=name;a.click();URL.revokeObjectURL(a.href);
}

/* What can be done to a row, by whom. The server checks the same things again. */
type Act={action:string,label:string,cls?:string,reason?:string,need?:boolean,ok:(r:any)=>boolean};
const free=(r:any)=>r.status!=='Paid'&&!r.cancelled;
const COORDINATOR:Act[]=[
 {action:'Coordinator approve',label:'Approve',cls:'primary',ok:r=>free(r)&&r.decision!=='Approved'},
 {action:'Coordinator hold',label:'Hold',reason:'Why is this person on hold?',need:true,ok:r=>free(r)&&r.decision!=='Hold'}];
const ACCOUNTS:Act[]=[
 {action:'Send',label:'Send to coordinator',cls:'primary',ok:r=>r.status==='Draft'&&Number(r.gross)>0},
 {action:'Coordinator approve',label:'Coordinator said OK',reason:'How did the coordinator tell you? For example: OK on WhatsApp, 10:30 am',need:true,ok:r=>free(r)&&r.stage!=='Draft'&&r.decision!=='Approved'},
 {action:'Coordinator hold',label:'Coordinator said hold',reason:'What did the coordinator say?',need:true,ok:r=>free(r)&&r.stage!=='Draft'&&r.decision!=='Hold'},
 {action:'Hold',label:'Hold',reason:'Why is this person on hold?',need:true,ok:r=>free(r)&&!r.hold},
 {action:'Release',label:'Release hold',ok:r=>free(r)&&!!r.hold},
 {action:'Cancel',label:'Cancel for this week',reason:'Why is this person not paid this week?',need:true,ok:free},
 {action:'Uncancel',label:'Undo cancel',ok:r=>!!r.cancelled},
 {action:'Back to draft',label:'Back to draft',reason:'What must be changed?',need:true,ok:r=>free(r)&&r.stage!=='Draft'}];
const SIGN:Act={action:'Approve',label:'Approve for payment',cls:'primary',ok:r=>r.status==='Coordinator approved'};

export function WeeklyList({user,week,setWeek}:any){
 const [d,err,load]=useLoad<any>('weekly-fooding?week_start='+week,[week]);
 const [ticked,T]=useState<number[]>([]),[ask,Ask]=useState<Act|null>(null),[note,N]=useState(''),[box,B]=useState<any>(null),[msg,M]=useState(''),[show,S]=useState('Everyone');
 useEffect(()=>{T([]);Ask(null);M('');B(null);S('Everyone')},[week]);
 const finance=['Accounts','Signatory'].includes(user?.role),coordinator=user?.role==='PCS';
 const items:any[]=d?.items||[];
 const chosen=items.filter(r=>ticked.includes(r.id));
 const acts=coordinator?COORDINATOR:finance?[...(user.role==='Signatory'?[SIGN]:[]),...ACCOUNTS]:[];
 const possible=acts.filter(a=>chosen.length&&chosen.every(a.ok));
 const payable=finance&&chosen.length>0&&chosen.every(r=>r.status==='Approved for payment');
 const run=async(a:Act,reason='')=>{await api('weekly-fooding/action',{action:a.action,note:reason,items:chosen.map(r=>({id:r.id,version:r.version}))});M(`${a.label}: ${people(chosen.length)}. Nobody else on the list was changed.`);T([]);Ask(null);N('');await load()};
 const done=async(text:string)=>{B(null);T([]);M(text);await load()};
 const FILTERS=['Everyone',...['Draft','With coordinator','Coordinator approved','Approved for payment','Paid','Nothing to pay'].filter(s=>d?.counts?.[s]),...(items.some(isHeld)?['On hold']:[]),...(d?.counts?.Cancelled?['Cancelled']:[])];
 const shown=items.filter(r=>show==='Everyone'||(show==='On hold'?isHeld(r):r.status===show));
 const all=shown.length>0&&shown.every(r=>ticked.includes(r.id));
 const canTick=finance||coordinator;
 const toPay=items.filter(r=>r.status==='Approved for payment');
 const cols:any[]=[
  ...(canTick?[{key:'tick',label:'Tick',render:(r:any)=><input type="checkbox" aria-label={'Tick '+r.name} checked={ticked.includes(r.id)} onChange={e=>{Ask(null);T(e.target.checked?[...ticked,r.id]:ticked.filter(x=>x!==r.id))}}/>}]:[]),
  {key:'name',label:'Name',render:(r:any)=><><b>{r.name}</b><small>{[r.unit,r.ulb].filter(Boolean).join(' · ')}</small></>},
  {key:'days',label:'Days × rate',render:(r:any)=><span className="wf-meals">{MEALS.filter(([k])=>Number(r[k])||r[k+'_days']).map(([k,label])=><span key={k}><i>{label}</i> {r[k+'_days']} × {inr(r[k])}</span>)}</span>},
  {key:'gross',label:'Week total',money:true},
  {key:'cuts',label:'Less',num:true,render:(r:any)=><>{Number(r.leave_cut)>0&&<span className="wf-cut">− {inr(r.leave_cut)}<small>Last leave: {r.leave_text}</small></span>}{Number(r.other_cut)>0&&<span className="wf-cut">− {inr(r.other_cut)}<small>Other deduction</small></span>}{!Number(r.leave_cut)&&!Number(r.other_cut)&&'—'}</>},
  {key:'payable',label:'Payable',num:true,render:(r:any)=><b>{inr(r.payable)}</b>},
  {key:'accounts',label:'Accounts',render:(r:any)=>r.cancelled?<><span className="pill grey">Cancelled</span><small>{r.cancel_note}</small></>:r.hold?<><span className="pill red">Hold</span><small>{r.hold_note}</small></>:r.stage==='Draft'?<span className="pill grey">Not sent yet</span>:<span className="pill good">Sent</span>},
  {key:'pcs_name',label:'Coordinator',render:(r:any)=><>{r.pcs_name||'Not chosen'}{r.decision?<><span className={'pill '+(r.decision==='Hold'?'red':'good')}>{r.decision==='Hold'?'Hold':'Approved'}</span><small>{r.decision_note}{r.decided_name&&r.decided_name!==r.pcs_name?` (written down by ${r.decided_name})`:''}</small></>:r.stage!=='Draft'&&!r.cancelled&&<span className="pill amber">Waiting</span>}</>},
  {key:'status',label:'Status',render:(r:any)=><><span className={'pill '+TONE[r.status]}>{r.status}</span>{r.status==='Paid'&&<small>{ddmmyyyy(r.paid_on)}{r.utr?' · '+r.utr:''}</small>}{finance&&r.status==='Approved for payment'&&!r.bank_ok&&<small className="fs-red">Bank account missing</small>}{r.details&&<small>{r.details}</small>}</>},
  {key:'go',label:'',render:(r:any)=><span className="row gap wrap">
    {finance&&r.stage==='Draft'&&!r.cancelled&&<button className="soft small" onClick={()=>B({type:'edit',r})}>Change days</button>}
    {finance&&r.stage==='Approved'&&!r.cancelled&&<button className="soft small" onClick={()=>B({type:'leave',r})}>Leave</button>}
    {!coordinator&&<button className="textbtn small" onClick={()=>B({type:'history',r})}>History</button>}</span>}];
 const weeks:string[]=Array.from(new Set([week,mondayOf(),...(d?.weeks||[])])).sort().reverse();
 return <>
  <Section title="Weekly fooding list" sub={coordinator?'Your team’s fooding advance, Monday to Sunday. Tick people, then approve or hold them. Holding one person does not stop the others.':'Fooding advance for the whole team, Monday to Sunday. Prepare it, send it to the coordinators, get the Signatory’s approval, then pay.'} actions={<Reload load={load}/>}>
   <div className="row gap wrap wf-week">
    <button className="soft small" aria-label="Previous week" onClick={()=>setWeek(shift(week,-1))}><ChevronLeft size={14}/></button>
    <select aria-label="Week" value={week} onChange={e=>setWeek(e.target.value)}>{weeks.map(w=><option key={w} value={w}>{weekLabel(w)}{w===mondayOf()?' (this week)':''}</option>)}</select>
    <button className="soft small" aria-label="Next week" onClick={()=>setWeek(shift(week,1))}><ChevronRight size={14}/></button>
    {finance&&<>
     <Busy label={items.length&&!d?.missing?.length?'Everyone is on this list':items.length?`Add ${people(d?.missing?.length||0)} not on this list`:'Prepare this week'} cls={items.length?'soft':'primary'} disabled={!d||(items.length>0&&!d.missing.length)} run={async()=>{const r=await api('weekly-fooding/prepare',{week_start:week});await done(`${people(r.added)} added to this week’s list. Check the days, then send it to the coordinators.`)}}/>
     <button className="soft" onClick={()=>B({type:'upload'})}><Upload size={14}/>Upload fooding list (Excel)</button>
     {items.length>0&&<Busy cls="soft" label="Excel list to sign" run={()=>download('weekly-fooding/list.xlsx?week_start='+week,`Fooding-list-${week}.xlsx`)}/>}
     {toPay.length>0&&<Busy cls="soft" label="Bank payment sheet" run={()=>download('weekly-fooding/bank.xlsx?week_start='+week+'&paid_from='+encodeURIComponent(localStorage.getItem('fl-paid-from')||'YES BANK'),`Fooding-bank-payment-${week}.xlsx`)}/>}
    </>}
   </div>
   <ErrorText e={err}/>
   {msg&&<p className="wb-note" role="status">{msg}</p>}
   {d&&items.length>0&&<div className="kpis wf-kpis"><div className="kpi"><small>Payable this week</small><b>{inr(d.totals.payable)}</b></div><div className="kpi"><small>Approved, still to pay</small><b>{inr(d.totals.to_pay)}</b></div><div className="kpi"><small>Paid</small><b>{inr(d.totals.paid)}</b></div><div className="kpi"><small>On hold (not counted)</small><b>{inr(d.totals.held)}</b></div></div>}
   {canTick&&items.length>0&&<div className="wf-bar" role="group" aria-label="What to do with the ticked people">
    <label className="wf-all"><input type="checkbox" checked={all} onChange={e=>{Ask(null);T(e.target.checked?shown.map(r=>r.id):[])}}/> Tick all shown</label>
    <b>{chosen.length?`${people(chosen.length)} ticked, ${inr(sum(chosen.map(r=>r.payable)))}`:'Tick people to approve, hold or pay them'}</b>
    {possible.map(a=>a.need?<button key={a.action} className={(a.cls||'soft')+' small'} onClick={()=>{Ask(a);N('')}}>{a.label}</button>:<Busy key={a.action+chosen.length} cls={(a.cls||'soft')+' small'} label={a.label} run={()=>run(a)}/>)}
    {payable&&<button className="primary small" onClick={()=>B({type:'pay'})}>Record payment</button>}
    {chosen.length>0&&!possible.length&&!payable&&<small className="muted">The ticked people are at different steps. Tick people with the same status.</small>}
   </div>}
   {ask&&<div className="wf-ask"><L label={ask.reason}><input autoFocus value={note} onChange={e=>N(e.target.value)}/></L><Busy label={`${ask.label}: ${people(chosen.length)}`} disabled={note.trim().length<3} run={()=>run(ask,note)}/><button className="textbtn" onClick={()=>Ask(null)}>Close</button></div>}
   {box?.type==='pay'&&<PayBox chosen={chosen} close={()=>B(null)} done={done}/>}
   {d&&<DataTable key={week} rows={shown} cols={cols} search={items.length>8} toolbar={FILTERS.length>2&&<select aria-label="Show" value={show} onChange={e=>{S(e.target.value);T([])}}>{FILTERS.map(f=><option key={f}>{f}</option>)}</select>}
    empty={coordinator?'Nothing has been sent to you for this week.':finance?'No list for this week yet. Press “Prepare this week”, or upload your Excel list.':'No list for this week yet.'}/>}
   {finance&&d?.missing?.length>0&&items.length>0&&<p className="muted small">On the staff list but not on this week’s list: {d.missing.join(', ')}.</p>}
  </Section>
  {box?.type==='edit'&&<EditDays r={box.r} close={()=>B(null)} done={done}/>}
  {box?.type==='leave'&&<LeaveBox r={box.r} close={()=>B(null)} done={done}/>}
  {box?.type==='history'&&<HistoryBox r={box.r} finance={finance} close={()=>B(null)} done={done}/>}
  {box?.type==='upload'&&<UploadList week={week} close={()=>B(null)} saved={async(start:string,text:string)=>{B(null);if(start!==week){setWeek(start);setTimeout(()=>M(text),0)}else await done(text)}}/>}
 </>;
}

function PayBox({chosen,close,done}:any){
 const today=iso(new Date());
 const [f,F]=useState({mode:'Bank transfer',paid_on:today,paid_from:localStorage.getItem('fl-paid-from')||'YES BANK',utr:''});
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 return <div className="paybar"><div className="paybar-sum"><b>Record a payment already made: {inr(sum(chosen.map((r:any)=>r.payable)))}</b><small>{chosen.map((r:any)=>r.name).join(', ')}. FieldLedger does not send money.{chosen.length>1?' Use this for one bulk transfer with one reference. Otherwise tick one person at a time.':''}</small></div>
  <L label="How paid"><select value={f.mode} onChange={set('mode')}>{PAY_MODES.map((m:string)=><option key={m}>{m}</option>)}</select></L>
  <L label="Paid on"><input type="date" max={today} value={f.paid_on} onChange={set('paid_on')}/></L>
  <L label="Paid from"><input value={f.paid_from} onChange={set('paid_from')}/></L>
  <L label={REF_LABEL[f.mode]||'UTR'}><input value={f.utr} onChange={set('utr')}/></L>
  <Busy label="Save payment" disabled={!f.utr.trim()&&f.mode!=='Cash'} run={async()=>{const r=await api('weekly-fooding/pay',{...f,items:chosen.map((x:any)=>({id:x.id}))});await done(`Payment saved for ${people(r.count)}: ${inr(r.total)}.`)}}/><button className="textbtn" onClick={close}>Close</button></div>;
}

function EditDays({r,close,done}:any){
 const [f,F]=useState<any>({...Object.fromEntries(MEALS.flatMap(([k])=>[[k,r[k]],[k+'_days',String(r[k+'_days'])]])),other_cut:Number(r.other_cut)?r.other_cut:'',details:r.details});
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 const total=MEALS.reduce((a,[k])=>a+(Number(f[k])||0)*(Number(f[k+'_days'])||0),0);
 return <Modal title={r.name} sub={`Fooding ${weekLabel(r.week_start)}`} onClose={close}><div className="pad">
  <table className="dt wf-edit"><thead><tr><th>Meal</th><th>Days (0 to 7)</th><th>Rate ₹</th><th className="num">Amount</th></tr></thead><tbody>{MEALS.map(([k,label])=><tr key={k}><td>{label}</td>
   <td><input aria-label={label+' days'} inputMode="numeric" value={f[k+'_days']} onChange={set(k+'_days')}/></td><td><input aria-label={label+' rate'} inputMode="decimal" value={f[k]} onChange={set(k)}/></td><td className="num">{inr(String((Number(f[k])||0)*(Number(f[k+'_days'])||0)))}</td></tr>)}
   <tr><td colSpan={3}><b>Week total</b></td><td className="num"><b>{inr(String(total))}</b></td></tr></tbody></table>
  <div className="fields four"><L label="Other deduction ₹ (not leave)"><input inputMode="decimal" value={f.other_cut} onChange={set('other_cut')}/></L><L label="Details" wide><input value={f.details} onChange={set('details')} placeholder="For example: joined on Wednesday"/></L></div>
  {Number(r.leave_cut)>0&&<Note>Leave of {inr(r.leave_cut)} from an earlier week comes off by itself. Do not type it again here.</Note>}
  <p className="muted small">The changed rates are for this week only. To change them for every week, use the Fooding staff tab.</p>
  <Busy label="Save" run={async()=>{await api('weekly-fooding/items/'+r.id,{...f,version:r.version});await done(`${r.name} changed.`)}}/></div></Modal>;
}

/** Meals missed in a paid week. The amount comes off the next list by itself. */
function LeaveBox({r,close,done}:any){
 const [d,err]=useLoad<any>(`weekly-fooding/items/${r.id}/leave`,[r.id]);
 const [days,D]=useState<any[]>([]),[reason,R]=useState('');
 useEffect(()=>{if(d){D(d.days);R(d.reason)}},[d]);
 const total=d?days.reduce((a,x)=>a+d.meals.reduce((b:number,m:string)=>b+(x[m]?Number(d.rates[m]):0),0),0):0;
 const set=(i:number,patch:any)=>D(days.map((x,n)=>n===i?{...x,...patch}:x));
 return <Modal title={`Leave: ${r.name}`} sub={`Tick the meals missed in the week ${weekLabel(r.week_start)}. The amount comes off the next list by itself.`} onClose={close}><div className="pad"><ErrorText e={err}/>
  {d&&<><table className="dt wf-edit"><thead><tr><th>Day</th>{MEALS.filter(([k])=>d.meals.includes(k)).map(([k,label])=><th key={k}>{label} {inr(d.rates[k])}</th>)}<th>Whole day</th></tr></thead><tbody>{days.map((x,i)=><tr key={x.date}>
   <td>{new Date(x.date+'T12:00:00').toLocaleDateString('en-IN',{weekday:'short'})} {ddmmyyyy(x.date)}{x.locked&&<small>Already taken off an approved list</small>}</td>
   {MEALS.filter(([k])=>d.meals.includes(k)).map(([k,label])=><td key={k}><input type="checkbox" disabled={x.locked} aria-label={`${label} missed on ${ddmmyyyy(x.date)}`} checked={!!x[k]} onChange={e=>set(i,{[k]:e.target.checked})}/></td>)}
   <td><input type="checkbox" disabled={x.locked} aria-label={`Whole day missed on ${ddmmyyyy(x.date)}`} checked={d.meals.every((m:string)=>x[m])} onChange={e=>set(i,Object.fromEntries(d.meals.map((m:string)=>[m,e.target.checked])))}/></td></tr>)}</tbody></table>
  <L label="Reason (shown on the next list)"><input value={reason} onChange={e=>R(e.target.value)} placeholder="For example: on leave, went home"/></L>
  <p><b>To take off: {inr(String(total))}</b></p>
  <Busy label="Save leave" run={async()=>{const x=await api(`weekly-fooding/items/${r.id}/leave`,{days,reason});
   await done(!Number(x.total)?`Leave cleared for ${r.name}.`:Number(x.waiting)>0?`${inr(x.waiting)} for ${r.name} will come off the next list that is prepared.`:`${inr(x.total)} is taken off ${r.name}’s list of ${weekLabel(x.taken_week)}.`)}}/></>}</div></Modal>;
}

function HistoryBox({r,finance,close,done}:any){
 const [d,err]=useLoad<any>(`weekly-fooding/items/${r.id}/history`,[r.id]);
 const [reason,R]=useState('');
 return <Modal title={`History: ${r.name}`} sub={`Fooding ${weekLabel(r.week_start)}`} onClose={close} wide><div className="pad"><ErrorText e={err}/>
  {d?.payments.length>0&&<><h3>Payments</h3>{d.payments.map((p:any)=><div key={p.id} className="wf-pay"><b>{inr(p.amount)}</b> {ddmmyyyy(p.paid_on)} · {p.mode}{p.utr?' · '+p.utr:''}{p.paid_from?' · from '+p.paid_from:''} <span className={'pill '+(p.reversed?'red':'good')}>{p.reversed?'Cancelled':'Paid'}</span>
    {p.reversed?<small>Cancelled by {p.reversed_name}, {stamp(p.reversed)}: {p.reverse_reason}</small>:finance&&<div className="row gap wrap"><input aria-label="Reason for cancelling this payment" value={reason} onChange={e=>R(e.target.value)} placeholder="Reason, for example: returned by the bank"/><Busy cls="soft small" label="Cancel this payment" disabled={reason.trim().length<5} run={async()=>{await api(`weekly-fooding/payments/${p.id}/cancel`,{reason});await done(`Payment to ${r.name} cancelled. It stays in the history.`)}}/></div>}</div>)}</>}
  {d&&<DataTable search={false} rows={d.steps} empty="Nothing has happened to this row yet." cols={[{key:'time',label:'Time',render:(x:any)=>stamp(x.time)},{key:'actor',label:'By'},{key:'event',label:'What'},{key:'detail',label:'Details',render:(x:any)=><span className="wrapcell">{plainText(x.detail)}</span>}]}/>}</div></Modal>;
}

/** Read the office's own Excel list. Nothing is saved until the person has seen every row. */
function UploadList({week,close,saved}:any){
 const [file,F]=useState<File|null>(null),[d,D]=useState<any>(null),[start,St]=useState(''),[e,E]=useState(''),[busy,B]=useState(false);
 const send=async(f:File,commit:boolean,on='')=>{const data=new FormData();data.set('file',f);data.set('week_start',on);data.set('commit',String(commit));return api('weekly-fooding/upload',data)};
 const read=async(f:File|null,on='')=>{F(f);D(null);E('');if(!f)return;B(true);try{const x=await send(f,false,on);D(x);St(x.week_start)}catch(x:any){E(x.message);if(!on&&/Choose the week/.test(x.message))St(week)}finally{B(false)}};
 const TONES:any={Ready:'good',Hold:'red','No days':'grey','Not used':'amber'};
 return <Modal wide title="Upload fooding list (Excel)" sub="Use your present fooding format. Amounts are worked out again from days × rate, so a wrong formula in the file does no harm." onClose={close}><div className="pad">
  <div className="row gap wrap"><L label="Fooding list (.xlsx)"><input type="file" accept=".xlsx" onChange={x=>read(x.target.files?.[0]||null)}/></L>
   {start&&<L label="Week starting (Monday)"><input type="date" value={start} onChange={x=>{St(x.target.value);if(file&&x.target.value)read(file,x.target.value)}}/></L>}</div>
  {busy&&<p role="status">Reading the list…</p>}<ErrorText e={e}/>
  {d&&<><Note kind={d.mismatches?'warn':'info'}>Week {weekLabel(d.week_start)}: {people(d.counts.Ready)} ready, {inr(d.total)} payable.{d.counts.Hold?` ${people(d.counts.Hold)} on hold.`:''}{d.counts['No days']?` ${d.counts['No days']} with no days: not saved.`:''}{d.counts['Not used']?` ${d.counts['Not used']} not used: see the reason.`:''}{d.mismatches?` In ${d.mismatches} row${d.mismatches===1?'':'s'} the meal rates do not add up to the daily rate in the remark.`:''}</Note>
   <DataTable search={d.rows.length>12} rows={d.rows.map((x:any)=>({...x,id:x.row}))} cols={[{key:'row',label:'Row',num:true},{key:'name',label:'Name',render:(x:any)=><><b>{x.name}</b><small>{x.ulb}</small></>},{key:'person',label:'Staff list'},{key:'coordinator',label:'Coordinator'},
    {key:'days',label:'Days × rate',render:(x:any)=><span className="wf-meals">{MEALS.filter(([k])=>Number(x[k])||x[k+'_days']).map(([k,label])=><span key={k}><i>{label}</i> {x[k+'_days']} × {inr(x[k])}</span>)}</span>},{key:'gross',label:'Week total',money:true},{key:'cut',label:'Less',render:(x:any)=>Number(x.cut)?'− '+inr(x.cut):'—',num:true},{key:'payable',label:'Payable',money:true},
    {key:'result',label:'Result',render:(x:any)=><><span className={'pill '+TONES[x.result]}>{x.result}</span>{[...x.problems,...x.warnings].map((w:string)=><small key={w} className={x.problems.includes(w)?'fs-red':'warn'}>{w}</small>)}</>}]}/>
   <div className="row gap mt"><Busy label={`Save ${people(d.save)} as draft`} disabled={!d.save} run={async()=>{await send(file!,true,d.week_start);await saved(d.week_start,`${people(d.save)} saved as draft for ${weekLabel(d.week_start)}. Check them, then send to the coordinators.`)}}/><button className="soft" onClick={close}>Close without saving</button></div></>}
 </div></Modal>;
}

/** Only the people on this list get fooding. */
export function FoodingStaff({user}:any){
 const finance=['Accounts','Signatory'].includes(user?.role);
 const [old,O]=useState(false),[edit,E]=useState<any>(null),[msg,M]=useState('');
 const [d,err,load]=useLoad<any>('weekly-fooding/staff?archived='+old,[old]);
 const saved=async(text:string)=>{E(null);M(text);await load()};
 return <Section title="Fooding staff" sub="Only the people on this list get weekly fooding. Each person has their own meal rates, coordinator and bank account." actions={finance&&<><label className="wf-all"><input type="checkbox" checked={old} onChange={e=>O(e.target.checked)}/> Show people taken off</label><button className="primary" onClick={()=>{M('');E({})}}><Plus size={14}/>Add person</button></>}>
  <ErrorText e={err}/>{msg&&<p className="wb-note" role="status">{msg}</p>}
  {edit&&<StaffForm key={edit.id||'new'} s={edit} coordinators={d?.coordinators||[]} close={()=>E(null)} saved={saved}/>}
  {d&&<DataTable rows={d.items} empty="Nobody is on the fooding staff list yet. Add people here, or upload your Excel fooding list on the Weekly list tab." cols={[
   {key:'name',label:'Name',render:(r:any)=><><b>{r.name}</b><small>{[r.unit,r.ulb,r.phone].filter(Boolean).join(' · ')}</small>{r.archived&&<span className="pill grey">Taken off</span>}</>},{key:'pcs_name',label:'Coordinator'},
   {key:'breakfast',label:'Breakfast',money:true},{key:'lunch',label:'Lunch',money:true},{key:'dinner',label:'Dinner',money:true},{key:'per_day',label:'Per day',num:true,render:(r:any)=><b>{inr(r.per_day)}</b>},
   {key:'leave_due',label:'Leave still to take off',num:true,render:(r:any)=>Number(r.leave_due)?inr(r.leave_due):'—'},
   ...(finance?[{key:'holder',label:'Bank account',render:(r:any)=>r.last_four&&!r.bank_archived?<>{r.holder}<small>{r.bank} ····{r.last_four}</small></>:<span className="pill red">Missing</span>},
    {key:'go',label:'',render:(r:any)=><span className="row gap wrap">{!r.archived&&<button className="soft small" onClick={()=>{M('');E(r)}}>Change</button>}<Busy cls="textbtn small" label={r.archived?'Put back':'Take off list'} confirm={r.archived?undefined:`Take ${r.name} off the fooding staff list? Old weeks and payments stay as they are.`} run={async()=>{await api('weekly-fooding/staff/'+r.id,{archived:!r.archived});await saved(`${r.name} ${r.archived?'put back on':'taken off'} the list.`)}}/></span>}]:[])]}/>}
 </Section>;
}

function StaffForm({s,coordinators,close,saved}:any){
 const [f,F]=useState<any>({name:'',unit:'',ulb:'',phone:'',breakfast:'50',lunch:'100',dinner:'100',...s,pcs:s.pcs||'',beneficiary:s.beneficiary||''});
 const [banks,,reload]=useLoad<any[]>('bank-details',[]);const [adding,A]=useState(false);
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 const first=f.name.trim().toLowerCase();
 const list=(banks||[]).filter(b=>!b.archived||b.id===f.beneficiary).sort((a,b)=>Number(String(b.employee_name||b.name).toLowerCase()===first)-Number(String(a.employee_name||a.name).toLowerCase()===first));
 return <div className="wf-ask wf-staff"><h3>{s.id?`Change ${s.name}`:'Add a person who gets fooding'}</h3>
  <div className="fields four"><L label="Name"><input value={f.name} onChange={set('name')}/></L><L label="ULB / place"><input value={f.ulb} onChange={set('ulb')}/></L><L label="Unit"><input value={f.unit} onChange={set('unit')} placeholder="Company or unit"/></L><L label="Coordinator"><select value={f.pcs} onChange={set('pcs')}><option value="">Select…</option>{coordinators.map((c:any)=><option key={c.id} value={c.id}>{c.name}</option>)}</select></L>
   {MEALS.map(([k,label])=><L key={k} label={`${label} rate ₹ (0 if not given)`}><input inputMode="decimal" value={f[k]} onChange={set(k)}/></L>)}<L label="Phone"><input value={f.phone} onChange={set('phone')}/></L></div>
  <div className="row gap wrap"><L label="Bank account"><select value={f.beneficiary} onChange={set('beneficiary')}><option value="">Not added yet</option>{list.map(b=><option key={b.id} value={b.id}>{bankLabel(b)}</option>)}</select></L><button className="soft small" onClick={()=>A(!adding)}><Plus size={13}/>New bank details</button></div>
  {adding&&<BankForm person="staff member" initial={{employee_name:f.name,ulb:f.ulb,source:'Field supervisor'}} cancel={()=>A(false)} onSaved={async(id:number)=>{A(false);await reload();F({...f,beneficiary:id})}}/>}
  <div className="row gap mt"><Busy label="Save person" run={async()=>{const {name,ulb,unit,phone,breakfast,lunch,dinner}=f;await api('weekly-fooding/staff'+(s.id?'/'+s.id:''),{name,ulb,unit,phone,breakfast,lunch,dinner,pcs:f.pcs||null,beneficiary:f.beneficiary||null});await saved(`${name} saved.`)}}/><button className="textbtn" onClick={close}>Close</button></div></div>;
}
