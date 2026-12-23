import React,{useEffect,useState} from 'react';
import {ChevronLeft,ChevronRight,Download,Plus,Upload} from 'lucide-react';
import {api,dateStr,Modal} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,ddmmyyyy,inr} from './workbench';
import {BankForm,bankLabel} from './bank';

/* The weekly fooding list (one row per person, Accounts and coordinator decisions side by side) and the
   fooding staff list it is made from. From the "Process-Fooding dt.12.12.26" sheet. */

const MEALS=[['breakfast','Breakfast','B'],['lunch','Lunch','L'],['dinner','Dinner','D']] as const;
const at=(d:string)=>new Date(d+'T12:00:00');
const shift=(d:string,n:number)=>{const x=at(d);x.setDate(x.getDate()+n);return dateStr(x)};
const monday=(d:string)=>shift(d,-((at(d).getDay()+6)%7));
const dayName=(d:string)=>new Intl.DateTimeFormat('en-IN',{weekday:'short',day:'numeric',month:'short'}).format(at(d));
const plural=(n:number,one:string,many=one+'s')=>`${n} ${n===1?one:many}`;
const tone:any={Include:'blue',Approved:'good',Released:'good',Hold:'red','Change asked':'amber',Draft:'grey',Cancelled:'grey',Rejected:'grey'};
const isFinance=(u:any)=>['Accounts','Signatory'].includes(u?.role);
async function save(url:string,name:string){const r=await fetch(url);if(!r.ok){const b=await r.json().catch(()=>({}));throw Error(b.detail||'Could not prepare the file.')}
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=name;a.click();URL.revokeObjectURL(a.href)}

type Act={key:string,label:string,cls?:string,who:'finance'|'coordinator'|'sign',from:string[],need?:string,only?:(r:any)=>boolean};
const ACTS:Act[]=[
 {key:'Submit',label:'Send to coordinator',cls:'primary',who:'finance',from:['Draft']},
 {key:'Confirm',label:'Coordinator approves',cls:'primary',who:'coordinator',from:['Pending coordinator review']},
 {key:'Coordinator hold',label:'Coordinator holds',who:'coordinator',from:['Pending coordinator review','Coordinator confirmed'],need:'Reason for the hold'},
 {key:'Release',label:'Coordinator releases hold',cls:'primary',who:'coordinator',from:['On hold'],only:r=>r.held_by==='Coordinator'},
 {key:'Ask change',label:'Coordinator asks a change',who:'coordinator',from:['Pending coordinator review'],need:'What should change'},
 {key:'Approve',label:'Approve for payment',cls:'primary',who:'sign',from:['Coordinator confirmed']},
 {key:'Hold',label:'Accounts hold',who:'finance',from:['Draft','Pending coordinator review','Coordinator confirmed'],need:'Reason for the hold'},
 {key:'Resume',label:'Return to draft',who:'finance',from:['On hold']},
 {key:'Cancel',label:'Cancel (not to pay)',who:'finance',from:['Draft','Pending coordinator review','Coordinator confirmed','Approved','On hold'],need:'Reason for cancelling'},
 {key:'Uncancel',label:'Undo cancel',who:'finance',from:['Cancelled']}];
const ownLabel:any={Confirm:'Approve','Coordinator hold':'Hold',Release:'Release hold','Ask change':'Ask for a change'};

