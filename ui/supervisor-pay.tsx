import {expensePeriod} from './periods';
import {useStage} from './review-flow';
import React,{useState} from 'react';
import {Plus,Download,Send,CheckCircle2,Undo2,XCircle,Upload} from 'lucide-react';
import {api,sum} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,inr,stamp,ddmmyyyy} from './workbench';
import {BankForm,bankLabel} from './bank';
import {PAY_MODES,REF_LABEL} from './supervisor-settlement';

/* Approval and payment of field supervisor expense sheets: the same steps as wages
   (send for approval → Signatory approves → choose bank account → bank payment sheet → mark paid with UTR). */

const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
export const STATE_TONE:any={'Draft':'grey','Waiting for approval':'amber','Unpaid':'blue','Part paid':'amber','Paid':'good','Rejected':'red'};
export const STATE_LABEL:any={'Draft':'Draft','Waiting for approval':'Waiting for approval','Unpaid':'Approved · not paid','Part paid':'Part paid','Paid':'Paid','Rejected':'Rejected'};
export const StatePill=({state}:any)=><span className={'pill '+(STATE_TONE[state]||'grey')}>{STATE_LABEL[state]||state}</span>;
const usePaidFrom=()=>{const [v,V]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');return [v,(x:string)=>{V(x);localStorage.setItem('fl-paid-from',x)}] as const};
async function cancelPayment(id:number,who:string,amount:any){const reason=window.prompt(`Cancel the payment of ${inr(amount)} to ${who}? It will show as unpaid again. Enter the reason (for example: returned by bank, wrong account).`);if(reason===null)return false;await api('supervisor-payments/'+id+'/reverse',{reason});return true}

function Steps({state,settled}:any){
 const at=state==='Draft'||state==='Rejected'?0:state==='Waiting for approval'?2:state==='Paid'?4:3;
 const names=['Entered','Sent for checking','Checked and approved',settled?'Nothing to pay':at===4?'Paid':'To be paid'];
 return <ol className="fs-flow">{names.map((n,i)=><li key={n} className={i<at?'done':i===at?'now':''}>{n}</li>)}</ol>;
}

/** On a supervisor expense sheet: approval, bank account, payments. */
export function PayPanel({s,id,user,canWrite,changed,compare}:any){
 const p=s.pay;
 const isSign=user?.role==='Signatory';
 const rv=useStage('expense',id,s.version);
 const [saved,,reloadSaved]=useLoad<any>('bank-details',[]);
 const [adding,A]=useState(false),[msg,M]=useState(''),[err,E]=useState('');
 const [paidOn,PO]=useState(today()),[paidFrom,PF]=usePaidFrom(),[typed,Am]=useState<string|null>(null);
 const amount=typed??String(p.balance??'');
 const [mode,Mo]=useState('Bank transfer'),[paidTo,PT]=useState('');
 const bankMode=mode==='Bank transfer';
 const act=async(action:string,ask?:string,need=false)=>{let note='';if(ask){const t=window.prompt(ask);if(t===null)return;note=t.trim();if(need&&note.length<3){E('Please type the reason.');return}}
  E('');await api(`supervisor-expenses/${id}/action`,{action,note,version:s.version});M('');changed()};
 const setBank=async(bid:any)=>{E('');try{await api(`supervisor-expenses/${id}/bank`,{beneficiary:bid?Number(bid):null});changed()}catch(x:any){E(x.message)}};
 const name=(s.name||'').trim().toLowerCase();
 const pool=(saved?.items||[]).filter((b:any)=>!b.archived||b.id===p.bank?.id);
 const isMatch=(b:any)=>p.used_before.includes(b.id)||[b.employee_name,b.name].some((x:any)=>(x||'').trim().toLowerCase()===name);
 const ranked=[...pool.filter(isMatch),...pool.filter((b:any)=>!isMatch(b))];
 const approved=p.status==='Approved';
 const fullyPaid=p.state==='Paid';
 // Approved with nothing to pay: the advance covered the sheet, or more (a minus sheet: the supervisor owes the rest).
 const settled=approved&&!Number(p.approved_amount)&&!Number(p.paid);
 const owes=settled?Number(s.settlement?.excess||0):0;
 const bankLocked=p.status==='Rejected'||fullyPaid||!canWrite;
 const pay=async()=>{
  const amt=amount.trim();
  const to=bankMode?p.bank?.name:(paidTo.trim()||s.name);
  if(!window.confirm(`Confirm you checked the signed final expense sheet. Record ${inr(amt)} paid to ${to} by ${mode} on ${ddmmyyyy(paidOn)}${paidFrom?' from '+paidFrom:''}?${Number(amt)<Number(p.balance)?` ${inr(Number(p.balance)-Number(amt))} will still be due.`:''}`))return;
  await api('supervisor-payments',{signed_sheet:true,paid_on:paidOn,paid_from:paidFrom,mode,paid_to:bankMode?'':paidTo,items:[{sheet:id,amount:amt}]});Am(null);PT('');M('Payment recorded.');changed()};
 return <div className="panel pad fs-paypanel">
  <div className="row gap" style={{justifyContent:'space-between',alignItems:'center',flexWrap:'wrap'}}><h3 style={{margin:0}}>Approval and payment</h3>{settled?<span className={'pill '+(owes>0?'red':'good')}>{owes>0?`Nothing to pay · supervisor owes ${inr(String(owes))}`:'Nothing to pay'}</span>:<StatePill state={p.state}/>}</div>
  <Steps state={p.state} settled={settled}/>
  {p.status==='Draft'&&<>
   {p.status_note&&<Note kind="warn">Returned to draft: {p.status_note}</Note>}
   {p.compared&&!p.open_upload&&<div className="fs-next"><div><b>✓ Compared with the supervisor's sheet.</b> Final sheet saved {stamp(p.compared.settled_at)}{p.compared.total?': '+inr(p.compared.total):''}.<small>{p.blockers.length?'One more thing before it can go for approval (below).':'Next step: send it for checking (first check, second check, coordinator, then Signatory approval).'}</small></div></div>}
   {p.blockers.length>0?<Note kind="warn"><b>Before sending for checking:</b> {p.blockers.join(' ')} {p.open_upload&&compare&&<button className="textbtn" onClick={()=>compare(p.open_upload)}>Open the comparison</button>}</Note>
    :<p className="muted small" style={{margin:'0 0 8px'}}>{Number(s.settlement?.excess)>0?`Nothing is payable: the supervisor owes − ${inr(s.settlement.excess)}.`:`${inr(s.checks?.payable_total)} is payable to the supervisor.`} Once sent, the sheet is locked while it is checked and approved.{!p.compared?' No supervisor sheet was uploaded to compare; that is optional.':''}</p>}
   {canWrite&&<div className="row gap"><Busy label="Send for checking" disabled={p.blockers.length>0} run={()=>act('Submit')}/>{s.checks?.provisional&&<span className="muted small">Some rate rules are still waiting for Signatory approval in Expense limits.</span>}</div>}
  </>}
  {p.status==='Submitted'&&<>
   <p style={{margin:'0 0 8px'}}>Sent by <b>{p.submitted_by||'—'}</b> on {stamp(p.submitted_at)}. {Number(s.settlement?.excess)>0?<>Nothing to pay: the supervisor owes <b style={{color:'#b42318'}}>− {inr(s.settlement.excess)}</b></>:<>Payable to the supervisor: <b>{inr(s.checks?.payable_total)}</b></>}.{rv?.stage&&rv.stage!=='Signatory approval'?` Now at: ${rv.stage.toLowerCase()} (see Checking above). The Signatory approves after that.`:isSign?' Check the lines and approve, or return it with the reason.':' Waiting for a Signatory to approve.'}</p>
   <div className="row gap">{isSign&&rv?.stage==='Signatory approval'&&<Busy label={Number(s.settlement?.excess)>0?`Approve (minus ${inr(s.settlement.excess)}, nothing to pay)`:`Approve ${inr(s.checks?.payable_total)}`} run={()=>act('Approve','Approve this sheet for payment. Add a note if you like (optional).')}/>}
    {canWrite&&<Busy cls="soft" label="Return to draft" run={()=>act('Return','Why is it going back to draft? (for example: bill missing for 12/09)',true)}/>}
    {canWrite&&<Busy cls="textbtn danger" label="Reject" run={()=>act('Reject','Reject this sheet? Type the reason. Nothing will be paid.',true)}/>}</div>
  </>}
  {p.status==='Rejected'&&<><Note kind="warn">Rejected: {p.status_note}</Note>{canWrite&&<Busy cls="soft" label="Return to draft" run={()=>act('Return','Why is this sheet being reopened?',true)}/>}</>}
  {approved&&<>
   {canWrite&&Number(p.paid)===0&&<button className="soft" onClick={async()=>{try{await act('Return','Why is this approved sheet going back to draft? It will need approval again.',true)}catch(e:any){E(e.message)}}}>Cancel approval and return to draft</button>}
   <div className="fs-sum" style={{marginTop:6}}>
    <div><span>Approved</span><b>{inr(p.approved_amount)}</b><small>by {p.approved_by} on {ddmmyyyy(String(p.approved_at||'').slice(0,10))}{p.approve_note?' · '+p.approve_note:''}</small></div>
    <div><span>Paid</span><b>{Number(p.paid)>0?inr(p.paid):'—'}</b><small>{p.payments.filter((x:any)=>!x.reversed).length} payment(s)</small></div>
    {owes>0?<div><span>Still to pay</span><b style={{color:'#b42318'}}>− {inr(String(owes))}</b><small>The supervisor owes this. It stays on Advances until a later sheet takes it off or it is returned.</small></div>
     :<div className={fullyPaid?'':'fs-pay'}><span>Still to pay</span><b>{inr(p.balance)}</b>{settled&&<small>The advance covered this sheet.</small>}</div>}
    <div><span>Pay to</span><b style={{fontSize:'1rem'}}>{p.bank?.name||'Not chosen'}</b><small>{p.bank?`····${String(p.bank.account_no).slice(-4)} · ${p.bank.bank||p.bank.ifsc}`:'Choose the bank account below'}</small></div>
   </div>
  </>}
  {p.status!=='Rejected'&&<div className="fs-bankrow">
   <L label="Pay to bank account">{bankLocked?<span className="fs-bankfixed">{p.bank?bankLabel(p.bank):'Not chosen'}</span>
    :<select value={p.bank?.id||''} onChange={e=>setBank(e.target.value)} aria-label="Bank account for this supervisor"><option value="">Choose a saved bank account…</option>{ranked.map((b:any)=><option key={b.id} value={b.id}>{isMatch(b)?'★ ':''}{bankLabel(b)}</option>)}</select>}</L>
   {!bankLocked&&<button className="soft small" onClick={()=>A(!adding)}><Plus size={13}/>New bank details</button>}
   {approved&&!fullyPaid&&p.bank&&<a className="soft small" href={`/api/supervisor-expenses/${id}/bank-sheet?paid_from=${encodeURIComponent(paidFrom)}`}><Download size={14}/>Bank payment sheet</a>}
  </div>}
  {adding&&<BankForm person="supervisor" initial={{employee_name:s.name,name:s.name,ulb:s.ulb,pc_name:s.pc_name,phone:s.phone,source:'Field supervisor'}} cancel={()=>A(false)}
   onSaved={async(bid:number)=>{A(false);await reloadSaved();await setBank(bid)}}/>}
  {!p.bank&&p.status!=='Rejected'&&<p className="muted small">★ marks accounts used before for {s.name}. The account can be chosen now or after approval; it never changes the amount.</p>}
  {approved&&!fullyPaid&&canWrite&&<div className="paybar">
   <div className="paybar-sum"><b>Record a payment</b><small>Choose how it was paid. For a part payment, type the amount paid; the rest stays due.</small></div>
   <L label="How paid"><select value={mode} onChange={e=>Mo(e.target.value)}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid on"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from"><input value={paidFrom} onChange={e=>PF(e.target.value)} placeholder={mode==='Cash'?'Office cash':'YES BANK / GPay'}/></L>
   {!bankMode&&<L label={mode==='UPI'?'Paid to (UPI ID or phone)':mode==='Cash'?'Received by':'Cheque in the name of'}><input value={paidTo} onChange={e=>PT(e.target.value)} placeholder={s.name}/></L>}
   <L label={`Amount paid (to pay ${inr(p.balance)})`}><input value={amount} onChange={e=>Am(e.target.value)} inputMode="decimal"/></L>
   <div style={{alignSelf:'end'}}><Busy label={`Mark ${/^\d+(\.\d{1,2})?$/.test(amount.trim())?inr(amount.trim())+' ':''}paid`} disabled={(bankMode&&!p.bank)||!(Number(amount)>0)} run={pay}/>{bankMode&&!p.bank&&<span className="muted small block">Choose the bank account above first, or pick UPI, Cash or Cheque.</span>}</div>
  </div>}
  {s.bills_awaited>0&&<Note kind="warn">{s.bills_awaited} line{s.bills_awaited===1?' is':'s are'} waiting for a bill. Paying is allowed; file the bill when it comes (Bill photos, or “Bill received” on the line). To keep the money back until then, use “Hold an amount” in Settlement.</Note>}
  {p.payments.length>0&&<div className="dt-wrap"><table className="dt"><thead><tr><th>Paid on</th><th>How paid</th><th>Paid to</th><th>Paid from</th><th className="num">Amount</th><th>Recorded by</th><th></th></tr></thead><tbody>
   {p.payments.map((x:any)=><tr key={x.id} className={x.reversed?'muted':''}><td>{ddmmyyyy(x.paid_on)}</td><td>{x.mode||'Bank transfer'}{x.utr&&<small><b>{x.utr}</b></small>}</td><td>{x.holder}{x.account_no?<small>····{String(x.account_no).slice(-4)} · {x.bank||x.ifsc}</small>:x.paid_to&&x.paid_to!==x.holder?<small>{x.paid_to}</small>:null}</td><td>{x.paid_from||'—'}</td><td className="num">{x.reversed?<s>{inr(x.amount)}</s>:inr(x.amount)}</td>
    <td>{x.author_name}<small>{stamp(x.created)}{x.source==='Sheet upload'?' · from uploaded sheet':''}</small></td>
    <td>{x.reversed?<span className="pill grey" title={x.reverse_reason}>Cancelled: {x.reverse_reason}</span>:canWrite&&<button className="textbtn small" onClick={async()=>{try{if(await cancelPayment(x.id,s.name,x.amount)){M('Payment cancelled.');changed()}}catch(e:any){E(e.message)}}}><Undo2 size={12}/>Cancel payment</button>}</td></tr>)}
  </tbody></table></div>}
  <ErrorText e={err}/>{msg&&<Note>{msg}</Note>}
 </div>;
}

/** Expenses → Pay supervisors: what is waiting, the weekly bank payment sheet, the upload after paying, and the paid list. */
export function PaySupervisors({user,open}:any){
 const [counts,,loadCounts]=useLoad<any>('supervisor-payments/counts',[]);
 const [f,F]=useState<any>({start:'',end:'',pc:'',search:'',mode:'',reversed:''});
 const q=Object.entries(f).filter(([,v])=>v).map(([k,v])=>`${k}=${encodeURIComponent(String(v))}`).join('&');
 const [data,err,load]=useLoad<any>('supervisor-payments?'+q,[q]);
 const [msg,M]=useState('');
 const refresh=()=>{load();loadCounts()};
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.type==='checkbox'?(e.target.checked?'1':''):e.target.value});
 const c=(k:string)=>counts?.[k]||{count:0,amount:'0'};
 return <div className="wb-grid">
  <Section title="Where the sheets are" sub="To pay one supervisor, open the sheet. To pay everyone together, use the two steps below.">
   <div className="summary4">
    <div><small>Waiting for Signatory approval</small><b>{c('Waiting for approval').count}</b></div>
    <div><small>Approved, not paid</small><b>{c('Unpaid').count}</b><small>{inr(c('Unpaid').amount)} to pay</small></div>
    <div><small>Part paid</small><b>{c('Part paid').count}</b><small>{inr(c('Part paid').amount)} still to pay</small></div>
    <div><small>Fully paid</small><b>{c('Paid').count}</b><small>{inr(c('Paid').amount)}</small></div>
   </div>
   {c('Draft').count>0&&<p className="muted small" style={{margin:0}}>Drafts not yet sent: {c('Draft').count}.</p>}
  </Section>
  <div className="twosteps"><WeeklySheet/>
  <UploadPaid done={(t:string)=>{M(t);refresh()}}/></div>
  <Section title="Paid supervisor expenses" sub="Every payment recorded against approved supervisor sheets."
   actions={<><a className="soft small" href={'/api/supervisor-payments/xlsx?'+q}><Download size={14}/>Download Excel</a><Reload load={refresh}/></>}>
   <div className="fields six">
    <L label="Paid between"><input type="date" value={f.start} onChange={set('start')}/></L>
    <L label="and"><input type="date" value={f.end} onChange={set('end')}/></L>
    <L label="Project Coordinator (PC)"><input list="fs-pay-pcs" value={f.pc} onChange={set('pc')} placeholder="All PCs — type a name"/></L>
    <L label="Search"><input value={f.search} onChange={set('search')} placeholder="Supervisor, account holder, UTR or ULB"/></L>
    <L label="How paid"><select value={f.mode} onChange={set('mode')}><option value="">All</option>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
    <label className="row gap small" style={{alignSelf:'end',paddingBottom:8}}><input type="checkbox" checked={!!f.reversed} onChange={set('reversed')}/>Also show cancelled payments</label>
   </div>
   <datalist id="fs-pay-pcs">{[...new Set((data?.items||[]).map((x:any)=>x.pc_name).filter(Boolean))].map((x:any)=><option key={x} value={x}/>)}</datalist>
   {data&&<div className="summary4"><div><small>Payments</small><b>{data.count}</b></div><div><small>Total paid</small><b>{inr(data.total)}</b></div></div>}
   <ErrorText e={err}/>{msg&&<Note>{msg}</Note>}
   <DataTable rows={data?.items||[]} initialSort="paid_on" onRow={open?(r:any)=>open(r.sheet):undefined} empty="No supervisor expenses marked paid yet. Approve a sheet, pay it from the bank payment sheet, then upload the filled sheet above or mark it paid on the sheet." cols={[
    {key:'paid_on',label:'Paid on',date:true},{key:'mode',label:'How paid',render:(r:any)=><>{r.mode||'Bank transfer'}{r.utr&&<small><b>{r.utr}</b></small>}</>},
    {key:'supervisor_name',label:'Field supervisor',render:(r:any)=><>{r.supervisor_name}<small>{r.supervisor_code} · {r.ulb||'no ULB'}</small></>},
    {key:'holder',label:'Paid to',render:(r:any)=><>{r.holder}{r.account_no&&<small className="block muted">····{String(r.account_no).slice(-4)} · {r.bank||r.ifsc}</small>}</>},
    {key:'amount',label:'Amount',money:true},{key:'paid_from',label:'Paid from'},{key:'pc_name',label:'PC'},
    {key:'period_start',label:'Expense period',render:(r:any)=>`${ddmmyyyy(r.period_start)} – ${ddmmyyyy(r.period_end)}`},
    {key:'author_name',label:'Recorded by',render:(r:any)=><>{r.author_name}<small className="block muted">{stamp(r.created)}{r.source==='Sheet upload'?' · uploaded':''}</small></>},
    {key:'reversed',label:'',render:(r:any)=>r.reversed?<span className="pill grey" title={r.reverse_reason}>Cancelled: {r.reverse_reason}</span>:<button className="textbtn small" onClick={async(e)=>{e.stopPropagation();try{if(await cancelPayment(r.id,r.supervisor_name,r.amount)){M(`Payment to ${r.supervisor_name} cancelled.`);refresh()}}catch(x:any){M(x.message)}}}><Undo2 size={12}/>Cancel payment</button>}]}/>
  </Section></div>;
}

