import React,{useState} from 'react';
import {Plus,X} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,L,inr,Signed,ddmmyyyy} from './workbench';

/* The settlement at the foot of a supervisor's sheet, worked out the way the accountant writes it on paper:
   Total expense, less deductions, less advance, less company QR payment = payable, "say Rs." in whole rupees. */

const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const neg=(v:any)=>Number(v)>0?'− '+inr(v):'₹0';

export const PAY_MODES=['Bank transfer','UPI','Cash','Cheque'];
export const REF_LABEL:any={'Bank transfer':'UTR','UPI':'UPI transaction ID','Cash':'Voucher no. (optional)','Cheque':'Cheque no.'};

/** Record money given to a field supervisor before their sheet: an advance, or an expense paid at once whose bill comes later. */
export function AdvanceForm({supervisor,name,close,saved,kind='Advance',existing}:any){
 const [p,P]=useState(()=>existing?{date:existing.date,amount:existing.amount,mode:existing.mode||'Cash',paid_from:existing.paid_from||'',reference:existing.reference||'',note:existing.note||'',kind:existing.kind,reason:''}:{date:today(),amount:'',mode:'Bank transfer',paid_from:'',reference:'',note:'',kind});
 const [err,E]=useState('');
 const now=p.kind==='Paid before bill',qrAdv=p.kind==='Advance for QR payments';
 return <Modal title={now?`Pay ${name} now, settle when the bill comes`:`Advance given to ${name}`} sub={now?'Use this when you pay an expense straight away (hotel, travel, an urgent purchase) before the sheet or bill arrives. When the sheet comes, take it off there, like an advance.':'Enter it once here. Adjust it later on the expense sheet it is spent against; what is not adjusted stays outstanding.'} onClose={close}>
  <div className="pad"><div className="fields">
   <L label="What is this"><select value={p.kind} onChange={e=>P({...p,kind:e.target.value})}><option value="Advance">Advance for expenses (before the work)</option><option value="Advance for QR payments">Advance for daily QR payments</option><option value="Paid before bill">Expense paid now, bill or sheet later</option></select></L>
   <L label="Date paid"><input type="date" value={p.date} onChange={e=>P({...p,date:e.target.value})}/></L>
   <L label="Amount (₹)"><input inputMode="decimal" value={p.amount} onChange={e=>P({...p,amount:e.target.value})} placeholder="e.g. 2000"/></L>
   <L label="How paid"><select value={p.mode} onChange={e=>P({...p,mode:e.target.value})}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid from (optional)"><input value={p.paid_from} onChange={e=>P({...p,paid_from:e.target.value})} placeholder="e.g. YES BANK, office cash"/></L>
   <L label={now?'What was paid for':qrAdv?'QR payments for (what and which days)':'Note (optional)'} wide><input value={p.note} onChange={e=>P({...p,note:e.target.value})} placeholder={now?'e.g. hotel at Panvel, 3 nights':qrAdv?'e.g. daily auto and xerox by QR, 1 to 7 Dec':'e.g. for Nagpur trip'}/></L>
   {existing&&<L label="Reason for edit" wide><input value={p.reason} onChange={e=>P({...p,reason:e.target.value})} placeholder="e.g. corrected amount or date"/></L>}
  </div><ErrorText e={err}/></div>
  <footer><button className="soft" onClick={close}>Cancel</button><button className="primary" onClick={async()=>{E('');try{await api(existing?`supervisor-expenses/advances/${existing.id}/edit`:'supervisor-expenses/advances',{...p,supervisor});saved()}catch(x:any){E(x.message)}}}>{existing?'Save changes':'Save'}</button></footer>
 </Modal>;
}