export function FoodingWeek({user,start:given}:any){
 const [start,St]=useState(monday(given||dateStr()));
 useEffect(()=>{if(given)St(monday(given))},[given]);
 const [d,err,load]=useLoad<any>('fooding-weeks?start='+start,[start]);
 const [picked,P]=useState<number[]>([]),[open,O]=useState<number|null>(null),[act,A]=useState<any>(null),[paying,Pay]=useState<any>(null),[uploading,U]=useState(false),[msg,M]=useState('');
 useEffect(()=>{P([]);M('')},[start]);
 const fin=isFinance(user),pcs=user?.role==='PCS',sign=user?.role==='Signatory';
 const items:any[]=d?.items||[];
 const sel=items.filter(r=>picked.includes(r.id));
 const eligible=(a:Act)=>sel.filter(r=>a.from.includes(r.status)&&(!a.only||a.only(r)));
 const allowed=(a:Act)=>a.who==='finance'?fin:a.who==='sign'?sign:fin||pcs;
 const toPay=sel.filter(r=>r.status==='Approved'&&Number(r.payable)>0);
 const done=async(text:string)=>{P([]);A(null);Pay(null);M(text);await load()};
 const row=items.find(r=>r.id===open);
 const canPick=fin||pcs;
 return <Section title="Weekly fooding list" sub={pcs?'Your team’s fooding for the week. Tick the staff, then approve, hold or ask for a change. Accounts is told as soon as you answer.':'Everyone who gets fooding this week, paid as an advance. Prepare the list, send it to the coordinators, get the Signatory’s approval, then record the payment.'}
  actions={<><button className="iconbtn" aria-label="Previous week" onClick={()=>St(shift(start,-7))}><ChevronLeft size={16}/></button><label className="row gap small">Week of <input type="date" aria-label="Week of" value={start} onChange={e=>e.target.value&&St(monday(e.target.value))}/></label><button className="iconbtn" aria-label="Next week" onClick={()=>St(shift(start,7))}><ChevronRight size={16}/></button><Reload load={load}/></>}>
  <ErrorText e={err}/>
  {d&&<>
   <p><b>{ddmmyyyy(d.week_start)} to {ddmmyyyy(d.week_end)}</b></p>
   {fin&&<div className="row gap" style={{flexWrap:'wrap',marginBottom:12}}>
    {d.missing.length>0&&<Busy label={`Add ${plural(d.missing.length,'staff member')} to this week`} run={async()=>{const n=await api('fooding-weeks/prepare',{week_start:start});await done(`${plural(n.count,'staff member')} added as draft.${n.away.length?` On leave all week, not added: ${n.away.join(', ')}.`:''}${n.check.length?` Check the meal rates on the Fooding staff tab for: ${n.check.join(', ')}.`:''} Check days and deductions, then send to the coordinator.`)}}/>}
    <button className="soft" onClick={()=>U(true)}><Upload size={14}/>Upload fooding list (Excel)</button>
   </div>}
   {fin&&!items.length&&!d.missing.length&&<Note>No one is on the fooding staff list yet. Add people on the Fooding staff tab, or upload your Excel fooding list.</Note>}
   {fin&&d.missing.length>0&&items.length>0&&<Note kind="warn">On the fooding staff list but not on this week: {d.missing.map((x:any)=>x.name).join(', ')}.</Note>}
   {fin&&d.unseen>0&&<Note kind="warn">Coordinators answered for {plural(d.unseen,'person','people')}, marked New below. <button className="textbtn" onClick={async()=>{await api('fooding-weeks/seen',{week_start:start});load()}}>Mark as seen</button></Note>}
   {msg&&<Note>{msg}</Note>}
   {items.length>0&&<div className="rosterTotals"><div><small>Week total</small><b>{inr(d.totals.gross)}</b></div><div><small>Deductions</small><b>{inr(d.totals.adjustment)}</b></div><div><small>Payable</small><b>{inr(d.totals.payable)}</b></div><div><small>On hold (not in payable)</small><b>{inr(d.totals.held)}</b></div><div><small>Approved, to pay</small><b>{inr(d.totals.to_pay)}</b></div><div><small>Paid</small><b>{inr(d.totals.paid)}</b></div></div>}
   {sel.length>0&&<div className="paybar" aria-label="Actions for selected staff"><div className="paybar-sum"><b>{sel.length} selected</b><small>{inr(String(sel.reduce((a,r)=>a+Number(r.payable),0)))}</small></div>
    <div className="row gap" style={{flexWrap:'wrap'}}>{ACTS.filter(a=>allowed(a)&&eligible(a).length).map(a=><button key={a.key} className={a.cls||'soft'} onClick={()=>A({...a,rows:eligible(a)})}>{pcs?ownLabel[a.key]:a.label} ({eligible(a).length})</button>)}
     {fin&&toPay.length>0&&<button className="primary" onClick={()=>Pay(toPay)}>Record payment ({toPay.length})</button>}
     <button className="textbtn" onClick={()=>P([])}>Clear</button></div></div>}
   <DataTable rows={items} empty="Nobody is on this week’s list yet." toolbar={items.length>0&&<span className="row gap">{canPick&&<button className="soft small" onClick={()=>P(picked.length===items.length?[]:items.map(r=>r.id))}>{picked.length===items.length?'Untick all':'Tick all'}</button>}
     <Busy cls="soft small" label="Download list for signing" run={()=>save('/api/fooding-weeks/list.xlsx?start='+start,`Fooding-list-${start}.xlsx`)}/>
     {fin&&Number(d.totals.to_pay)>0&&<Busy cls="soft small" label="Bank payment sheet" run={()=>save('/api/fooding-weeks/bank.xlsx?'+new URLSearchParams({start,paid_from:localStorage.getItem('fl-paid-from')||''}),`Fooding-bank-${start}.xlsx`)}/>}</span>}
    cols={[...(canPick?[{key:'pick',label:'Select',render:(r:any)=><input type="checkbox" aria-label={'Select '+r.worker_name} checked={picked.includes(r.id)} onChange={()=>P(picked.includes(r.id)?picked.filter(x=>x!==r.id):[...picked,r.id])}/>}]:[]),
     {key:'worker_name',label:'Name',render:(r:any)=><><button className="recordBtn" onClick={()=>O(r.id)}>{r.worker_name}</button><small className="block muted small">{[r.unit,r.ulb].filter(Boolean).join(' · ')}</small></>},
     {key:'coordinator_name',label:'Coordinator'},
     {key:'meals',label:'Days × rate',render:(r:any)=><span className="small nowrap">{MEALS.filter(([k])=>r.days[k]).map(([k,,s])=><span key={k} className="block">{s} {r.days[k]} × {inr(r.rates[k])}</span>)}</span>},
     {key:'gross',label:'Week total',money:true},
     {key:'adjustment',label:'Deduction',num:true,render:(r:any)=>Number(r.adjustment)?<>{inr(r.adjustment)}<small className="block muted small">{r.deduction_reason}</small></>:'—'},
     {key:'payable',label:'Payable',num:true,render:(r:any)=><b>{inr(r.payable)}</b>},
     {key:'accounts_decision',label:'Accounts',render:(r:any)=><><span className={'pill '+tone[r.accounts_decision]}>{r.accounts_decision}</span>{r.accounts_note&&<small className="block muted small">{r.accounts_note}</small>}</>},
     {key:'coord_decision',label:'Coordinator says',render:(r:any)=>r.coord_decision?<><span className={'pill '+tone[r.coord_decision]}>{r.coord_decision}</span>{fin&&r.unseen&&<span className="pill amber">New</span>}<small className="block muted small">{r.coord_note}{r.coord_by_name&&r.coord_by_name!==r.coordinator_name?` (entered by ${r.coord_by_name})`:''}</small></>:<span className="muted small">{r.status==='Pending coordinator review'?'Waiting':'—'}</span>},
     {key:'next',label:'Next step',render:(r:any)=><>{r.next}{r.payment&&<small className="block muted small">{ddmmyyyy(r.payment.paid_on)} · {r.payment.mode} {r.payment.utr}</small>}{r.leave.length>0&&<small className="block muted small">Leave recorded: {inr(String(r.leave.reduce((a:number,x:any)=>a+Number(x.amount),0)))}</small>}{fin&&r.status==='Approved'&&Number(r.payable)>0&&!r.has_bank&&<small className="block small" style={{color:'#b42318'}}>No bank account</small>}</>}]}/>
  </>}
  {row&&<PersonWeek key={row.id+'-'+row.version} r={row} fin={fin} close={()=>O(null)} saved={async(t:string)=>{O(null);await done(t)}}/>}
  {act&&<ActionBox a={act} pcs={pcs} close={()=>A(null)} saved={done}/>}
  {paying&&<PayBox rows={paying} close={()=>Pay(null)} saved={done}/>}
  {uploading&&<UploadList start={start} close={()=>U(false)} saved={async(r:any)=>{U(false);if(r.week_start===start)await load();else St(r.week_start);setTimeout(()=>M(`${plural(r.count,'staff member')} saved for the week.${r.skipped?` ${plural(r.skipped,'row')} skipped.`:''} Send the list to the coordinators next.`),0)}}/>}
 </Section>;
}

