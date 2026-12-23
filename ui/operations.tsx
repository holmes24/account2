import React,{useState} from 'react';
import {api,badge,Empty,Field,Form,Modal,money,shortDate,sum} from './lib';

const next={Draft:'Pending Verification','Pending Verification':'Verified',Verified:'Awaiting Approval','Awaiting Approval':'Approved',Approved:'Payment Processing','On Hold':'Draft'};
export function PaymentBatches({s,user,refresh,open}:any){
 const [chosen,C]=useState(null),[ids,I]=useState<string[]>([]);
 const batches=s.batches||[],claimed=new Set(batches.filter(b=>b.status!=='Rejected').flatMap(b=>b.items.map(i=>i.claim)));
 const available=s.claims.filter(c=>c.stage==='Approved'&&!claimed.has(c.id)&&Number(c.balance)>0);
 return <section className="panel"><div className="panelhead"><h2>Payment batches</h2><button className="soft" onClick={()=>{I([]);C({new:true})}}>Create batch</button></div>
 <div className="pad">{batches.length===0?<p className="muted">Approved submissions can be grouped for verification and payment.</p>:batches.map(b=><details className="rec" key={b.id}><summary><strong>{b.name}</strong> · {badge(b.payment_status)} · {money(b.remaining)} remaining{Number(b.recovery)>0&&<> · {money(b.recovery)} to recover</>}{b.stale&&<> · Balance changed</>}</summary>
 {b.stale&&<p className="error">A claim changed after batching. Reject this batch and group only the amounts still due.</p>}<div className="tablewrap"><table><thead><tr>{['Employee','Submission','ULB','Batch amount','Outstanding','To recover'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{b.items.map(i=><tr key={i.claim}><td>{i.employee}</td><td><button className="textbtn" onClick={()=>open(i.claim)}>{i.title}</button></td><td>{i.ulb}</td><td>{money(i.opening_balance)}</td><td>{money(i.remaining)}</td><td>{money(i.recovery)}</td></tr>)}</tbody></table></div>{next[b.status]&&<button className="soft" onClick={()=>C(b)}>Review batch</button>}</details>)}</div>
 {chosen&&<Modal title={chosen.new?'Create payment batch':'Review '+chosen.name} onClose={()=>C(null)}><Form label={chosen.new?'Create batch':'Confirm decision'} cancel={()=>C(null)} onSave={async d=>{await api('payment-batches'+(chosen.new?'':'/'+chosen.id),chosen.new?{name:d.name,claims:ids}:{...d,version:chosen.version});await refresh();C(null)}}>
 {chosen.new?<><Field name="name" full label="Batch name"/><div className="full"><h3>Approved submissions</h3>{available.length===0&&<p className="muted">No approved, unbatched submissions.</p>}{available.map(c=><label className="listrow" key={c.id}><input type="checkbox" checked={ids.includes(String(c.id))} onChange={e=>I(e.target.checked?[...ids,String(c.id)]:ids.filter(i=>i!==String(c.id)))}/>{c.employee_name} · {c.title} · {money(c.balance)}</label>)}</div></>:<><Field name="status" label="Decision" options={[...(chosen.stale||next[chosen.status]==='Approved'&&user.role!=='Signatory'?[]:[next[chosen.status]]),...(chosen.status==='On Hold'?[]:['On Hold']),'Rejected']}/><Field name="note" label="Decision remarks" type="textarea" full required={false}/></>}</Form></Modal>}</section>
}
export function Analytics({claims,open}:any){
 const [by,B]=useState('ULB'),[selected,V]=useState(''),[metric,M]=useState('Claimed expenses');
 const metrics={
 'Claimed expenses':c=>c.kind==='Expenses'?c.gross:null,'Approved expenses':c=>c.kind==='Expenses'&&['Approved','Paid'].includes(c.stage)?c.approved_net:null,'Pending expenses':c=>c.kind==='Expenses'&&['Submitted','Verified','On hold'].includes(c.stage)?c.gross:null,
 'Wages':c=>c.kind==='Wages'?c.gross:null,'Advance requests':c=>c.kind==='Advances'?c.gross:null,'Approved payable':c=>c.stage==='Approved'&&c.kind!=='Advances'?c.payable:null,'Recoverable':c=>c.recoverable,'On hold':c=>c.hold_amount,'Approved deductions':c=>c.deductions,'Allocated payments':c=>c.kind!=='Advances'?c.allocated:null};
 const key=c=>by==='ULB'?c.ulb:by==='Employee'?c.employee_name:by==='Month'?c.start.slice(0,7):c.stage;
 const expenseCategories=new Map<string,any[]>();for(const c of claims.filter(c=>c.kind==='Expenses')){for(const [k,value] of Object.entries(c.category_totals||{}))expenseCategories.set(k,[...(expenseCategories.get(k)||[]),{...c,categoryValue:value}])}
 const groups=new Map<string,any[]>();
 for(const claim of claims){
   if(metrics[metric](claim)==null)continue;
   const label=key(claim)||'Unspecified';
   if(!groups.has(label))groups.set(label,[]);
   groups.get(label)!.push(claim);
 }
 const ranked=Array.from(groups,([label,records])=>({
   label,records,amount:sum(records.map(metrics[metric]))
 })).sort((a,b)=>Number(b.amount)-Number(a.amount)||a.label.localeCompare(b.label));
 const filtered=groups.get(selected)||[];
 const count=ranked.reduce((total,row)=>total+row.records.length,0);
 return <div className="pad"><div className="sheetPick"><Field label="Measure" options={Object.keys(metrics)} value={metric} onChange={e=>{M(e.target.value||'Claimed expenses');V('')}}/><Field label="Group records by" options={['ULB','Employee','Month','Approval status']} value={by} onChange={e=>{B(e.target.value||'ULB');V('')}}/></div>
 <header className="claimsSummary"><div><h3>{metric}</h3><small>{count} matching {count===1?'claim':'claims'}</small></div><strong>{money(sum(ranked.map(row=>row.amount)))}</strong></header>
 <div className="tablewrap"><table className="sheetGrid"><caption>{metric} by {by}</caption><thead><tr><th>{by}</th><th>Submissions</th><th>Amount</th></tr></thead><tbody>{ranked.map(row=><tr key={row.label}><td><button className="textbtn" aria-pressed={selected===row.label} onClick={()=>V(selected===row.label?'':row.label)}>{row.label}</button></td><td>{row.records.length}</td><td>{money(row.amount)}</td></tr>)}</tbody></table></div>
 {metric==='Claimed expenses'&&expenseCategories.size>0&&<details className="rec"><summary>Expenses by category</summary>{Array.from(expenseCategories).map(([k,rs])=><details className="rec" key={k}><summary>{k} · {money(sum(rs.map(r=>r.categoryValue)))}</summary>{rs.map(r=><button key={r.id} className="textbtn" onClick={()=>open(r.id)}>{r.title} · {money(r.categoryValue)}</button>)}</details>)}</details>}{groups.size===0&&<p className="muted">No matching submissions.</p>}{filtered.length>0&&<div><h3>{selected}</h3>{filtered.map(c=><button className="register" key={c.id} onClick={()=>open(c.id)}>{c.title} · {c.employee_name} · {money(metrics[metric](c))}</button>)}</div>}</div>
}
