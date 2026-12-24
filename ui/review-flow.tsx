import React,{useEffect,useState} from 'react';
import {Bell,Check,Download,MessageSquareWarning,Plus,X} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,ddmmyyyy,inr,Signed} from './workbench';
import {BankForm,bankLabel} from './bank';
import {STAGE} from './hub';

/* Checking stages, remarks, notices, the coordinator's view, the review timeline and the wage registers
   (entry books, back-dated plates), from the Dec 2026 process sheet. */

/** A stored time (UTC) shown in Indian time, e.g. 16/11/2026 10:30 am. */
export const when=(d?:string|null)=>{if(!d)return '—';const s=String(d);if(s.length<=10)return ddmmyyyy(s);const t=new Date(s);if(isNaN(t.getTime()))return ddmmyyyy(s);
 return t.toLocaleString('en-IN',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:true,timeZone:'Asia/Kolkata'}).replace(',','')};
const period=(r:any)=>`${ddmmyyyy(r.period_from)} to ${ddmmyyyy(r.period_to)}`;
export function CompanyQrAmount({line,category}:any){
 const paid=/company/i.test(line.payment_mode||'')?line.amounts[category]:line.details?.category_qr?.[category];
 return Number(paid)>0?<small style={{display:'block',color:'#11675b',whiteSpace:'nowrap'}}>Company QR {inr(paid)}</small>:line.details?.category_modes?.[category]?<small style={{display:'block'}}>{line.details.category_modes[category]}</small>:null;
}

const STAGE_HELP:any={'First check':'Accounts checks the sheet against the bills and the field data.','Second check':'A second person in Accounts checks it again.','Coordinator review':'The coordinator reviews it, or Accounts records what the coordinator said.','Signatory approval':'The authorised signatory approves it for payment.'};
const KIND_TONE:any={Hold:'red',Pending:'amber','Rate change':'amber','Deduction to make':'amber','Reverse a deduction':'amber',Query:'blue',Other:'grey'};
const late=(t:any)=>t&&t.late?<span className="pill red">Late: {t.working_days} working days</span>:t?<span className="pill grey">{t.working_days} working day{t.working_days===1?'':'s'} so far</span>:null;