function ActionBox({a,pcs,close,saved}:any){
 const [note,N]=useState(''),[ok,K]=useState(false);
 const behalf=a.who==='coordinator'&&!pcs,cut=a.key==='Confirm'&&a.rows.some((r:any)=>Number(r.adjustment)>0),copied=a.key==='Submit'&&a.rows.some((r:any)=>r.review_required);
 const label=behalf?'What the coordinator said, and how (e.g. WhatsApp, 3 Aug)':a.need||(cut?'Confirm last week’s leave or deduction':copied?'What changed from last week':'Note (optional)');
 const must=behalf||!!a.need||cut||copied;
 return <Modal title={`${pcs?ownLabel[a.key]:a.label}: ${plural(a.rows.length,'person','people')}`} sub={a.rows.map((r:any)=>r.worker_name).join(', ')} onClose={close}><div className="pad">
  {behalf&&<Note>You are recording this for the coordinator. It is saved with your name.</Note>}
  {a.key==='Approve'&&<Note>Total to approve: <b>{inr(String(a.rows.reduce((t:number,r:any)=>t+Number(r.payable),0)))}</b>. This does not send money.</Note>}
  {a.key==='Submit'&&<label className="check"><input type="checkbox" checked={ok} onChange={e=>K(e.target.checked)}/> I checked leave, new staff and staff who left</label>}
  <L label={label} wide><textarea rows={3} value={note} onChange={e=>N(e.target.value)}/></L>
  <div className="row gap" style={{marginTop:12}}><Busy label="Save" disabled={(must&&note.trim().length<3)||(a.key==='Submit'&&!ok)} run={async()=>{await api('fooding-weeks/action',{action:a.key,note,on_behalf:behalf,eligibility_reviewed:ok,items:a.rows.map((r:any)=>({id:r.id,version:r.version}))});await saved(`${pcs?ownLabel[a.key]:a.label}: saved for ${plural(a.rows.length,'person','people')}.`)}}/><button className="textbtn" onClick={close}>Close</button></div>
 </div></Modal>;
}

