import React,{useEffect,useState} from 'react';
import {api,Modal,badge,money,Empty} from './lib';

export function WageApprovals({user}:any){
 const [sheets,S]=useState<any[]>([]),[loading,L]=useState(true),[error,E]=useState(''),[selected,D]=useState<any>(null),[busy,B]=useState(false);
 async function refresh(){try{S(await api('wage-approval-sheets'));E('')}catch(x:any){E(x.message||'Could not load wage approval sheets.')}finally{L(false)}}
 useEffect(()=>{refresh()},[]);
 async function open(id:number){try{D(await api('wage-approval-sheets/'+id))}catch(x:any){E(x.message||'Could not open this sheet.')}}
 async function download(id:number){try{const res=await fetch('/api/wage-approval-sheets/'+id+'/xlsx');if(!res.ok){const e=await res.json();throw Error(e.detail||'Download failed.')}const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Wages-approval.xlsx';a.click();URL.revokeObjectURL(url)}catch(x:any){E(x.message||'Download failed.')}}
 async function approve(){if(!selected)return;B(true);try{await api('wage-approval-sheets/'+selected.id+'/approve',{version:selected.version,note:'Approved wage comparison sheet.'});await refresh();await open(selected.id)}catch(x:any){E(x.message||'Approval failed.')}finally{B(false)}}
 const comparisons=selected?.payload?.comparisons||[];
 return <>
  <section className="panel pad"><div className="panelhead"><div><h2>Wage approval sheets</h2><p className="muted">These are the final Accounts comparisons. Saving a sheet does not create a wage submission and does not pay anyone.</p></div></div>
   <div className="approvalPath"><div><b>1</b><span>Compare the field and Scanify sheets</span></div><div><b>2</b><span>Signatory reviews the saved Excel</span></div><div><b>3</b><span>Record any real payment separately</span></div></div>
   {error&&<p role="alert" className="error">{error}</p>}
   {loading?<p>Loading saved sheets…</p>:sheets.length?<div className="tablewrap"><table><thead><tr><th>ULB · period</th><th>Workers / groups</th><th>Approved plates</th><th>Amount</th><th>Status</th><th>Saved</th><th></th></tr></thead><tbody>{sheets.map(x=><tr key={x.id}><td><b>{x.ulb}</b><small>{x.period}</small></td><td>{x.people} people · {x.groups} groups</td><td>{x.plates}</td><td>{money(x.amount)}</td><td>{badge(x.status==='Submitted'?'Awaiting approval':x.status)}</td><td>{new Date(x.created).toLocaleDateString('en-IN')}</td><td><div className="row"><button className="soft" onClick={()=>open(x.id)}>View</button><button className="soft" onClick={()=>download(x.id)}>Download Excel</button></div></td></tr>)}</tbody></table></div>:<Empty title="No wage approval sheets yet" sub="Choose the field supervisor sheet and matching Scanify workbook to create one."/>}
  </section>
  {selected&&<Modal wide title={`${selected.ulb} · ${selected.period}`} sub={`Wage approval sheet · ${selected.status==='Submitted'?'Awaiting approval':selected.status}`} onClose={()=>D(null)}>
   <div className="pad"><div className="row spread"><div><b>Source files</b><p className="muted">Field: {(selected.field_sources||[selected.field_source]).filter(Boolean).map((x:any)=>x.name).join(', ')}<br/>Scanify: {(selected.accounts_sources||[selected.accounts_source]).filter(Boolean).map((x:any)=>x.name).join(', ')}<br/>Approval Excel: {selected.workbook?.name}</p></div><button className="soft" onClick={()=>download(selected.id)}>Download Excel</button></div>
    {comparisons.map((c:any,i:number)=><div className="linebox full" key={i}><h3>{c.field.payees?.join(', ')||c.field.identity}</h3><p className="muted">Group: {c.field.identity} · {c.field.ulb} · {c.field.period} · {c.field.payees?.length||1} payee(s)</p><div className="tablewrap"><table><thead><tr><th>Count type</th><th>Field sheet</th><th>Scanify</th><th>Approved · lower</th></tr></thead><tbody>{[['h','H · House'],['s','S · Scanning'],['l','L · Liquid'],['d','D · Dump'],['m','M · Other']].map(([k,label])=><tr key={k}><td>{label}</td><td>{c.field.categories[k]}</td><td>{c.system.categories[k]}</td><td><b>{c.approved_categories[k]}</b></td></tr>)}<tr><th>Total plates</th><th>{c.field_total}</th><th>{c.system_total}</th><th>{c.approved_total}</th></tr></tbody></table></div><div className="balancebar"><div>Rate per worker<b>{money(c.per_person_amount||c.calculated_amount)}</b></div><div>Workers paid<b>{c.field.payees?.length||1}</b></div><div>Group amount<b>{money(c.calculated_amount)}</b></div></div><p className="muted">{c.mapping} · Field reference: {c.field.reference||'—'} · Scanify name: {c.system.name} · Row: {c.system.source}</p></div>)}
    {selected.status==='Submitted'&&user?.role==='Signatory'&&<div className="row" style={{marginTop:12}}><button className="primary" disabled={busy} onClick={approve}>{busy?'Saving…':'Approve this wage sheet'}</button></div>}
    {selected.status==='Submitted'&&<p className="muted">This sheet is waiting for a Signatory’s review. Approval records the decision here; it does not make a payment.</p>}
    {selected.status==='Approved'&&<p className="flag">Approved by {selected.reviewer_name||'Signatory'} · {selected.reviewed?new Date(selected.reviewed).toLocaleString('en-IN'):''}. No payment is recorded by approving this sheet.</p>}
   </div>
  </Modal>}
 </>
}