/** Says how much the chosen dates cover, and what approved work they leave out. */
export function InDates({from,to,rows,loaded,show}:any){
 if(!loaded)return null;
 const inside=rows.filter((r:any)=>r.from>=from&&r.to<=to),out=rows.filter((r:any)=>!inside.includes(r));
 const say=(xs:any[])=>`${xs.length} sheet${xs.length===1?'':'s'}, ${inr(sum(xs.map((x:any)=>String(x.amount||'0'))))}`;
 const first=[from,...out.map((x:any)=>x.from)].sort()[0],last=[to,...out.map((x:any)=>x.to)].sort().slice(-1)[0];
 return <div className={'wb-note indates'+(out.length?' warn':'')} role="status"><span>Still to pay in these dates: <b>{say(inside)}</b>.{out.length>0&&<> Approved but outside these dates: <b>{say(out)}</b>.</>}</span>{out.length>0&&<button className="soft small" onClick={()=>show(first,last)}>Include {out.length===1?'it':'them'}</button>}</div>;
}

function WeeklySheet(){
 const [all]=useLoad<any>('supervisor-expenses?summary=true',[]);
 const [from,F]=useState(()=>expensePeriod(today())[0]),[to,T]=useState(()=>expensePeriod(today())[1]),[which,W]=useState('unpaid'),[paidFrom,PF]=usePaidFrom(),[remark,R]=useState('');
 const [err,E]=useState('');
 const ready=from&&to&&from<=to;
 const href=`/api/supervisor-payments/bank-sheet?start=${from}&end=${to}&rows=${which}&paid_from=${encodeURIComponent(paidFrom)}&remark=${encodeURIComponent(remark)}`;
 return <Section step={1} title="Weekly bank payment sheet" sub="Download one Excel with every approved sheet and bank account, and pay from it.">
  <div className="fields six">
   <L label="Expense period from"><input type="date" value={from} onChange={e=>F(e.target.value)}/></L>
   <L label="to"><input type="date" value={to} onChange={e=>T(e.target.value)}/></L>
   <L label="Which sheets"><select value={which} onChange={e=>W(e.target.value)}><option value="unpaid">Only amounts still to pay</option><option value="all">Every approved sheet, showing what is paid</option></select></L>
   <L label="Paid from (Bank / GPay)"><input value={paidFrom} onChange={e=>PF(e.target.value)}/></L>
   <L label="Remark on the sheet (optional)"><input value={remark} onChange={e=>R(e.target.value)} placeholder="e.g. FS EXPENSES"/></L>
  </div>
  <div className="row gap"><a className={'primary'+(ready?'':' disabled')} href={ready?href:undefined} onClick={async e=>{e.preventDefault();if(!ready){E('Choose the from and to dates.');return}E('');const r=await fetch(href);if(!r.ok){const b=await r.json().catch(()=>({}));E(b.detail||'Could not prepare the sheet.');return}const blob=await r.blob();const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=`Supervisor-bank-payments-${from}-to-${to}.xlsx`;a.click();URL.revokeObjectURL(a.href)}}><Download size={14}/>Download weekly sheet</a></div>
  {ready&&<InDates from={from} to={to} loaded={!!all} rows={(all?.items||[]).filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).map((x:any)=>({from:x.period_start,to:x.period_end,amount:x.balance}))} show={(a:string,b:string)=>{F(a);T(b)}}/>}
  <ErrorText e={err}/>
  <p className="muted small">Supervisors without a bank account show in red: choose their account on the sheet first. After paying, enter the payment date in the yellow column. For a part payment, change AMOUNT to what was paid. Then upload the file in step 2.</p>
 </Section>;
}