function PayBox({rows,close,saved}:any){
 const [f,F]=useState({paid_on:dateStr(),mode:'Bank transfer',paid_from:localStorage.getItem('fl-paid-from')||''}),[utr,T]=useState<any>({});
 const total=rows.reduce((a:number,r:any)=>a+Number(r.payable),0);
 const noBank=f.mode==='Bank transfer'?rows.filter((r:any)=>!r.has_bank):[];
 return <Modal wide title={`Record fooding payment: ${inr(String(total))}`} sub="Enter this after the money has been sent. FieldLedger does not send money." onClose={close}><div className="pad">
  <div className="fields six"><L label="Paid on"><input type="date" max={dateStr()} value={f.paid_on} onChange={e=>F({...f,paid_on:e.target.value})}/></L>
   <L label="Paid by"><select value={f.mode} onChange={e=>F({...f,mode:e.target.value})}>{['Bank transfer','UPI','Cash','Cheque'].map(x=><option key={x}>{x}</option>)}</select></L>
   <L label="Paid from"><input value={f.paid_from} onChange={e=>{F({...f,paid_from:e.target.value});localStorage.setItem('fl-paid-from',e.target.value)}}/></L></div>
  {noBank.length>0&&<Note kind="warn">No bank account: {noBank.map((r:any)=>r.worker_name).join(', ')}. Pick it on the Fooding staff tab first.</Note>}
  <div className="dt-wrap"><table className="dt"><thead><tr><th>Name</th><th>Account</th><th className="num">Amount</th><th>UTR / reference</th></tr></thead><tbody>{rows.map((r:any,i:number)=><tr key={r.id}><td>{r.worker_name}</td><td>{r.holder?`${r.holder} ····${String(r.account_no).slice(-4)}`:'—'}</td><td className="num">{inr(r.payable)}</td>
   <td><span className="row gap"><input aria-label={'Reference for '+r.worker_name} value={utr[r.id]||''} onChange={e=>T({...utr,[r.id]:e.target.value})}/>{i===0&&rows.length>1&&<button className="textbtn" onClick={()=>T(Object.fromEntries(rows.map((x:any)=>[x.id,utr[r.id]||''])))}>Same for all</button>}</span></td></tr>)}</tbody></table></div>
  <div className="row gap" style={{marginTop:12}}><Busy label="Save payment" disabled={noBank.length>0} run={async()=>{const x=await api('fooding-weeks/pay',{...f,items:rows.map((r:any)=>({id:r.id,version:r.version,utr:utr[r.id]||''}))});await saved(`Payment saved for ${plural(x.count,'person','people')}: ${inr(x.total)}.`)}}/><button className="textbtn" onClick={close}>Close</button></div>
 </div></Modal>;
}

