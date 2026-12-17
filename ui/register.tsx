import React from 'react';
import {Field,money,sum} from './lib';
export function WageSummary({claims,open}:any){
 const grouped=new Map<string,any[]>();
 for(const c of claims){grouped.set(c.ulb,[...(grouped.get(c.ulb)||[]),c])}
 if(!grouped.size)return <p className="pad muted">No wages match this ULB and reporting period.</p>;
 return <div className="pad">{Array.from(grouped).map(([ulb,records])=><details open className="rec" key={ulb}><summary><strong>{ulb}</strong> · {new Set(records.map(c=>c.person)).size} employee(s) · gross {money(sum(records.map(c=>c.gross)))}</summary><div className="tablewrap"><table className="sheetGrid"><thead><tr>{['Employee Name','Employee ID','Total Code','Wages type','Period','Gross','Deductions','Hold','Remaining'].map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>{records.map(c=><tr key={c.id}><td><button className="textbtn" onClick={()=>open(c.id)}>{c.employee_name}</button></td><td>{c.employee_id??'—'}</td><td>{c.total_code??'—'}</td><td>{c.categories.join(', ')}</td><td>{c.start} – {c.end}</td>{[c.gross,c.deductions,c.hold_amount,c.balance].map((v,i)=><td key={i}>{money(v)}</td>)}</tr>)}</tbody></table></div></details>)}</div>
}
export const FIELD_SUPERVISOR_ROLES=['FS','PCS'];
export function ExpenseFilters({people,records,filters,change}:any){
 const team=people.filter(p=>FIELD_SUPERVISOR_ROLES.includes(p.role));
 const ulbs=[...new Set([...team.map(p=>p.ulb),...records.map(c=>c.ulb)].filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'en-IN',{numeric:true,sensitivity:'base'}));
 const pcs=[...new Set(team.filter(p=>p.role==='PCS').map(p=>p.name))].sort((a,b)=>String(a).localeCompare(String(b),'en-IN',{numeric:true,sensitivity:'base'}));
 const has=(a:string,b:string)=>!b||String(a||'').toLowerCase().includes(b.trim().toLowerCase());
 const pcOf=(p:any)=>p.role==='PCS'?p.name:people.find(x=>x.id===p.pcs)?.name||'';
 const fss=[...new Set(team.filter(p=>p.role==='FS'&&has(pcOf(p),filters.pc_name)&&has(p.ulb,filters.ulb)).map(p=>p.name))].sort((a,b)=>String(a).localeCompare(String(b),'en-IN',{numeric:true,sensitivity:'base'}));
 const box=(key:string,label:string,list:string[],ph:string)=><label className="field"><span>{label}</span><input list={'expense-'+key} placeholder={ph} value={filters[key]} onChange={e=>change({...filters,[key]:e.target.value})}/><datalist id={'expense-'+key}>{list.map(v=><option key={v}>{v}</option>)}</datalist></label>;
 return <div className="registerFilter">{box('ulb','ULB',ulbs,'All ULBs')}{box('pc_name','Project Coordinator (PC)',pcs,'All PCs — type a name')}{box('fs_name','Field supervisor',fss,'All field supervisors — type a name')}</div>
}
export function RegisterFilters({people,records,filters,change}:any){
 const candidates=people.filter(p=>!filters.ulb||p.ulb===filters.ulb||records.some(r=>r.person===p.id&&r.ulb===filters.ulb));
 const selected=candidates.find(p=>p.id==filters.person);
 const ulbs=[...new Set([...people.map(p=>p.ulb),...records.map(c=>c.ulb)].filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'en-IN',{numeric:true,sensitivity:'base'}));
 return <div className="registerFilter"><label className="field"><span>ULB Name</span><input aria-label="Filter by ULB Name" list="roster-ulbs" placeholder="All ULBs" value={filters.ulb} onChange={e=>change({...filters,ulb:e.target.value,person:''})}/><datalist id="roster-ulbs">{ulbs.map((v:string)=><option key={v}>{v}</option>)}</datalist></label>
 <Field label="Employee Name" required={false} options={candidates.map(p=>[p.id,p.name+' · '+p.role+' · #'+p.id])} value={filters.person} onChange={e=>change({...filters,person:e.target.value})}/><div><small>Employee ID</small><b>{selected?.employee_id??'—'}</b></div><div><small>Total Code</small><b>{selected?.total_code??'—'}</b></div><small className="lookupState">Scanify API pending · local team directory</small></div>
}