/** One supervisor's account: money given before the sheet and how it was settled, and every sheet with what is paid. */
export function Statement({supervisor,close,open}:any){
 const [d,err,load]=useLoad<any>('supervisor-expenses/statement/'+supervisor,[supervisor]);
 const [add,A]=useState<string>('');
 if(!d)return <Modal title="Supervisor statement" onClose={close} wide><div className="pad">{err?<ErrorText e={err}/>:'Loading…'}</div></Modal>;
 const t=d.totals,sup=d.supervisor;
 return <Modal title={`${sup.name} · statement`} sub={[sup.code,sup.ulb||'No ULB',sup.pc_name?'PC '+sup.pc_name:'No PC'].join(' · ')} onClose={close} wide>
  <div className="pad">
   <div className="summary4">
    <div><small>Advance money with the supervisor</small><b>{inr(t.outstanding)}</b><small>given {inr(t.given)} · taken off sheets {inr(t.adjusted)} · returned {inr(t.returned)}</small></div>
    <div><small>Overdue (over 7 days, not settled)</small><b className={Number(t.overdue)>0?'warn':''}>{inr(t.overdue)}</b></div>
    <div><small>Approved expenses still to pay</small><b>{inr(t.to_pay)}</b><small>paid so far {inr(t.paid)}{Number(t.not_yet_approved)>0?` · ${inr(t.not_yet_approved)} not yet approved`:''}</small></div>
    <div><small>Overall</small><b>{t.net_side==='even'?'Even':inr(t.net)}</b><small>{t.net_side==='company owes'?'The company still owes the supervisor':t.net_side==='supervisor holds'?'The supervisor still holds company money':'Nothing owed either way'}</small></div>
   </div>
   <div className="row gap mt"><button className="soft small" onClick={()=>A('Advance')}><Plus size={13}/>Record advance</button><button className="soft small" onClick={()=>A('Paid before bill')}><Plus size={13}/>Pay now, bill later</button></div>
   <h3 className="mt">Advances and money paid before the bill</h3>
   <div className="dt-wrap"><table className="dt"><thead><tr><th>Date</th><th>What</th><th>Details</th><th className="num">Given</th><th className="num">Settled</th><th className="num">Still with supervisor</th></tr></thead><tbody>
    {d.entries.length?d.entries.map((e:any)=><tr key={e.id}><td>{ddmmyyyy(e.date)}</td><td>{e.what}</td><td>{e.detail||'—'}{e.sheet&&open&&<button className="textbtn small" onClick={()=>open(e.sheet)}>Open sheet</button>}</td><td className="num">{e.given?inr(e.given):''}</td><td className="num">{e.settled?'− '+inr(e.settled):''}</td><td className="num"><b>{inr(e.balance)}</b></td></tr>)
     :<tr><td colSpan={6} className="muted">No advances given.</td></tr>}
   </tbody></table></div>
   <h3 className="mt">Expense sheets</h3>
   <div className="dt-wrap"><table className="dt"><thead><tr><th>Period</th><th className="num">Claimed</th><th className="num">Cuts</th><th className="num">Advance taken off</th><th className="num">Other (QR, held, old balance)</th><th className="num">Payable</th><th>Status</th><th>Payments</th></tr></thead><tbody>
    {d.sheets.length?d.sheets.map((x:any)=><tr key={x.id} className={open?'clickable':''} onClick={()=>open&&open(x.id)}><td>{ddmmyyyy(x.period_start)} – {ddmmyyyy(x.period_end)}</td><td className="num">{inr(x.total)}</td><td className="num">{Number(x.deductions)>0?'− '+inr(x.deductions):''}</td><td className="num">{Number(x.advance)>0?'− '+inr(x.advance):''}</td><td className="num">{(o=>o>0?'− '+inr(String(o)):o<0?'+ '+inr(String(-o)):'')(Math.round((Number(x.less)-Number(x.deductions)-Number(x.advance))*100)/100)}</td><td className="num"><b><Signed v={x.net_payable} note="supervisor owes"/></b></td>
     <td>{x.state==='Paid'&&!Number(x.approved_amount)&&!Number(x.paid)?'Nothing to pay':x.state}{x.state==='Part paid'&&<small>{inr(x.balance)} still to pay</small>}</td><td>{x.pays.map((p:any,i:number)=><small key={i}>{ddmmyyyy(p.paid_on)} · {inr(p.amount)} · {p.mode}{p.utr?' '+p.utr:''}</small>)}</td></tr>)
     :<tr><td colSpan={8} className="muted">No expense sheets.</td></tr>}
   </tbody></table></div>
  </div>
  {add&&<AdvanceForm supervisor={sup.id} name={sup.name} kind={add} close={()=>A('')} saved={async()=>{A('');await load()}}/>}
 </Modal>;
}