/** One person's week: change days while it is a draft, record leave once it is paid, or cancel a payment entry. */
function PersonWeek({r,fin,close,saved}:any){
 const edit=fin&&r.status==='Draft',leave=fin&&(r.status==='Paid'||(r.status==='Approved'&&!Number(r.payable)));
 const [days,D]=useState<any[]>(r.meal_days.map((x:any)=>({...x}))),[rates,R]=useState<any>({...r.rates});
 const fromLeave=Number(r.leave_deduction)||0;
 const [other,O]=useState(String(Number(r.adjustment)-fromLeave||'')),[reason,W]=useState(r.adjustment!=='0'?r.deduction_reason:''),[note,N]=useState(r.note||''),[back,B]=useState('');
 const [missed,X]=useState<any>(Object.fromEntries(r.leave.length?r.leave.map((x:any)=>[x.day,{breakfast:x.breakfast,lunch:x.lunch,dinner:x.dinner}]):r.meal_days.filter((x:any)=>r.on_leave.includes(x.date)).map((x:any)=>[x.date,{breakfast:x.breakfast,lunch:x.lunch,dinner:x.dinner}]))),[why,Y]=useState(r.leave[0]?.reason||(r.on_leave.length?'From Holidays and leave':''));
 const gross=days.reduce((t,d)=>t+MEALS.reduce((a,[k])=>a+(d[k]?Number(rates[k])||0:0),0),0);
 const cut=Math.min(fromLeave,Math.max(0,gross-(Number(other)||0)));
 const leaveTotal=r.meal_days.reduce((t:number,d:any)=>t+MEALS.reduce((a,[k])=>a+(missed[d.date]?.[k]?Number(r.rates[k]):0),0),0);
 return <Modal wide title={r.worker_name} sub={`${r.ulb} · ${r.coordinator_name} · ${r.next}`} onClose={close}><div className="pad">
  {edit&&<div className="fields six">{MEALS.map(([k,name])=><L key={k} label={name+' rate (₹)'}><input inputMode="decimal" value={rates[k]} onChange={e=>R({...rates,[k]:e.target.value})}/></L>)}</div>}
  {leave&&<Note>This week’s advance is already paid. Tick the meals {r.worker_name} did not take because of leave. The amount comes off the next fooding list by itself.{r.on_leave.length>0&&!r.leave.length&&' Days entered under Holidays and leave are already ticked; check them and save.'}</Note>}
  <div className="dt-wrap"><table className="dt"><thead><tr><th>Day</th>{MEALS.map(([k,name])=><th key={k}>{name}</th>)}{leave&&<th>On leave: meals not taken</th>}<th>Note</th></tr></thead><tbody>{days.map((d,i)=><tr key={d.date}><td className="nowrap">{dayName(d.date)}</td>
   {MEALS.map(([k,name])=><td key={k}>{edit?<input type="checkbox" aria-label={`${name} ${d.date}`} checked={!!d[k]} onChange={()=>D(days.map((x,j)=>j===i?{...x,[k]:x[k]?0:1}:x))}/>:d[k]?'Yes':'—'}</td>)}
   {leave&&<td className="nowrap">{MEALS.filter(([k])=>d[k]).map(([k,name,s])=><label key={k} style={{marginRight:10}}><input type="checkbox" aria-label={`${name} not taken ${d.date}`} checked={!!missed[d.date]?.[k]} onChange={()=>X({...missed,[d.date]:{...missed[d.date],[k]:missed[d.date]?.[k]?0:1}})}/> {s}</label>)}
    <button className="textbtn small" onClick={()=>X({...missed,[d.date]:Object.fromEntries(MEALS.map(([k])=>[k,d[k]]))})}>Full day</button></td>}
   <td>{edit?<input aria-label={'Note '+d.date} value={d.reason||''} maxLength={250} onChange={e=>D(days.map((x,j)=>j===i?{...x,reason:e.target.value}:x))}/>:d.reason||''}</td></tr>)}</tbody></table></div>
  {edit?<><div className="fields six" style={{marginTop:12}}><L label="Other deduction (₹)"><input inputMode="decimal" value={other} onChange={e=>O(e.target.value)}/></L><L label="Reason for deduction" wide><input value={reason} onChange={e=>W(e.target.value)}/></L><L label="Accounts note" wide><input value={note} onChange={e=>N(e.target.value)}/></L></div>
   <p>Week total {inr(String(gross))}{fromLeave>0&&<> · last week’s leave − {inr(String(cut))}</>}{Number(other)>0&&<> · other − {inr(other)}</>} · <b>Payable {inr(String(gross-cut-(Number(other)||0)))}</b></p>
   <Busy label="Save changes" run={async()=>{const less=cut+(Number(other)||0);await api(`fooding-rosters/${r.id}/edit`,{version:r.version,days,rates,source:r.source||'',note,leave_deduction:String(cut),previous_adjustment:String(less),previous_week:less?r.previous_week||'Entered by Accounts':'',adjustment_reason:less?reason:'',
    changed_days:days.filter((d,i)=>MEALS.some(([k])=>!!d[k]!==!!r.meal_days[i][k])).map(d=>d.date)});await saved(`${r.worker_name}: changes saved.`)}}/></>
  :<p style={{marginTop:12}}>Week total {inr(r.gross)}{Number(r.adjustment)>0&&<> · deduction − {inr(r.adjustment)} ({r.deduction_reason})</>} · <b>Payable {inr(r.payable)}</b>{r.note&&<><br/><span className="muted small">Accounts note: {r.note}</span></>}</p>}
  {leave&&<><L label="Who confirmed the leave, or the reason" wide><input value={why} onChange={e=>Y(e.target.value)}/></L><div className="row gap" style={{marginTop:12}}><Busy label={`Save leave (${inr(String(leaveTotal))})`} run={async()=>{const x=await api(`fooding-weeks/${r.id}/leave`,{reason:why,days:Object.entries(missed).map(([date,v]:any)=>({date,...v}))});await saved(Number(x.amount)?`${r.worker_name}: leave of ${inr(x.amount)} saved. It comes off the next list.`:`${r.worker_name}: no leave recorded.`)}}/></div></>}
  {fin&&r.payment&&<details style={{marginTop:16}}><summary>Payment was returned or entered by mistake</summary><L label="Reason" wide><input value={back} onChange={e=>B(e.target.value)}/></L><Busy cls="soft" label="Cancel this payment entry" disabled={back.trim().length<3} run={async()=>{await api(`fooding-weeks/${r.id}/unpay`,{note:back});await saved(`${r.worker_name}: payment entry cancelled. It is approved and waiting for payment again.`)}}/></details>}
 </div></Modal>;
}

