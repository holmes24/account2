import {scanifyTeam} from './scanify-team';
import React,{useEffect,useState} from 'react';
import {api} from './lib';
import {DataTable,Section,L,Note,ErrorText,Busy} from './workbench';

const cats=['h','s','l','d','m'];
const norm=(s:any)=>String(s??'').trim().replace(/\s+/g,' ').toLowerCase();

function approvalWorkers(staff:string, persons:any, sheet=''){
 const count=Number(persons);
 // The supervisor's sheet names every worker; Scanify often has only the login name.
 const written=scanifyTeam(sheet);
 const names=written.length>1&&written.length===count?written:scanifyTeam(staff);
 const expected=names.length>1?names.length:Number.isInteger(count)&&count>=1&&count<=20?count:names.length||1;
 return Array.from({length:expected},(_,i)=>({name:names.length===expected?names[i]:'',rate:'',person:''}));
}

const plates=(employee:any)=>cats.reduce((n,c)=>n+Number(employee?.categories?.[c.toUpperCase()]?.value||0),0);

export function SnapshotCounts({snap,doc,ulb,ready,overrides,updateStaff}:any){
 const [source,S]=useState<any>(null),[error,E]=useState(''),[assign,A]=useState<Record<string,string>>({}),[sameUlb,U]=useState('');
 useEffect(()=>{
  let active=true;
  if(doc)api('wages/field-source?doc='+encodeURIComponent(doc)).then(data=>{if(active)S(data)}).catch(e=>{if(active)E(e.message)});
  return ()=>{active=false};
 },[doc]);
 const employees=(snap.records||[]).filter(r=>r.worker_type==='Regular');
 const feNames=new Set((snap.records||[]).filter(r=>r.worker_type==='FE').map(r=>norm(r.emp_name)));
 const records=(source?.records||[]).map(g=>{
  if(!source?.ocr)return g;
  const counts=Object.fromEntries(cats.map(c=>[c,g.daily.length&&g.daily.every(d=>/^\d+$/.test(d[c]))?String(g.daily.reduce((n,d)=>n+Number(d[c]),0)):'']));
  return {...g,counts,period:'Photo · check counts'};
 });
 const groups=records.filter(g=>!feNames.has(norm(g.identity))&&(norm(g.ulb)===norm(ulb)||norm(g.ulb)===sameUlb)&&g.daily?.length&&g.daily.every(d=>d.date>=snap.from_date&&d.date<=snap.to_date));
 const others=[...new Map((source?.records||[]).filter(g=>g.ulb&&norm(g.ulb)!==norm(ulb)&&norm(g.ulb)!==sameUlb).map(g=>[norm(g.ulb),g.ulb])).entries()];
 const rows=groups.map(g=>{
  const matches=employees.filter(r=>norm(r.emp_name)===norm(g.identity));
  const id=assign[g.key]??(matches.length===1?String(matches[0].qr_emp_id):'');
  const employee=employees.find(r=>String(r.qr_emp_id)===id);
  return {g,id,employee};
 });
 const selected=rows.filter(r=>r.employee);
 const complete=selected.length>0&&rows.every(r=>r.employee||r.id==='skip')&&new Set(selected.map(r=>r.id)).size===selected.length;
 return <Section title="Scanify plate sheet" actions={<Busy label="Download Scanify sheet" run={async()=>{
 const res=await fetch('/api/scanify/snapshots/'+snap.id+'/xlsx',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(overrides)});
 if(!res.ok)throw Error('Could not generate the Scanify workbook.');
 const url=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=url;a.download='Scanify-snapshot-'+snap.id+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }}/>}>
 <DataTable rows={employees} empty="This snapshot contains no employees. Choose a populated snapshot or fetch the required period." cols={[{key:'qr_emp_id',label:'Scanify ID'},{key:'emp_name',label:'Scanify worker'},{key:'actual_staff',label:'Actual working staff',render:r=><input aria-label={'Actual working staff for '+r.emp_name} value={overrides[r.qr_emp_id]??r.emp_name} onChange={e=>updateStaff(r.qr_emp_id,e.target.value)}/>},...cats.map(c=>({key:'mapped_'+c,label:c.toUpperCase(),render:r=>r.categories?.[c.toUpperCase()]?.value??'—'})),...['house','street','liquid','dump','point','master_plate','street_master_plate','liquid_master_plate'].map(k=>({key:k,label:k.replaceAll('_',' '),num:true,render:r=>r[k]??'—'}))]}/>
 {!doc?<Note>When the supervisor sheet arrives, attach it above to compare its counts.</Note>:<>
 <h3>Supervisor count comparison</h3><ErrorText e={error}/>
 {source?.warnings?.map((w,i)=><Note key={i}>{w}</Note>)}
 {source&&!source.ocr&&<p>{groups.length} of {source.records.length} supervisor groups match this ULB and have all recorded dates within the snapshot. Check that both reports cover the same work period.</p>}
 {!groups.length&&others.map(([k,name])=><p key={k}>The supervisor’s sheet says ULB “{name}”. <button type="button" className="soft small" onClick={()=>U(k)}>It is the same as {ulb||'this ULB'}</button></p>)}
 {rows.map(({g,id,employee})=><div key={g.key} className="wcline"><b>{g.identity} · {g.period}</b><div className="fields">
 <L label="Scanify worker"><select value={id} onChange={e=>A({...assign,[g.key]:e.target.value})}><option value="">Choose matching employee</option>{employees.map(r=><option key={r.id} value={r.qr_emp_id}>{r.emp_name} · {r.qr_emp_id}</option>)}<option value="skip">Exclude this group</option></select></L>
 <L label="Actual working staff (editable)"><input value={overrides[id]??employee?.emp_name??''} disabled={!employee} onChange={e=>updateStaff(id,e.target.value)}/></L></div>
 <table className="dt"><thead><tr><th>Counts</th>{cats.map(c=><th key={c}>{c.toUpperCase()}</th>)}</tr></thead><tbody>
 <tr><th>Supervisor</th>{g.total_plates?<td colSpan={5}><b>{g.total_plates} plates in total</b>, types not given{employee&&(plates(employee)===Number(g.total_plates)?'. Scanify has the same total, so its types will be used.':`. Scanify has ${plates(employee)}: type the supervisor’s counts in the next step, or send the sheet back.`)}</td>:cats.map(c=><td key={c}>{g.counts?.[c]??'—'}</td>)}</tr>
 <tr><th>Scanify</th>{cats.map(c=><td key={c}>{employee?.categories?.[c.toUpperCase()]?.value??'Unmapped / missing'}</td>)}</tr>
 <tr><th>Lower count</th>{cats.map(c=>{const n=employee?.categories?.[c.toUpperCase()]?.value;return <td key={c}>{n!=null&&g.counts?.[c]!=null?Math.min(Number(n),Number(g.counts[c])):'—'}</td>})}</tr></tbody></table></div>)}
 {source&&rows.length>0&&<button className="primary" disabled={!complete} onClick={()=>ready(selected.map(({g,id,employee})=>({qr_emp_id:id,label:g.identity,role:employee.engagement,actual_staff:overrides[id]??employee.emp_name,field:Object.fromEntries(cats.map(c=>[c,(g.total_plates?plates(employee)===Number(g.total_plates)?employee.categories?.[c.toUpperCase()]?.value??0:'':g.counts?.[c])??''])),remarks:g.total_plates?`Supervisor wrote ${g.total_plates} plates in total`:'',book_ref:g.reference,payees:approvalWorkers(overrides[id]||employee.emp_name,g.persons,g.identity)})))}>{source.ocr?'Review detected counts and rates':'Continue to worker rates'}</button>}
 {(error||source?.ocr)&&<><Note>Review this source manually before entering wages. Confirm all detected counts against the original. Missing counts need manual entry.</Note><button className="soft" onClick={()=>ready([])}>Open manual comparison</button></>}
 </>}</Section>
}