function UploadPaid({done}:any){
 const [doc,D]=useState<any>(null),[preview,P]=useState<any>(null),[err,E]=useState(''),[busy,B]=useState(false);
 const [paidOn,PO]=useState(today()),[paidFrom,PF]=usePaidFrom();
 const read=async(id:number)=>{E('');P(null);try{P(await api('supervisor-payments/import',{document:id,paid_on:paidOn,paid_from:paidFrom}))}catch(x:any){E(x.message)}};
 return <Section step={2} title="Upload the paid bank sheet" sub="Fill in the payment dates and upload the same Excel. You see the list before anything is saved.">
  <div className="fields six">
   <L label="Filled bank payment sheet (.xlsx)"><input type="file" accept=".xlsx" disabled={busy} onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;B(true);try{const fd=new FormData();fd.append('file',file);const r=await api('upload',fd);const id=r.files?.[0]?.id;if(!id)throw Error(r.files?.[0]?.error||'Upload failed.');D({id,name:file.name});await read(id)}catch(x:any){E(x.message)}finally{B(false)}}}/></L>
   <L label="Payment date (if the sheet has none)"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from bank (if the sheet has none)"><input value={paidFrom} onChange={e=>PF(e.target.value)}/></L>
   {doc&&<div className="field"><span>&nbsp;</span><button className="soft" onClick={()=>read(doc.id)}>Read the file again</button></div>}
  </div>
  {busy&&<p className="muted">Reading the sheet…</p>}<ErrorText e={err}/>
  {preview&&<>
   <Note kind={preview.ready.length?'info':'warn'}>{preview.file}: {preview.ready.length} supervisor sheet(s) ready to mark paid, total {inr(preview.total)}.{preview.skipped.length?` ${preview.skipped.length} row(s) will be skipped (see why below).`:''}{preview.utr_shared?.length?` One UTR covers several supervisors (bulk transfer): ${preview.utr_shared.join(', ')}.`:''}</Note>
   {preview.ready.length>0&&<DataTable search={false} rows={preview.ready} cols={[{key:'name',label:'Field supervisor'},{key:'period',label:'Expense period'},{key:'amount',label:'Amount paid',render:(r:any)=><>{inr(r.amount)}{r.part&&<small className="warn">Part payment · {inr(Number(r.balance)-Number(r.amount))} still due</small>}</>},{key:'paid_on',label:'Paid on',date:true},{key:'paid_from',label:'Paid from'}]}/>}
   {preview.skipped.length>0&&<details><summary>Skipped rows ({preview.skipped.length})</summary><DataTable search={false} rows={preview.skipped} cols={[{key:'name',label:'Field supervisor'},{key:'reason',label:'Why skipped'}]}/></details>}
   <div className="row gap"><button className="soft" onClick={()=>{P(null);D(null)}}>Cancel</button>
    {preview.ready.length>0&&<Busy label={`Mark ${preview.ready.length} paid · ${inr(preview.total)}`} confirm={`Confirm you checked every signed final expense sheet. Mark ${preview.ready.length} supervisor sheet(s) as paid from ${preview.file}?`} run={async()=>{const r=await api('supervisor-payments/import',{document:doc.id,paid_on:paidOn,paid_from:paidFrom,commit:true,signed_sheet:true});P(null);D(null);done(`Marked ${r.count} supervisor sheet(s) paid from the uploaded sheet · ${inr(r.total)}.`)}}/>}</div>
  </>}
 </Section>;
}