function UploadList({start,close,saved}:any){
 const [doc,Doc]=useState<any>(null),[d,D]=useState<any>(null),[who,W]=useState<any>({}),[week,K]=useState(''),[e,E]=useState(''),[busy,B]=useState(false);
 const read=async(id:any,matches:any,w:string)=>{B(true);E('');try{const r=await api('fooding-weeks/import',{document:id,matches,...(w?{week_start:w}:{})});D(r);K(r.week_start)}catch(x:any){D(null);E(x.message)}finally{B(false)}};
 const pick=async(file:any)=>{if(!file)return;B(true);E('');W({});try{const fd=new FormData();fd.append('file',file);const r=await api('upload',fd);const id=r.files?.[0]?.id;if(!id)throw Error('The file was not received. Try again.');Doc(id);await read(id,{},'')}catch(x:any){E(x.message);B(false)}};
 const waiting=(d?.ask||[]).filter((x:any)=>x.near&&!who[x.key]);
 return <Modal wide title="Upload fooding list" sub="Use your Excel Fooding Format. Nothing is saved until you check it and press Save. Amounts are worked out again from days and rates." onClose={close}><div className="pad">
  <div className="fields six"><L label="Fooding list (.xlsx)"><input type="file" accept=".xlsx" disabled={busy} onChange={x=>{pick(x.target.files?.[0]);x.target.value=''}}/></L>
   {doc&&<L label="Week starting (Monday)"><input type="date" value={week||start} onChange={x=>{if(!x.target.value)return;const w=monday(x.target.value);K(w);read(doc,who,w)}}/></L>}</div>
  <ErrorText e={e}/>{busy&&<p className="muted">Reading…</p>}
  {d&&<><p><b>{ddmmyyyy(d.week_start)} to {ddmmyyyy(d.week_end)}</b>: {d.ready} of {d.rows.length} rows ready · payable {inr(d.total)} · on hold {inr(d.held)}</p>
   {d.ask.filter((x:any)=>x.near).map((x:any)=><div key={x.key} className="wb-note warn">{x.kind==='staff'?'Staff':'Coordinator'} <b>{x.name}</b> is close to <b>{x.near_name}</b>. <label>Is it the same person? <select aria-label={'Who is '+x.name} value={who[x.key]||''} onChange={v=>{const w={...who,[x.key]:v.target.value};W(w);read(doc,w,week)}}><option value="">Choose</option><option value={x.near}>Yes, {x.near_name}</option><option value="new">No, add as new</option></select></label></div>)}
   {d.ask.some((x:any)=>!x.near)&&<Note>New names to be added: {d.ask.filter((x:any)=>!x.near).map((x:any)=>x.name+(x.kind==='coordinator'?' (coordinator)':'')).join(', ')}.</Note>}
   <DataTable search={false} rows={d.rows.map((r:any)=>({...r,id:r.row}))} cols={[{key:'row',label:'Row',num:true},{key:'name',label:'Name',render:(r:any)=><>{r.name}<small className="block muted small">{r.ulb}</small></>},{key:'coordinator',label:'Coordinator'},
    {key:'days',label:'Days × rate',render:(r:any)=><span className="small nowrap">{MEALS.filter(([k])=>r.days[k]).map(([k,,s])=>`${s} ${r.days[k]}×${r.rates[k]}`).join(', ')||'—'}</span>},{key:'gross',label:'Total',money:true},{key:'cut',label:'Deduction',money:true},{key:'payable',label:'Payable',money:true},
    {key:'problem',label:'Result',render:(r:any)=><>{r.problem?<span className="pill grey">Skipped: {r.problem}</span>:<span className={'pill '+(r.hold?'red':'good')}>{r.hold?'Saved as hold':'Ready'}</span>}{r.warn&&<small className="block small" style={{color:'#b54708'}}>{r.warn}</small>}</>}]}/>
   <div className="row gap" style={{marginTop:12}}><Busy label={`Save ${plural(d.ready,'person','people')} as draft`} disabled={busy||!d.ready||waiting.length>0} run={async()=>saved(await api('fooding-weeks/import',{document:doc,matches:who,week_start:d.week_start,commit:true}))}/><button className="textbtn" onClick={close}>Close</button></div></>}
 </div></Modal>;
}