/** The checking stages of one sheet, what to do next, and its remarks. Shown on a sheet once it is sent for checking. */
export function ReviewPanel({entity,id,user,changed}:any){
 const [d,err,load]=useLoad<any>(`review/${entity}/${id}`,[id]);
 const [note,N]=useState(''),[e,E]=useState('');
 const [edits,edit]=useState<any>({}),[decision,decide]=useState('');
 const [editing,showEditor]=useState(false);
 if(err)return <ErrorText e={err}/>;if(!d)return null;
 const at=d.stage;const coord=at==='Coordinator review';
 const own=user?.role==='PCS';
 const recheck=Object.keys(d.proposal||{}).length>0;
 const change=(line:any,patch:any)=>edit({...edits,[line.id]:{...edits[line.id],...patch}});
 const doStep=async()=>{E('');try{await api(`review/${entity}/${id}/step`,{stage:at,note,version:d.sheet.version,edits,decision});N('');edit({});decide('');showEditor(false);await load();changed&&await changed()}catch(x:any){E(x.message)}};
 return <div className="panel pad rv-panel">
  <div className="row spread"><h3 style={{margin:0}}>Checking</h3>{at&&late(d.timing)}</div>
  <ol className="rv-steps">{d.stages.map((s:any)=><li key={s.stage} className={s.done?'done':s.current?'now':''}>
   <b>{s.done?<Check size={13}/>:null} {s.stage}</b>
   <small>{s.done?(s.stage==='Signatory approval'?`Approved ${when(s.at)}`:`${s.by}${s.on_behalf?' for '+s.on_behalf:''}${s.at?' · '+when(s.at):''}`):s.current?'Waiting':'Not yet'}</small>
   {s.done&&s.note&&s.stage!=='Signatory approval'&&<small className="muted">“{s.note}”</small>}</li>)}</ol>
  {at&&<p className="muted small" style={{margin:'6px 0'}}>{at==='Second check'&&d.can?.single_checker_test?'Local testing: you can complete the second check with the same login.':STAGE_HELP[at]} {at==='Signatory approval'&&d.open_remarks>0?`${d.open_remarks} remark(s) must be closed first.`:''}</p>}
  {d.editable?.length>0&&<div className="wb-grid">
   {recheck?<><Note>The PC proposed deductions. Both checks must review the amounts before final approval.</Note>
    <L label="Deduction decision"><select value={decision} onChange={e=>decide(e.target.value)}>
     <option value="">Choose deductions…</option><option value="pc">Use PC deductions</option>
     <option value="accounts">Use original Accounts deductions</option><option value="custom">Keep or edit current deductions</option>
    </select></L></>:<button className="soft" onClick={()=>showEditor(!editing)}>{editing?'Collapse edits':coord?'Propose deductions':'Edit expense lines'}</button>}
   {(editing||recheck)&&<><p className="small">{coord?'Changing deductions returns the sheet to first and second check, then final approval.':'Edits are saved when you complete this check.'}</p>
    <div style={{overflowX:'auto'}}><table><thead><tr><th>Date / description</th><th>Category</th><th>Claimed ₹</th>{recheck&&<><th>Original cut</th><th>PC cut</th></>}<th>Deduction ₹</th></tr></thead>
    <tbody>{d.editable.map((line:any)=>{
     const patch=edits[line.id]||{};
     const proposal=d.proposal[line.id];
     const fixed=proposal&&decision!=='custom';
     const cuts=(fixed&&proposal[decision])||patch.cuts||line.cuts;
     return Object.keys(line.amounts).map((category,i)=><tr key={line.id+category}>
      <td>{i===0&&<>{ddmmyyyy(line.date)}{coord?line.description:<input aria-label="Description" value={patch.description??line.description} onChange={e=>change(line,{description:e.target.value})}/>}</>}</td>
      <td>{category}<CompanyQrAmount line={line} category={category}/></td><td>{coord?line.amounts[category]:<input aria-label={category+' claimed'} type="number" min="0" step="0.01" value={(patch.amounts||line.amounts)[category]} onChange={e=>change(line,{amounts:{...line.amounts,...patch.amounts,[category]:e.target.value}})}/>}</td>
      {recheck&&<><td>{proposal?proposal.accounts[category]||0:'—'}</td><td>{proposal?proposal.pc[category]||0:'—'}</td></>}
      <td><input aria-label={category+' deduction'} type="number" min="0" step="0.01" disabled={!!fixed} value={cuts[category]??''} placeholder="0" onChange={e=>change(line,{cuts:{...cuts,[category]:e.target.value}})}/></td>
     </tr>)
    })}</tbody></table></div></>}
  </div>}
  {d.can.check&&<div className="row gap wrap"><button className="primary" onClick={doStep}><Check size={14}/>Mark {at.toLowerCase()} done</button>
   <span className="muted small">To note what you checked, add a remark of the kind “{d.kinds[0]}” below before pressing this.</span></div>}
  {d.can.coordinator&&<><div className="row gap wrap">
   <input className="grow" value={note} onChange={x=>N(x.target.value)} placeholder={own?'What you checked (required)':`What ${d.sheet.coordinator_name||'the coordinator'} said, e.g. checked on call, OK (required)`} aria-label="Coordinator's review"/>
   <button className="primary" onClick={doStep}>{own?'Mark coordinator review done':`Record ${d.sheet.coordinator_name||'coordinator'}'s review`}</button>
  </div><p className="muted small rv-help">This is the coordinator's answer for the record. It is saved with the review stage and does not print on the sheet.</p></>}
  {d.can.why_not&&<Note kind="warn">{d.can.why_not}</Note>}
  <ErrorText e={e}/>
  <Remarks d={d} entity={entity} id={id} user={user} reload={async()=>{await load();changed&&await changed()}}/>
 </div>;
}

function Remarks({d,entity,id,user,reload}:any){
 const [form,F]=useState<any>(null),[reply,R]=useState<any>({}),[e,E]=useState('');
 const run=async(path:string,body:any)=>{E('');try{await api(path,body);F(null);R({});await reload()}catch(x:any){E(x.message)}};
 const NOTE=d.kinds[0];
 const notes=d.remarks.filter((r:any)=>r.status==='Note');
 const open=d.remarks.filter((r:any)=>r.status!=='Closed'&&r.status!=='Note'),closed=d.remarks.filter((r:any)=>r.status==='Closed');
 const isNote=form?.kind===NOTE;
 const noteItem=(r:any)=><div key={r.id} className="rv-remark closed"><div className="row gap wrap"><span className="pill good"><Check size={12}/>Checked</span>{r.stage&&<b className="small">{r.stage}</b>}{r.row_ref&&<b className="small">{r.row_ref}</b>}<span className="muted small">{r.by_name} · {when(r.at)}</span></div><p>{r.text}</p></div>;
 const fin=['Accounts','Signatory'].includes(user?.role);
 const item=(r:any)=><div key={r.id} className={'rv-remark '+(r.status==='Closed'?'closed':'')}>
  <div className="row gap wrap"><span className={'pill '+(KIND_TONE[r.kind]||'grey')}>{r.kind}</span>{r.row_ref&&<b className="small">{r.row_ref}</b>}<span className="muted small">{r.by_name} · {when(r.at)}</span>{r.status!=='Open'&&<span className={'pill '+(r.status==='Closed'?'good':'blue')}>{r.status==='Closed'?'Closed':'Answered'}</span>}</div>
  <p>{r.text}</p>
  {r.reply&&<p className="rv-reply"><b>Answer:</b> {r.reply} <span className="muted small">· {r.reply_name}, {when(r.reply_at)}</span></p>}
  {r.status==='Closed'&&<p className="muted small">Closed by {r.closed_name} {when(r.closed_at)}{r.close_note?': '+r.close_note:''}</p>}
  {r.status!=='Closed'&&<div className="row gap wrap">
   {fin&&<><input className="grow" value={reply[r.id]||''} onChange={x=>R({...reply,[r.id]:x.target.value})} placeholder="Type the answer" aria-label="Answer"/><button className="soft small" onClick={()=>run(`review/remarks/${r.id}/reply`,{text:reply[r.id]||''})}>Answer</button></>}
   {(user?.role==='Signatory'||user?.id===r.person)&&<button className="soft small" onClick={()=>run(`review/remarks/${r.id}/close`,{})}><Check size={13}/>Close remark</button>}
  </div>}
 </div>;
 return <div className="rv-remarks">
  <div className="row spread"><h4 style={{margin:'14px 0 6px'}}>Remarks {open.length>0&&<span className="pill amber">{open.length} open</span>}</h4>
   {d.can.remark&&!form&&<button className="soft small" onClick={()=>F({kind:NOTE,text:'',row_ref:''})}><Plus size={13}/>Add a remark</button>}</div>
  {!form&&<p className="muted small rv-help" style={{marginTop:0}}>Use a remark to note what you checked, or to raise a problem (query, hold, rate change, deduction). A problem shows as a notice and must be closed before approval; a “checked” note does not.</p>}
  {form&&<div className="fields rv-form">
   <L label="Kind"><select value={form.kind} onChange={x=>F({...form,kind:x.target.value})}>{d.kinds.map((k:string)=><option key={k}>{k}</option>)}</select></L>
   <L label="Row (optional)"><input value={form.row_ref} onChange={x=>F({...form,row_ref:x.target.value})} placeholder="e.g. 12/11 auto, or Rajesh"/></L>
   <L label={isNote?'What you checked':'Remark'} wide><input value={form.text} onChange={x=>F({...form,text:x.target.value})} placeholder={isNote?'e.g. Bills matched with Tracko km':"e.g. Hold Aman's payment until the book is received"}/></L>
   <p className="muted small rv-help" style={{gridColumn:'1/-1',margin:0}}>{isNote?`Saved against ${d.stage?d.stage.toLowerCase():'this sheet'} in the history. No notice is sent and it does not stop approval.`:'Sends a notice to everyone. The sheet cannot be approved until this remark is answered and closed.'}</p>
   <div className="row gap"><button className="primary small" onClick={()=>run(`review/${entity}/${id}/remarks`,form)}>{isNote?'Save note':'Save remark'}</button><button className="textbtn small" onClick={()=>F(null)}>Cancel</button></div>
  </div>}
  {open.map(item)}
  {!open.length&&!form&&<p className="muted small">No open remarks.</p>}
  {notes.length>0&&<><h4 style={{margin:'12px 0 6px'}}>What was checked</h4>{notes.map(noteItem)}</>}
  {closed.length>0&&<details><summary className="muted small">Closed remarks ({closed.length})</summary>{closed.map(item)}</details>}
  <ErrorText e={e}/>
 </div>;
}

/** Narration and faulty-bill mark for one expense line. Allowed at any step; amounts never change here. */
export function LineTools({l,canWrite,changed,status}:any){
 const [mode,M]=useState(''),[text,T]=useState(''),[e,E]=useState('');
 const d=l.details||{};
 const save=async()=>{E('');try{if(mode==='narration')await api(`review/expense-line/${l.id}/narration`,{text});else if(mode==='faulty')await api(`review/expense-line/${l.id}/faulty`,{reason:text});M('');await changed()}catch(x:any){E(x.message)}};
 const hint=(Object.keys(l.amounts||{})[0]||'');
 const ph:any={Petrol:'From – to, km, vehicle',Travelling:'From – to, bus/train, ticket no.',Courier:'Sent to, docket no.',Auto:'From – to, km'};
 return <div className="rv-linetools">
  {d.narration&&<small><b>Narration:</b> {d.narration}</small>}
  {d.bill_faulty&&(()=>{const cut=Object.values(d.cuts||{}).reduce((a:number,v:any)=>a+Number(v||0),0);const left=Number(l.total||0)-cut;
   return <small className="fs-red"><b>Faulty bill:</b> {d.bill_faulty.reason} ({d.bill_faulty.by}, {ddmmyyyy(d.bill_faulty.date)}). {left>0?<b>₹{left} held: not paid until a checker decides.</b>:<b>Not paid (cut).</b>}</small>})()}
  {canWrite&&!mode&&<span className="row gap"><button className="textbtn small" onClick={()=>{M('narration');T(d.narration||'')}}>{d.narration?'Edit narration':'Narration'}</button>
   {d.bill_faulty?<><button className="textbtn small" title="The bill is acceptable: the held amount is paid with the sheet" onClick={async()=>{try{await api(`review/expense-line/${l.id}/faulty`,{faulty:false});await changed()}catch(x:any){E(x.message)}}}>Bill is fine now (pay it)</button>
    {['Draft','Submitted',undefined,''].includes(status)&&Number(l.total||0)-Object.values(d.cuts||{}).reduce((a:number,v:any)=>a+Number(v||0),0)>0&&<button className="textbtn danger small" title="Cut this whole line: the amount is not paid" onClick={async()=>{if(!window.confirm(`Don't pay this bill? The whole line (₹${l.total}) is cut from the sheet, with the reason "${d.bill_faulty.reason}".`))return;try{await api(`review/expense-line/${l.id}/faulty`,{action:'cut'});await changed()}catch(x:any){E(x.message)}}}>Don't pay this bill</button>}</>
    :['Draft','Submitted',undefined,''].includes(status)?<button className="textbtn small" title="Holds this bill's amount until a checker decides" onClick={()=>{M('faulty');T('')}}>Mark bill faulty</button>:null}</span>}
  {mode&&<span className="row gap"><input value={text} onChange={x=>T(x.target.value)} placeholder={mode==='faulty'?'What is wrong, e.g. date overwritten, no stamp':(ph[hint]||'Narration for this line')} style={{minWidth:220}} autoFocus/>
   <button className="primary small" onClick={save}>Save</button><button className="textbtn small" onClick={()=>M('')}>Cancel</button></span>}
  <ErrorText e={e}/>
 </div>;
}

/** When the sheet was received, and the narration / remark at the foot of the final sheet. */
export function SheetFacts({s,id,canWrite,changed}:any){
 const [ed,Ed]=useState(''),[v,V]=useState(''),[e,E]=useState('');
 const toLocal=(iso:string)=>{if(!iso)return '';const t=new Date(iso);if(isNaN(t.getTime()))return iso.length===10?iso+'T10:00':'';const p=new Date(t.getTime()+330*60000);return p.toISOString().slice(0,16)};
 const save=async()=>{E('');try{if(ed==='received')await api(`review/expense/${id}/received`,{received_at:v});else await api(`review/expense/${id}/final-remark`,{text:v});Ed('');await changed()}catch(x:any){E(x.message)}};
 return <div className="rv-facts">
  <div><span className="muted small">Sheet received in office</span>{ed==='received'?<span className="row gap"><input type="datetime-local" value={v} onChange={x=>V(x.target.value)}/><button className="primary small" onClick={save}>Save</button><button className="textbtn small" onClick={()=>Ed('')}>Cancel</button></span>
   :<span><b>{s.received_at?when(s.received_at):s.submitted_on?ddmmyyyy(s.submitted_on)+' (time not recorded)':'Not recorded'}</b>{canWrite&&<button className="textbtn small" onClick={()=>{Ed('received');V(toLocal(s.received_at||s.submitted_on||''))}}>{s.received_at?'Change':'Record date and time'}</button>}</span>}</div>
  <div className="grow"><span className="muted small">Narration at the foot of the sheet (deductions made, instructions received)</span>{ed==='remark'?<span className="row gap"><input className="grow" value={v} onChange={x=>V(x.target.value)} placeholder="e.g. ₹200 deducted on instruction of Nilesh sir (call 12/11)"/><button className="primary small" onClick={save}>Save</button><button className="textbtn small" onClick={()=>Ed('')}>Cancel</button></span>
   :<span><b>{s.final_remark||'None'}</b>{canWrite&&<button className="textbtn small" onClick={()=>{Ed('remark');V(s.final_remark||'')}}>{s.final_remark?'Change':'Write narration'}</button>}</span>}
   <small className="muted small block rv-help">Prints at the foot of the sheet and goes into the Excel.</small></div>
  <ErrorText e={e}/>
 </div>;
}

/** Bell at the top of every screen: open remarks, sheets waiting for you, and late reviews. */
export function NoticeBell({user,open}:any){
 const [d,,load]=useLoad<any>(user&&['Accounts','Signatory','PCS','Auditor'].includes(user.role)?'review/notices':null,[user?.id]);
 const [show,S]=useState(false);
 useEffect(()=>{const t=setInterval(()=>load(),60000);return()=>clearInterval(t)},[user?.id]);
 if(!d)return null;
 const n=d.count;
 return <><button className={'soft small rv-bell'+(n?' hot':'')} onClick={()=>{load();S(true)}} title="Notices: remarks and sheets waiting"><Bell size={15}/>{n>0?`${n} notice${n===1?'':'s'}`:'Notices'}</button>
  {show&&<Modal wide title="Notices" sub="Coordinators’ fooding decisions, open remarks on sheets, sheets waiting for you, and checks taking longer than 3 working days (Sundays and holidays are not counted)." onClose={()=>S(false)}>
   <div className="pad">{d.items.length?d.items.map((i:any,k:number)=><button key={k} className={'rv-notice '+i.type+(i.mine?' mine':'')} onClick={async()=>{S(false);if(i.notice)await api(`weekly-fooding/notices/${i.notice}/seen`,{}).catch(()=>{});open(i.entity,i.id);load()}}>
    {i.type==='remark'?<MessageSquareWarning size={17}/>:<Bell size={17}/>}
    <span><b>{i.title}</b> <span className="muted small">{period(i)}</span><br/>
     {i.type==='fooding'?<><span className={'pill '+(i.kind==='On hold'?'red':i.kind==='Approved'?'good':'blue')}>{i.kind}</span> {i.text}{i.note&&<><br/><span className="small">“{i.note}”</span></>}{i.at&&<span className="muted small"> {when(i.at)}</span>}</>:i.type==='remark'?<><span className={'pill '+(KIND_TONE[i.kind]||'grey')}>{i.kind}</span> {i.row_ref?<b>{i.row_ref}: </b>:null}{i.text} <span className="muted small">— {i.by_name}, {when(i.at)}</span>{i.reply&&<><br/><span className="small">Answer: {i.reply}</span></>}{i.action&&<><br/><b className="small">{i.action}</b></>}</>
      :<>{i.stage==='Not sent for checking'?'Received but not sent for checking':`Waiting for ${i.stage.toLowerCase()}`}{i.by?` (${i.by})`:''} · {i.working_days} working day{i.working_days===1?'':'s'}{i.late?<span className="pill red">Late</span>:null}{i.mine&&!i.late?<span className="pill blue">Your turn</span>:null}</>}
    </span></button>):<p className="muted">Nothing needs attention.</p>}</div>
  </Modal>}</>;
}

/** Sheets being checked. For a coordinator, only their sheets; this is their main page. */
export function ReviewDesk({user,open}:any){
 const [d,err,load]=useLoad<any>('review/waiting');
 const [sum,Sum]=useState<any>(null);
 const [money]=useLoad<any>(user&&user.role!=='PCS'?'supervisor-expenses?summary=true':null,[user?.id]);
 if(err)return <ErrorText e={err}/>;
 const pcs=user?.role==='PCS';
 const amountOf=(r:any)=>r.entity==='fs_expense_sheet'?money?.items?.find((x:any)=>x.id===r.id)?.net_payable:r.amount;
 return <Section title={pcs?'Your team’s sheets':'Sheets being checked'} sub={pcs?'Who has each sheet of your team now. The ones marked “Your turn” need you: open it, add a remark or mark your review done.':'Every sheet sent for checking, with the stage it is at and how long it has waited. Each stage should be done within 3 working days.'} actions={<Reload load={load}/>}>
  <DataTable rows={(d?.items||[]).map((r:any)=>({...r,key:r.entity+r.id}))} empty={pcs?'Nothing is waiting for your review.':'No sheet is being checked right now.'} onRow={(r:any)=>pcs?Sum(r):open(r.entity,r.id)}
   cols={[{key:'title',label:'Sheet',render:(r:any)=><><b>{r.title}</b><small className="muted"> {period(r)}</small></>},
    {key:'stage',label:'Now at',render:(r:any)=><>{STAGE[r.stage]||r.stage}{r.mine&&<> <span className="pill amber">Your turn</span></>}</>},
    ...(pcs?[]:[{key:'amount',label:'Amount',num:true,render:(r:any)=>inr(amountOf(r))}]),
    {key:'working_days',label:'Waiting',num:true,render:(r:any)=><>{r.working_days} day{r.working_days===1?'':'s'}{r.late&&<span className="pill red">Late</span>}</>},
    {key:'open_remarks',label:'Open remarks',num:true,render:(r:any)=>r.open_remarks?<span className="pill amber">{r.open_remarks}</span>:'—'}]}/>
  {sum&&<SheetSummary entity={sum.entity} id={sum.id} user={user} close={()=>{Sum(null);load()}}/>}
 </Section>;
}

/** A read-only summary of a sheet with its checking panel, for coordinators (who cannot open the full sheet). */
export function SheetSummary({entity,id,user,close}:any){
 const [d,err,load]=useLoad<any>(`review/${entity}/${id}/summary`,[id]);
 return <Modal wide title={d?d.sheet.title:'Sheet'} sub={d?`${period(d.sheet)}${d.sheet.ulb?' · '+d.sheet.ulb:''}`:''} onClose={close}>
  <div className="pad">{err?<ErrorText e={err}/>:!d?'Loading…':<>
   <ReviewPanel entity={entity} id={id} user={user} changed={load}/>
   {d.kind==='Wages'?<DataTable search={false} rows={d.items} cols={[{key:'row',label:'Worker / team'},{key:'name',label:'Paid to'},{key:'work',label:'Work'},{key:'rate',label:'Rate',money:true},{key:'amount',label:'Amount',money:true},{key:'remarks',label:'Remarks'}]}/>
    :<DataTable search={false} rows={d.items} cols={[{key:'date',label:'Date',date:true},{key:'description',label:'Description'},{key:'heads',label:'Heads'},{key:'amount',label:'Amount',money:true},{key:'cut',label:'Cut',money:true},{key:'narration',label:'Narration',render:(r:any)=><>{r.narration||'—'}{r.faulty&&<small className="fs-red"> Faulty bill: {r.faulty}</small>}</>}]}/>}
   <div className="fs-sum mt"><div><span>Total</span><b>{inr(d.total)}</b></div>{d.kind==='Expenses'&&<><div><span>Deductions</span><b>{inr(d.deductions)}</b></div><div><span>Advance / QR / old balance</span><b>{inr(String(Number(d.advance)+Number(d.company_qr)+Number(d.old_balance)))}</b></div>{Number(d.held)>0&&<div><span>Held</span><b>{inr(d.held)}</b></div>}{Number(d.released)>0&&<div><span>Held amount released</span><b>+ {inr(d.released)}</b></div>}<div className="fs-pay"><span>{Number(d.net_payable)<0?'Supervisor owes (minus)':'Payable'}</span><b><Signed v={d.net_payable}/></b></div></>}</div>
   {d.final_remark&&<Note>Narration: {d.final_remark}</Note>}
  </>}</div>
 </Modal>;
}

/** When each sheet was received, sent, checked, approved and paid. */
export function ReviewTimeline(){
 const [kind,K]=useState(''),[from,Fr]=useState(''),[to,To]=useState('');
 const q=new URLSearchParams({kind,start:from,end:to}).toString();
 const [d,err,load]=useLoad<any>('review/timeline?'+q,[q]);
 const st=(r:any,k:string)=>r[k]?<>{when(r[k].at)}<small className="muted"> {r[k].by}</small></>:'—';
 return <Section title="Review timeline" sub="When each sheet was received, sent for checking, checked, approved and paid. Working days leave out Sundays and holidays; more than 3 is shown in red."
  actions={<><a className="soft small" href={'/api/review/timeline.xlsx?'+q}><Download size={14}/>Download Excel</a><Reload load={load}/></>}>
  <div className="fields six"><L label="Type"><select value={kind} onChange={e=>K(e.target.value)}><option value="">Wages and expenses</option><option>Wages</option><option>Expenses</option></select></L>
   <L label="Period from"><input type="date" value={from} onChange={e=>Fr(e.target.value)}/></L><L label="Period to"><input type="date" value={to} onChange={e=>To(e.target.value)}/></L></div>
  <ErrorText e={err}/>
  <DataTable rows={(d?.items||[]).map((r:any)=>({...r,key:r.entity+r.id}))} empty="No sheets in this period."
   cols={[{key:'who',label:'Sheet',render:(r:any)=><><b>{r.kind}</b> · {r.who}<small className="muted"> {period(r)}</small></>},
    {key:'received',label:'Received',render:(r:any)=>when(r.received)},
    {key:'sent',label:'Sent for checking',render:(r:any)=><>{when(r.sent)}{r.days_to_send!=null&&<small className={r.days_to_send>3?'fs-red':'muted'}> {r.days_to_send} working day(s)</small>}</>},
    {key:'First check',label:'First check',render:(r:any)=>st(r,'First check')},{key:'Second check',label:'Second check',render:(r:any)=>st(r,'Second check')},
    {key:'Coordinator review',label:'Coordinator',render:(r:any)=>st(r,'Coordinator review')},
    {key:'approved',label:'Approved',render:(r:any)=><>{when(r.approved)}{r.days_to_approve!=null&&<small className={r.days_to_approve>9?'fs-red':'muted'}> {r.days_to_approve} working day(s) in checking</small>}</>},
    {key:'paid_on',label:'First paid',render:(r:any)=>ddmmyyyy(r.paid_on)},{key:'status',label:'Now',render:(r:any)=>r.stage||r.status}]}/>
 </Section>;
}

/** Holidays and leave, which the 3-working-day limit does not count. */
export function Holidays({user,people}:any){
 const [d,err,load]=useLoad<any>('review/holidays');
 const [f,F]=useState({day:'',to:'',name:'',person:''}),[e,E]=useState('');
 const fin=['Accounts','Signatory'].includes(user?.role);
 const add=async()=>{E('');try{await api('review/holidays',{...f,person:f.person?Number(f.person):null});F({day:'',to:'',name:'',person:''});load()}catch(x:any){E(x.message)}};
 return <Section title="Holidays and leave" sub="Days that do not count towards the 3-working-day limit. Sundays never count. Leave of a coordinator counts only for their own reviews.">
  {fin&&<div className="fields six"><L label="From"><input type="date" value={f.day} onChange={x=>F({...f,day:x.target.value})}/></L><L label="To (optional)"><input type="date" value={f.to} onChange={x=>F({...f,to:x.target.value})}/></L>
   <L label="Holiday name"><input value={f.name} onChange={x=>F({...f,name:x.target.value})} placeholder="e.g. Diwali"/></L>
   <L label="Or: who is on leave"><select value={f.person} onChange={x=>F({...f,person:x.target.value})}><option value="">Holiday for everyone</option>{(people||[]).filter((p:any)=>['PCS','Accounts','Signatory'].includes(p.role)).map((p:any)=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L>
   <div className="row" style={{alignItems:'end'}}><button className="primary" onClick={add}><Plus size={14}/>Add</button></div></div>}
  <ErrorText e={e||err}/>
  <DataTable search={false} rows={d?.items||[]} empty="No holidays or leave entered." cols={[{key:'day',label:'Date',date:true},{key:'name',label:'Holiday'},{key:'person_name',label:'On leave',render:(r:any)=>r.person_name||'Everyone'},
   {key:'id',label:'',render:(r:any)=>fin?<button className="textbtn danger small" onClick={async()=>{await api(`review/holidays/${r.id}/remove`,{});load()}}><X size={12}/>Remove</button>:null}]}/>
 </Section>;
}

/** Entry books given to field staff, books received, books still out and gaps in book numbers. */
export function EntryBooks({user}:any){
 const [ulb,U]=useState(''),[status,St]=useState('');
 const [d,err,load]=useLoad<any>('wage-registers/books?'+new URLSearchParams({ulb,status}),[ulb,status]);
 const [f,F]=useState<any>(null),[rec,Rec]=useState<any>(null),[e,E]=useState('');
 const fin=['Accounts','Signatory'].includes(user?.role);
 const run=async(path:string,body:any)=>{E('');try{await api(path,body);F(null);Rec(null);load()}catch(x:any){E(x.message)}};
 const today=new Date().toISOString().slice(0,10);
 return <Section title="Entry books" sub="Record each entry book when it is given to field staff and when it comes back with the weekly data. Books still out, and book numbers never recorded, are listed so a missing book can be named."
  actions={<>{fin&&<button className="primary" onClick={()=>F({ulb,staff:'',book_no:'',serial_from:'',serial_to:'',issued_on:today,note:''})}><Plus size={14}/>Book given out</button>}<Reload load={load}/></>}>
  <div className="fields six"><L label="ULB"><input list="review-flow-ulbs" placeholder="Type or select a ULB" value={ulb} onChange={x=>U(x.target.value)}/><datalist id="review-flow-ulbs">{(d?.ulbs||[]).map((name:string)=><option key={name} value={name}/>)}</datalist><select value={ulb} onChange={x=>U(x.target.value)}><option value="">All ULBs</option>{(d?.ulbs||[]).map((u:string)=><option key={u}>{u}</option>)}</select></L>
   <L label="Show"><select value={status} onChange={x=>St(x.target.value)}><option value="">All books</option><option value="Given out">Not received yet</option><option>Received</option><option>Missing</option></select></L></div>
  {f&&<div className="fields six panel pad"><L label="ULB"><input value={f.ulb} onChange={x=>F({...f,ulb:x.target.value})}/></L><L label="Field staff"><input value={f.staff} onChange={x=>F({...f,staff:x.target.value})}/></L>
   <L label="Book no."><input value={f.book_no} onChange={x=>F({...f,book_no:x.target.value})}/></L><L label="Serial from"><input value={f.serial_from} onChange={x=>F({...f,serial_from:x.target.value})}/></L>
   <L label="Serial to"><input value={f.serial_to} onChange={x=>F({...f,serial_to:x.target.value})}/></L><L label="Given on"><input type="date" value={f.issued_on} onChange={x=>F({...f,issued_on:x.target.value})}/></L>
   <div className="row gap" style={{alignItems:'end'}}><button className="primary" onClick={()=>run('wage-registers/books',f)}>Save</button><button className="textbtn" onClick={()=>F(null)}>Cancel</button></div></div>}
  {rec&&<div className="fields six panel pad"><b>Book {rec.book_no} received</b><L label="Received on"><input type="date" value={rec.received_on} onChange={x=>Rec({...rec,received_on:x.target.value})}/></L>
   <L label="Week from"><input type="date" value={rec.period_from} onChange={x=>Rec({...rec,period_from:x.target.value})}/></L><L label="Week to"><input type="date" value={rec.period_to} onChange={x=>Rec({...rec,period_to:x.target.value})}/></L>
   <div className="row gap" style={{alignItems:'end'}}><button className="primary" onClick={()=>run(`wage-registers/books/${rec.id}`,{...rec,action:'received'})}>Save</button><button className="textbtn" onClick={()=>Rec(null)}>Cancel</button></div></div>}
  <ErrorText e={e||err}/>
  {d?.gaps?.length>0&&<Note kind="warn"><b>Book numbers never recorded:</b> {d.gaps.slice(0,30).map((g:any)=>`${g.ulb} book ${g.book_no} (${g.between})`).join('; ')}{d.gaps.length>30?' …':''}</Note>}
  <DataTable rows={d?.items||[]} empty="No entry books recorded yet." cols={[{key:'ulb',label:'ULB'},{key:'staff',label:'Field staff'},{key:'book_no',label:'Book no.',render:(r:any)=><>{r.book_no}{r.serial_from&&<small className="muted"> serial {r.serial_from}–{r.serial_to}</small>}</>},
   {key:'issued_on',label:'Given on',date:true},{key:'status',label:'Status',render:(r:any)=><>{r.status==='Given out'?<span className={'pill '+(r.days_out>10?'red':'amber')}>Not received · {r.days_out} days</span>:r.status==='Received'?<span className="pill good">Received {ddmmyyyy(r.received_on)}</span>:<span className="pill red">Missing</span>}{r.note&&<small className="muted"> {r.note}</small>}</>},
   {key:'period_from',label:'Week',render:(r:any)=>r.period_from?`${ddmmyyyy(r.period_from)} to ${ddmmyyyy(r.period_to)}`:'—'},
   {key:'id',label:'',render:(r:any)=>fin?<span className="row gap">{r.status!=='Received'&&<button className="textbtn small" onClick={()=>Rec({...r,received_on:today,period_from:'',period_to:''})}>Received</button>}
    {r.status==='Given out'&&<button className="textbtn small" onClick={()=>{const n=window.prompt('What is known about the missing book?');if(n)run(`wage-registers/books/${r.id}`,{action:'missing',note:n})}}>Missing</button>}
    {r.status!=='Given out'&&<button className="textbtn small" onClick={()=>run(`wage-registers/books/${r.id}`,{action:'reopen'})}>Still with staff</button>}</span>:null}]}/>
 </Section>;
}

/** Plates from an earlier period not added in that period's wage sheet: own register, own report, paid through the bank like wages. */
export function BackdatedPlates({user}:any){
 const [status,St]=useState('');
 const [d,err,load]=useLoad<any>('wage-registers/backdated?'+new URLSearchParams({status}),[status]);
 const fin=['Accounts','Signatory'].includes(user?.role),sign=user?.role==='Signatory';
 const [saved,,reloadSaved]=useLoad<any>(fin?'bank-details':null,[fin]);
 const [f,F]=useState<any>(null),[e,E]=useState(''),[msg,M]=useState(''),[adding,A]=useState<any>(null),[paying,P]=useState<any>(null);
 const [paidFrom,PF]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');
 const run=async(path:string,body:any,done='')=>{E('');M('');try{await api(path,body);F(null);P(null);if(done)M(done);load()}catch(x:any){E(x.message)}};
 const today=new Date().toISOString().slice(0,10);
 const amt=f&&Number(f.plates)>0&&Number(f.rate)>0?Math.round(Number(f.plates)*Number(f.rate)):null;
 const items=d?.items||[];
 const toPay=items.filter((r:any)=>r.status==='Approved');
 const noBank=toPay.filter((r:any)=>!r.beneficiary).length;
 const all=(saved?.items||[]).filter((b:any)=>!b.archived);
 const rank=(r:any)=>{const n=(r.worker||'').trim().toLowerCase();const hit=(b:any)=>[b.employee_name,b.name].some(x=>(x||'').trim().toLowerCase()===n)||(b.used_for||'').toLowerCase().split(',').includes(n);return [...all.filter(hit).map((b:any)=>({...b,match:true})),...all.filter((b:any)=>!hit(b))]};
 const sheetHref='/api/wage-registers/backdated/bank-sheet.xlsx?'+new URLSearchParams({paid_from:paidFrom,remark:'BACK-DATED PLATES'});
 const download=async(ev:any)=>{ev.preventDefault();E('');if(noBank&&!window.confirm(`${noBank} approved entr${noBank===1?'y has':'ies have'} no bank account yet. They will show in red on the sheet. Download anyway?`))return;const r=await fetch(sheetHref);if(!r.ok){const b=await r.json().catch(()=>({}));E(b.detail||'Could not prepare the sheet.');return}const blob=await r.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='Back-dated-plates-bank-payments.xlsx';a.click();URL.revokeObjectURL(a.href)};
 const bankCell=(r:any)=>{
  if(r.status==='Paid'||r.status==='Rejected'||!fin)return r.holder?<>{r.holder}<small className="block muted">A/c ····{String(r.account_no||'').slice(-4)} · {r.ifsc}{r.bank?' · '+r.bank:''}</small></>:<span className="muted small">—</span>;
  return <span className="row gap" style={{flexWrap:'nowrap'}}><select value={r.beneficiary||''} aria-label={'Bank account for '+r.worker} style={{maxWidth:200}} onChange={x=>run(`wage-registers/backdated/${r.id}`,{action:'bank',beneficiary:x.target.value?Number(x.target.value):null})}>
   <option value="">No bank account</option>{rank(r).map((b:any)=><option key={b.id} value={b.id}>{b.match?'★ ':''}{bankLabel(b)}</option>)}</select>
   <button className="soft small" onClick={()=>A(adding?.id===r.id?null:r)}><Plus size={13}/>New</button></span>};
 return <Section title="Back-dated plates" sub="Plates done in an earlier period that were not counted in that period's wage sheet. Each entry keeps the work date and the day it was added (days late). A Signatory approves it, then it is paid through the bank like regular wages: approved entries are also on the weekly bank payment sheet (Bank details tab), and paid ones show in Paid wages."
  actions={<>{fin&&<button className="primary" onClick={()=>F({ulb:'',worker:'',work_from:'',work_to:'',added_on:today,plates:'',rate:'',reason:''})}><Plus size={14}/>Add back-dated plates</button>}<a className="soft small" href={'/api/wage-registers/backdated.xlsx?'+new URLSearchParams({status})}><Download size={14}/>Download report</a><Reload load={async()=>{await load();fin&&await reloadSaved()}}/></>}>
  <div className="fields six"><L label="Show"><select value={status} onChange={x=>St(x.target.value)}><option value="">All</option><option>Waiting for approval</option><option>Approved</option><option>Paid</option><option>Rejected</option></select></L></div>
  {f&&<div className="fields six panel pad"><L label="ULB"><input value={f.ulb} onChange={x=>F({...f,ulb:x.target.value})}/></L><L label="Worker"><input value={f.worker} onChange={x=>F({...f,worker:x.target.value})}/></L>
   <L label="Work date from"><input type="date" value={f.work_from} onChange={x=>F({...f,work_from:x.target.value})}/></L><L label="Work date to"><input type="date" value={f.work_to} onChange={x=>F({...f,work_to:x.target.value})}/></L>
   <L label="Added on"><input type="date" value={f.added_on} onChange={x=>F({...f,added_on:x.target.value})}/></L><L label="Plates"><input inputMode="numeric" value={f.plates} onChange={x=>F({...f,plates:x.target.value})}/></L>
   <L label="Rate per plate (₹)"><input inputMode="decimal" value={f.rate} onChange={x=>F({...f,rate:x.target.value})}/></L>
   <L label="Why not in the regular sheet" wide><input value={f.reason} onChange={x=>F({...f,reason:x.target.value})} placeholder="e.g. entry book received late"/></L>
   <div className="row gap" style={{alignItems:'end'}}>{amt!==null&&<b>{inr(String(amt))}</b>}<button className="primary" onClick={()=>run('wage-registers/backdated',f)}>Save</button><button className="textbtn" onClick={()=>F(null)}>Cancel</button></div></div>}
  {adding&&<div className="panel pad"><p className="small"><b>New bank account for {adding.worker}</b> ({adding.ulb}). It is saved in Wages → Bank details too, so it can be picked again.</p>
   <BankForm initial={{employee_name:adding.worker,ulb:adding.ulb,source:'Scanify'}} cancel={()=>A(null)} onSaved={async(bid:number)=>{const r=adding;A(null);await reloadSaved();await run(`wage-registers/backdated/${r.id}`,{action:'bank',beneficiary:bid},`Bank account saved and picked for ${r.worker}.`)}}/></div>}
  {paying&&<Modal title={`Record payment for ${paying.ref}`} sub={`${paying.worker} · ${inr(paying.amount)} to ${paying.holder} (A/c ····${String(paying.account_no||'').slice(-4)}, ${paying.ifsc})`} onClose={()=>{P(null);E('')}} wide><div className="pad">
   <div style={{display:'grid',gridTemplateColumns:'repeat(3,minmax(170px,1fr))',gap:12,marginBottom:12}}>
   <L label="Paid on"><input type="date" max={today} value={paying.paid_on} onChange={x=>P({...paying,paid_on:x.target.value})}/></L>
   <L label="Paid from"><input value={paidFrom} onChange={x=>{PF(x.target.value);localStorage.setItem('fl-paid-from',x.target.value)}}/></L></div>
   <ErrorText e={e}/>
   <div className="row gap"><button className="primary" onClick={()=>run(`wage-registers/backdated/${paying.id}`,{action:'paid',reference:paying.utr,paid_on:paying.paid_on,paid_from:paidFrom},`Payment saved for ${paying.ref} (${paying.worker}). It now shows as Paid here and in Paid wages.`)}>Save payment</button><button className="textbtn" onClick={()=>{P(null);E('')}}>Cancel</button></div></div></Modal>}
  <ErrorText e={e||err}/>
  {msg&&<Note>{msg}</Note>}
  {fin&&toPay.length>0&&<div className="paybar"><div className="paybar-sum"><b>{toPay.length} approved, not paid yet</b><small>{inr(String(toPay.reduce((a:number,r:any)=>a+Number(r.amount),0)))} to pay{noBank?` · ${noBank} without a bank account`:''}</small></div>
   <L label="Paid from (Bank / GPay)"><input value={paidFrom} onChange={x=>{PF(x.target.value);localStorage.setItem('fl-paid-from',x.target.value)}}/></L>
   <div style={{alignSelf:'end'}}><a className="primary" href={sheetHref} onClick={download}><Download size={14}/>Bank payment sheet</a></div></div>}
  {noBank>0&&fin&&<Note kind="warn">{noBank} approved entr{noBank===1?'y has':'ies have'} no bank account. Pick the worker's saved account in the Bank account column, or press New to add it.</Note>}
  <DataTable rows={items} empty="No back-dated plates recorded." cols={[{key:'ulb',label:'ULB'},{key:'worker',label:'Worker'},
   {key:'work_from',label:'Work dates',render:(r:any)=>r.work_from===r.work_to?ddmmyyyy(r.work_from):`${ddmmyyyy(r.work_from)} to ${ddmmyyyy(r.work_to)}`},
   {key:'added_on',label:'Added on',date:true},{key:'days_late',label:'Days late',num:true},{key:'plates',label:'Plates',num:true},{key:'rate',label:'Rate',money:true},{key:'amount',label:'Amount',money:true},
   {key:'reason',label:'Reason'},{key:'holder',label:'Bank account',render:bankCell},
   {key:'status',label:'Status',render:(r:any)=><><span className={'pill '+(r.status==='Paid'?'good':r.status==='Rejected'?'red':r.status==='Approved'?'amber':'grey')}>{r.status==='Approved'?'Not paid yet':r.status}</span>{r.status==='Paid'&&<small className="block muted">{ddmmyyyy(r.paid_on)}{r.reference&&' · '+r.reference}{r.paid_from?' · '+r.paid_from:''}</small>}{r.decide_note&&<small className="block muted">{r.decide_note}</small>}<span className="row gap" style={{marginTop:6}}>{sign&&r.status==='Waiting for approval'&&<><button className="textbtn small" onClick={()=>run(`wage-registers/backdated/${r.id}`,{action:'approve'})}>Approve</button><button className="textbtn danger small" onClick={()=>{const n=window.prompt('Reason for rejecting');if(n)run(`wage-registers/backdated/${r.id}`,{action:'reject',note:n})}}>Reject</button></>}
    {fin&&r.status==='Approved'&&(r.beneficiary?<button className="primary small" onClick={()=>P({...r,utr:'',paid_on:today})}>Record payment</button>:<span className="muted small">Pick bank account first</span>)}
    {fin&&r.status==='Paid'&&<button className="textbtn small" onClick={()=>{const n=window.prompt(`Cancel the payment of ${r.ref}? It will show as approved and unpaid again. Enter the reason (for example: returned by bank).`);if(n)run(`wage-registers/backdated/${r.id}`,{action:'unpay',note:n},`Payment of ${r.ref} cancelled.`)}}>Cancel payment</button>}</span></>}]}/>
  {d&&<p className="muted small">Total (not rejected): <b>{inr(d.total)}</b>. ★ marks accounts saved for this worker before.</p>}
  {fin&&<BackdatedUpload done={(t:string)=>{M(t);load()}}/>}
 </Section>;
}

/** Upload the filled back-dated plates bank sheet: every row with a UTR is marked paid. */
function BackdatedUpload({done}:any){
 const [doc,D]=useState<any>(null),[preview,P]=useState<any>(null),[e,E]=useState(''),[busy,B]=useState(false);
 const paidFrom=localStorage.getItem('fl-paid-from')||'';
 const read=async(id:number)=>{E('');P(null);try{P(await api('wage-registers/backdated/import',{document:id,paid_from:paidFrom}))}catch(x:any){E(x.message)}};
 return <div className="panel pad" style={{marginTop:12}}><b>Upload the paid bank sheet</b><p className="muted small" style={{marginTop:2}}>After paying, enter the payment date into the yellow columns of the back-dated plates bank sheet, then upload it here.</p>
  <L label="Filled bank payment sheet (.xlsx)"><input type="file" accept=".xlsx" disabled={busy} onChange={async ev=>{const file=ev.target.files?.[0];ev.target.value='';if(!file)return;B(true);try{const fd=new FormData();fd.append('file',file);const r=await api('upload',fd);const id=r.files?.[0]?.id;if(!id)throw Error(r.files?.[0]?.error||'Upload failed.');D({id,name:file.name});await read(id)}catch(x:any){E(x.message)}finally{B(false)}}}/></L>
  <ErrorText e={e}/>
  {preview&&<>
   {preview.ready.length>0&&<p className="small">{preview.ready.length} ready to mark paid · {inr(preview.total)}: {preview.ready.map((x:any)=>`${x.ref} ${x.worker}`).join(', ')}</p>}
   {preview.skipped.length>0&&<Note kind="warn">Not marked: {preview.skipped.map((x:any)=>`${x.ref} ${x.worker}: ${x.reason}`).join('; ')}</Note>}
   {!preview.ready.length&&!preview.skipped.length&&<Note kind="warn">No row in this file has a payment date.</Note>}
   <div className="row gap"><button className="soft" onClick={()=>{P(null);D(null)}}>Cancel</button>
    {preview.ready.length>0&&<Busy label={`Mark ${preview.ready.length} paid · ${inr(preview.total)}`} confirm={`Mark ${preview.ready.length} back-dated entr${preview.ready.length===1?'y':'ies'} paid from ${preview.file}?`} run={async()=>{const r=await api('wage-registers/backdated/import',{document:doc.id,paid_from:paidFrom,commit:true});P(null);D(null);done(`Marked ${r.count} back-dated entr${r.count===1?'y':'ies'} paid from the uploaded sheet · ${inr(r.total)}.`)}}/>}</div></>}
 </div>
}

/** Load the review stage of a sheet: used to show the Approve button only when it is ready. */
export function useStage(entity:string,id:any,version:any){const [d]=useLoad<any>(id?`review/${entity}/${id}`:null,[id,version]);return d}