/** Settlement block on one sheet. Changes are allowed while the sheet is a draft. */
export function Settlement({s,id,canWrite,changed,user}:any){
 const st=s.settlement;const draft=(s.pay?.status||'Draft')==='Draft'&&canWrite;
 const [form,F]=useState<any>(null),[err,E]=useState('');
 const [lp,LP]=useState<any>(null);
 const run=async(path:string,body:any)=>{E('');try{await api(path,{...body,version:s.version});F(null);LP(null);await changed()}catch(x:any){E(x.message)}};
 const last=st.last_paid;
 return <div className="panel pad fs-settle">
  <div className="fs-settle-grid">
   <div>
    <h3 style={{marginTop:0}}>Settlement</h3>
    <table className="fs-calc"><tbody>
     <tr><td>Total expenses claimed</td><td className="num">{inr(st.claimed)}</td></tr>
     <tr><td>Less deductions <small>(cuts marked on the lines)</small></td><td className={"num"+(Number(st.deductions)>0?" neg":"")}>{neg(st.deductions)}</td></tr>
     <tr className="sub"><td>Passed amount</td><td className="num">{inr(st.passed)}</td></tr>
     {st.adjustments.map((a:any)=><tr key={a.id}><td>{a.kind==='release'?'Add held amount released':'Less '+(a.kind==='advance'?(a.advance_kind==='Paid before bill'?'paid before bill':a.advance_kind==='Advance for QR payments'?'advance for QR payments':'advance given'):({qr:'paid by company QR',hold:'amount held back',oldbal:'old balance (Signatory confirmed)'} as any)[a.kind])} on {ddmmyyyy(a.date)}{a.reference?<small> ({a.reference})</small>:null}{(a.kind==='hold'||a.kind==='oldbal')&&a.note?<small> · {a.note}</small>:null}
      {draft&&<button className="textbtn danger small" title="Remove" onClick={()=>window.confirm('Remove this from the sheet?'+(a.kind==='advance'?' The advance goes back to outstanding.':a.kind==='release'?' The amount goes back to held.':''))&&run(`supervisor-expenses/adjustments/${a.id}/remove`,{})}><X size={12}/></button>}</td><td className={'num'+(a.kind==='release'?'':' neg')}>{a.kind==='release'?'+ '+inr(a.amount):neg(a.amount)}</td></tr>)}
     {Number(st.qr_lines)>0&&<tr><td>Less lines marked “paid by company QR”</td><td className="num neg">{neg(st.qr_lines)}</td></tr>}
     {Number(st.faulty_hold)>0&&<tr><td>Less faulty bills held <small>(not paid until a checker presses “Bill is fine now” or “Don't pay this bill”: {(st.faulty_lines||[]).map((f:any)=>`${ddmmyyyy(f.date)} ${f.description||''} ₹${f.held}`).join(', ')})</small></td><td className="num neg">{neg(st.faulty_hold)}</td></tr>}
     <tr className="sub"><td>Net payable</td><td className="num">{inr(st.net)}</td></tr>
     {Number(st.round_off)!==0&&<tr><td>Rounded off</td><td className="num">{Number(st.round_off)>0?'+ '+inr(st.round_off):'− '+inr(String(-Number(st.round_off)))}</td></tr>}
     {Number(st.excess)>0?<tr className="fs-say"><td>Supervisor owes (minus)</td><td className="num">− {inr(st.excess)}</td></tr>
      :<tr className="fs-say"><td>Payable to supervisor</td><td className="num">{inr(st.payable)}</td></tr>}
    </tbody></table>
    {Number(st.excess)>0&&<Note>This sheet is in minus: the advance taken off is {inr(st.excess)} more than the passed amount. Nothing is paid on this sheet. The {inr(st.excess)} stays on Advances as still to adjust, until it comes off a later sheet or is recorded as money returned.</Note>}
    {draft&&<div className="row gap mt" style={{flexWrap:'wrap'}}>
     <button className="soft small" onClick={()=>F({kind:'advance',advance:st.open_advances[0]?.id||'',amount:''})}><Plus size={13}/>Less advance / paid before bill</button>
     <button className="soft small" onClick={()=>F({kind:'qr',date:s.period_end,amount:'',reference:''})}><Plus size={13}/>Less company QR payment</button>
     <button className="soft small" onClick={()=>F({kind:'hold',date:s.period_end,amount:'',note:''})}><Plus size={13}/>Hold an amount</button>
     {st.open_holds.length>0&&<button className="soft small" onClick={()=>F({kind:'release',hold:st.open_holds[0].id,amount:''})}><Plus size={13}/>Release held amount</button>}
     {user?.role==='Signatory'&&<button className="soft small" onClick={()=>F({kind:'oldbal',amount:'',note:''})}><Plus size={13}/>Deduct old balance</button>}
    </div>}
    {form?.kind==='advance'&&<div className="fs-inline mt">
     {st.open_advances.length?<>
      <L label="Advance or payment to take off"><select value={form.advance} onChange={e=>F({...form,advance:e.target.value})}>{st.open_advances.map((a:any)=><option key={a.id} value={a.id}>{a.kind==='Paid before bill'?'Paid before bill':a.kind==='Advance for QR payments'?'Advance for QR payments':'Advance'} {ddmmyyyy(a.date)} · {inr(a.amount)}{Number(a.adjusted)>0?` (${inr(a.outstanding)} left)`:''}{a.reference?' · '+a.reference:''}</option>)}</select></L>
      <L label="Amount to take off"><input inputMode="decimal" value={form.amount} onChange={e=>F({...form,amount:e.target.value})} placeholder="All that is left"/></L>
      <button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/adjust`,form)}>Take off</button></>
      :<span className="muted small">No advance is outstanding for {s.name}. Record the advance first (below).</span>}
     <button className="textbtn small" onClick={()=>F(null)}>Cancel</button></div>}
    {form?.kind==='qr'&&<div className="fs-inline mt">
     <L label="Date paid"><input type="date" value={form.date} onChange={e=>F({...form,date:e.target.value})}/></L>
     <L label="Amount"><input inputMode="decimal" value={form.amount} onChange={e=>F({...form,amount:e.target.value})} placeholder="e.g. 3000"/></L>
     <L label="For / reference"><input value={form.reference} onChange={e=>F({...form,reference:e.target.value})} placeholder="e.g. Hotel bill QR"/></L>
     <button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/adjust`,form)}>Take off</button><button className="textbtn small" onClick={()=>F(null)}>Cancel</button></div>}
    {form?.kind==='hold'&&<div className="fs-inline mt">
     <L label="Amount to hold back"><input inputMode="decimal" value={form.amount} onChange={e=>F({...form,amount:e.target.value})} placeholder="e.g. 500"/></L>
     <L label="Reason"><input value={form.note} onChange={e=>F({...form,note:e.target.value})} placeholder="e.g. hotel bill to be verified with PC" style={{minWidth:240}}/></L>
     <button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/adjust`,form)}>Hold</button><button className="textbtn small" onClick={()=>F(null)}>Cancel</button></div>}
    {form?.kind==='oldbal'&&<div className="fs-inline mt">
     <L label="Old balance to deduct"><input inputMode="decimal" value={form.amount} onChange={e=>F({...form,amount:e.target.value})} placeholder="e.g. 1000"/></L>
     <L label="Which old balance"><input value={form.note} onChange={e=>F({...form,note:e.target.value})} placeholder="e.g. advance of 02/10 not settled" style={{minWidth:260}}/></L>
     <button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/adjust`,form)}>Deduct</button><button className="textbtn small" onClick={()=>F(null)}>Cancel</button>
     <span className="muted small">Only a Signatory can confirm this. It shows on the deduction side of this sheet.</span></div>}
    {form?.kind==='release'&&<div className="fs-inline mt">
     <L label="Held amount to release"><select value={form.hold} onChange={e=>F({...form,hold:e.target.value})}>{st.open_holds.map((h:any)=><option key={h.id} value={h.id}>{inr(h.left)} held on sheet {ddmmyyyy(h.period_start)}–{ddmmyyyy(h.period_end)}{h.note?' · '+h.note:''}</option>)}</select></L>
     <L label="Amount to release"><input inputMode="decimal" value={form.amount} onChange={e=>F({...form,amount:e.target.value})} placeholder="All of it"/></L>
     <button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/adjust`,form)}>Add to this sheet</button><button className="textbtn small" onClick={()=>F(null)}>Cancel</button></div>}
    <ErrorText e={err}/>
   </div>
   <div className="fs-side">
    <h4>Last paid expense</h4>
    {last?<p><b>{ddmmyyyy(last.date)}</b> · {inr(last.amount)}{last.period_start&&<><br/><span className="muted small">for {ddmmyyyy(last.period_start)} to {ddmmyyyy(last.period_end)}</span></>}<br/><span className="muted small">{last.source==='app'?'From payments recorded here.':'Typed in from the paper file.'}</span></p>
     :<p className="muted small">Not known. Type it from the paper file if older payments are not in FieldLedger.</p>}
    {st.last_notes.map((t:string,i:number)=><Note key={i} kind="warn">{t}</Note>)}
    {draft&&last?.source!=='app'&&!lp&&<button className="textbtn small" onClick={()=>LP({date:last?.date||'',amount:last?.amount||'',period_start:last?.period_start||'',period_end:last?.period_end||''})}>{last?'Change':'Type last paid expense'}</button>}
    {lp&&<div className="fs-inline col">
     <L label="Paid on"><input type="date" value={lp.date} onChange={e=>LP({...lp,date:e.target.value})}/></L>
     <L label="Amount"><input inputMode="decimal" value={lp.amount} onChange={e=>LP({...lp,amount:e.target.value})}/></L>
     <L label="For period from"><input type="date" value={lp.period_start} onChange={e=>LP({...lp,period_start:e.target.value})}/></L>
     <L label="to"><input type="date" value={lp.period_end} onChange={e=>LP({...lp,period_end:e.target.value})}/></L>
     <div className="row gap"><button className="primary small" onClick={()=>run(`supervisor-expenses/${id}/last-paid`,lp)}>Save</button><button className="textbtn small" onClick={()=>LP(null)}>Cancel</button></div></div>}
    <h4 className="mt">Advances not yet adjusted</h4>
    {st.open_advances.length?<ul className="fs-adv">{st.open_advances.map((a:any)=><li key={a.id}>{a.kind==='Paid before bill'?'Paid before bill ':''}{ddmmyyyy(a.date)} · <b>{inr(a.outstanding)}</b>{a.overdue&&<span className="pill red small">overdue</span>}{Number(a.adjusted)>0&&<span className="muted small"> of {inr(a.amount)}</span>}{a.reference&&<span className="muted small"> · {a.reference}</span>}</li>)}</ul>
     :<p className="muted small">None.</p>}
    <div className="row gap">{canWrite&&<button className="textbtn small" onClick={()=>F({kind:'new-advance'})}><Plus size={12}/>Record advance given</button>}<button className="textbtn small" onClick={()=>F({kind:'statement'})}>Full statement</button></div>
    {st.open_holds.length>0&&<><h4 className="mt">Held back on earlier sheets</h4><ul className="fs-adv">{st.open_holds.map((h:any)=><li key={h.id}><b>{inr(h.left)}</b> on {ddmmyyyy(h.period_start)}–{ddmmyyyy(h.period_end)}{h.note&&<span className="muted small"> · {h.note}</span>}</li>)}</ul></>}
   </div>
  </div>
  {form?.kind==='new-advance'&&<AdvanceForm supervisor={s.supervisor} name={s.name} close={()=>F(null)} saved={async()=>{F(null);await changed()}}/>}
  {form?.kind==='statement'&&<Statement supervisor={s.supervisor} close={async()=>{F(null);await changed()}}/>}
 </div>;
}

/** All advances given to field supervisors, with what is still to adjust. */
export function AdvancesSection({canWrite,supervisors,open}:any){
 const [all,setAll]=useState(false);
 const [list,err,load]=useLoad<any>('supervisor-expenses/advances'+(all?'':'?open=1'),[all]);
 const [add,A]=useState<any>(null);const [editing,Edit]=useState<any>(null);const [pick,Pk]=useState('');const [stmt,Stmt]=useState<number>(0);const [ret,Ret]=useState<any>(null),[rerr,RE]=useState('');
 const items=list?.items||[];
 const total=items.reduce((t:number,a:any)=>t+Number(a.outstanding||0),0);
 return <Section title="Advances and money paid before the bill" sub="Money given to a supervisor before their sheet: an advance, or an expense paid straight away. Each stays outstanding until it is taken off an expense sheet (Settlement, on the sheet) or returned. Over 7 days unsettled shows as overdue."
  actions={<span className="row gap"><input list="fs-adv-names" placeholder="Supervisor name" value={pick} onChange={e=>Pk(e.target.value)}/><datalist id="fs-adv-names">{supervisors.map((x:any)=><option key={x.id} value={x.name}>{x.code} · PC {x.pc_name}</option>)}</datalist>
   {(()=>{const who=()=>{const x=supervisors.find((y:any)=>y.name.toLowerCase()===pick.trim().toLowerCase());if(!x)window.alert('Pick a saved field supervisor from the list first.');return x};return <>
   {canWrite&&<button className="soft" onClick={()=>{const x=who();x&&A({...x,kind:'Advance'})}}><Plus size={14}/>Record advance</button>}
   {canWrite&&<button className="soft" onClick={()=>{const x=who();x&&A({...x,kind:'Paid before bill'})}}><Plus size={14}/>Pay now, bill later</button>}
   <button className="soft" onClick={()=>{const x=who();x&&Stmt(x.id)}}>Statement</button></>})()}</span>}>
  <div className="row gap" style={{marginBottom:8}}><label className="small"><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/> Show fully adjusted and cancelled advances too</label><span className="muted small">Outstanding: <b>{inr(String(total))}</b></span></div>
  <ErrorText e={err}/>
  <DataTable rows={items} cols={[{key:'supervisor_name',label:'Supervisor',render:(r:any)=><>{r.supervisor_name}<small>{r.supervisor_code} · PC {r.pc_name||'—'}</small></>},
   {key:'date',label:'Given on',render:(r:any)=><>{ddmmyyyy(r.date)}{r.overdue&&<span className="pill red">Overdue</span>}<small>{r.kind==='Paid before bill'?'Paid before bill':r.kind==='Advance for QR payments'?'Advance for QR payments':'Advance for expenses'}{r.mode?' · '+r.mode:''}</small></>},{key:'amount',label:'Amount',money:true},{key:'adjusted',label:'Taken off sheets',money:true},{key:'recovered',label:'Returned',render:(r:any)=>Number(r.recovered)>0?<>{inr(r.recovered)}{(r.returns||[]).map((x:any,i:number)=><small key={i}>{ddmmyyyy(x.date)}{x.mode?' · '+x.mode:''}</small>)}</>:'—',num:true},{key:'outstanding',label:'Still to adjust',money:true},
   {key:'reference',label:'Reference',render:(r:any)=><>{r.reference||'—'}<small>{[r.paid_from,r.note].filter(Boolean).join(' · ')}</small></>},
   {key:'against',label:'Taken off on',render:(r:any)=>r.cancelled?<span className="pill grey">Cancelled: {r.cancel_reason}</span>:(r.against||[]).map((j:any)=><small key={j.sheet}>{inr(j.amount)} on sheet {ddmmyyyy(j.period_start)}–{ddmmyyyy(j.period_end)}</small>)},
   {key:'id',label:'',render:(r:any)=><span className="row gap"><button className="textbtn small" onClick={()=>Stmt(r.supervisor)}>Statement</button><a className="textbtn small" target="_blank" rel="noopener" href={`/api/review/advance/${r.id}/print`}>Print form</a>{canWrite&&!r.cancelled?<span className="row gap">{r.can_edit&&<button className="textbtn small" onClick={()=>Edit(r)}>Edit</button>}{Number(r.outstanding)>0&&<button className="textbtn small" onClick={()=>Ret({adv:r,amount:'',rdate:today(),mode:'Cash',reference:''})}>Money returned</button>}{!Number(r.recovered)&&(r.against||[]).every((j:any)=>j.status==='Draft'||j.status==='Submitted')&&<Busy cls="textbtn danger small" label="Cancel" run={async()=>{const on=(r.against||[]).length?` It is taken off ${(r.against||[]).map((j:any)=>'the sheet '+ddmmyyyy(j.period_start)+'–'+ddmmyyyy(j.period_end)).join(' and ')}; ${inr(r.adjusted)} goes back on ${(r.against||[]).length>1?'those sheets':'that sheet'}.`:'';const reason=window.prompt(`Cancel this ${r.kind==='Paid before bill'?'pay-now':'advance'} entry?${on} Type the reason (for example: entered twice).`);if(!reason)return;await api(`supervisor-expenses/advances/${r.id}/cancel`,{reason});await load()}}/>}</span>:null}</span>}]}
   empty="No advances outstanding."/>
  {ret&&<Modal title={`Advance money returned by ${ret.adv.supervisor_name}`} sub={`Advance of ${inr(ret.adv.amount)} given ${ddmmyyyy(ret.adv.date)}; ${inr(ret.adv.outstanding)} not yet spent or returned.`} onClose={()=>Ret(null)}>
   <div className="pad"><div className="fields">
    <L label="Returned on"><input type="date" value={ret.rdate||today()} onChange={e=>Ret({...ret,rdate:e.target.value})}/></L>
    <L label="Amount returned (₹)"><input inputMode="decimal" value={ret.amount} onChange={e=>Ret({...ret,amount:e.target.value})} placeholder={`${ret.adv.outstanding} (all)`}/></L>
    <L label="How returned"><select value={ret.mode} onChange={e=>Ret({...ret,mode:e.target.value})}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   </div><ErrorText e={rerr}/></div>
   <footer><button className="soft" onClick={()=>Ret(null)}>Cancel</button><button className="primary" onClick={async()=>{RE('');try{await api(`supervisor-expenses/advances/${ret.adv.id}/return`,{date:ret.rdate||today(),amount:ret.amount,mode:ret.mode,reference:ret.reference});Ret(null);await load()}catch(x:any){RE(x.message)}}}>Save</button></footer>
  </Modal>}
  {add&&<AdvanceForm supervisor={add.id} name={add.name} kind={add.kind} close={()=>A(null)} saved={async()=>{A(null);Pk('');await load()}}/>}
  {editing&&<AdvanceForm supervisor={editing.supervisor} name={editing.supervisor_name} existing={editing} close={()=>Edit(null)} saved={async()=>{Edit(null);await load()}}/>}
  {stmt>0&&<Statement supervisor={stmt} open={open?(id:number)=>{Stmt(0);open(id)}:undefined} close={async()=>{Stmt(0);await load()}}/>}
 </Section>;
}