/** Who gets fooding, their meal rates, coordinator and bank account. */
export function FoodingStaff({s,refresh}:any){
 const [d,err,load]=useLoad<any[]>('fooding-weeks/staff');
 const [banks,,reload]=useLoad<any>('bank-details');
 const [f,F]=useState<any>(null),[bank,Bk]=useState(false),[msg,M]=useState('');
 const pcs=(s.people||[]).filter((p:any)=>p.role==='PCS'),on=new Set((d||[]).map(x=>x.person));
 const others=(s.people||[]).filter((p:any)=>!on.has(p.id)&&!['PCS','Accounts','Signatory','Auditor'].includes(p.role));
 const all=(banks?.items||[]).filter((b:any)=>!b.archived);
 const name=f?(f.name||(s.people||[]).find((p:any)=>String(p.id)===String(f.person))?.name||''):'';
 const mine=(b:any)=>[b.employee_name,b.name].some(x=>(x||'').trim().toLowerCase()===name.trim().toLowerCase());
 const save=async(extra:any={})=>{const b={...f,...extra};for(const k of ['person','pcs','beneficiary'])b[k]=b[k]?Number(b[k]):null;await api('fooding-weeks/staff',b);F(null);Bk(false);M(`${name} saved.`);await load();refresh&&await refresh()};
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 return <Section title="Fooding staff" sub="Only the people on this list get weekly fooding. Set each person’s meal rates once; every week’s list starts from them." actions={<><button className="primary" onClick={()=>{M('');F({person:'',name:'',unit:'',ulb:'',pcs:'',breakfast:'',lunch:'',dinner:'',active:true,beneficiary:'',note:'',isNew:true})}}><Plus size={14}/>Add fooding staff</button><Reload load={async()=>{await load();await reload()}}/></>}>
  <ErrorText e={err}/>{msg&&<Note>{msg}</Note>}
  <DataTable rows={d||[]} empty="No fooding staff yet. Add them here, or upload your Excel fooding list on the Weekly list tab." onRow={(r:any)=>{M('');F({...r,active:!!r.active})}} cols={[{key:'name',label:'Name'},{key:'unit',label:'Unit'},{key:'ulb',label:'ULB / place'},{key:'coordinator_name',label:'Coordinator'},{key:'breakfast',label:'Breakfast',money:true},{key:'lunch',label:'Lunch',money:true},{key:'dinner',label:'Dinner',money:true},
   {key:'day',label:'Per day',num:true,render:(r:any)=><b>{inr(String(MEALS.reduce((a,[k])=>a+Number(r[k]),0)))}</b>},{key:'holder',label:'Bank account',render:(r:any)=>r.holder?`${r.holder} ····${String(r.account_no).slice(-4)}`:<span className="muted">Not picked</span>},{key:'active',label:'Fooding',render:(r:any)=><span className={'pill '+(r.active?'good':'grey')}>{r.active?'Yes':'Stopped'}</span>},{key:'note',label:'Note'}]}/>
  {f&&<Modal wide title={f.isNew?'Add fooding staff':f.name} sub="Changing a rate here applies to lists prepared from now on. Lists already made keep their rates." onClose={()=>{F(null);Bk(false)}}><div className="pad">
   <div className="fields six">
    {f.isNew&&<L label="Person already in the team"><select value={f.person} onChange={e=>{const p=(s.people||[]).find((x:any)=>String(x.id)===e.target.value);F({...f,person:e.target.value,name:'',ulb:p?.ulb||f.ulb,pcs:p?.pcs||f.pcs})}}><option value="">Not listed: add new</option>{others.map((p:any)=><option key={p.id} value={p.id}>{p.name} · {p.ulb}</option>)}</select></L>}
    {f.isNew&&!f.person&&<L label="Name of new person"><input value={f.name} onChange={set('name')}/></L>}
    <L label="Unit (KSA, Big V)"><input value={f.unit} onChange={set('unit')}/></L><L label="ULB / place"><input value={f.ulb} onChange={set('ulb')}/></L>
    <L label="Coordinator"><select value={f.pcs||''} onChange={set('pcs')}><option value="">Choose</option>{pcs.map((p:any)=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L>
    {MEALS.map(([k,label])=><L key={k} label={label+' rate (₹)'}><input inputMode="decimal" value={f[k]} onChange={set(k)}/></L>)}
    <L label="Bank account"><select value={f.beneficiary||''} onChange={set('beneficiary')}><option value="">Not picked</option>{[...all.filter(mine),...all.filter((b:any)=>!mine(b))].map((b:any)=><option key={b.id} value={b.id}>{mine(b)?'★ ':''}{bankLabel(b)}</option>)}</select></L>
    <L label="Note"><input value={f.note} onChange={set('note')}/></L></div>
   {!f.isNew&&<label className="check"><input type="checkbox" checked={f.active} onChange={e=>F({...f,active:e.target.checked})}/> Gets fooding</label>}
   {bank?<div className="panel pad"><BankForm initial={{employee_name:name,ulb:f.ulb,source:'Scanify'}} cancel={()=>Bk(false)} onSaved={async(id:number)=>{await reload();F((x:any)=>({...x,beneficiary:id}));Bk(false)}}/></div>:
    <div className="row gap" style={{marginTop:12}}><Busy label="Save" run={()=>save()}/>{name&&<button className="soft" onClick={()=>Bk(true)}><Plus size={13}/>New bank account</button>}<button className="textbtn" onClick={()=>F(null)}>Close</button></div>}
  </div></Modal>}
 </Section>;
}
