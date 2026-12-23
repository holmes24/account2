import React,{useRef,useState} from 'react';
import {api,Modal,Form,Field,money} from './lib';

const cats=[['h','H · House'],['s','S · Scanning'],['l','L · Liquid'],['d','D · Dump'],['m','M · Other']];
const emptyDay=()=>({date:'',h:'0',s:'0',l:'0',d:'0',m:'0'});
const parseNames=(s:string)=>s.split(/[,;\n]+/).map(x=>x.trim()).filter(Boolean);

export function Compare({s,close,finish}:any){
 const [candidateData,D]=useState<any>(null),[comparison,C]=useState<any>(null),[config,K]=useState<any>(null),[accountRow,A]=useState('');
 const [approvalRows,AR]=useState<any[]>([]),[error,E]=useState(''),[busy,B]=useState(false);
 const [dailyDays,DD]=useState<any[]>([emptyDay()]);
 const [fieldDoc,FD]=useState(''),[fieldSource,FS]=useState<any>(null),[selectedField,SF]=useState(''),[fieldError,FE]=useState('');
 const [systemDoc,SD]=useState(''),[mMapping,MM]=useState('combined');
 const [fieldIdentity,FI]=useState(''),[fieldUlb,FU]=useState(''),[fieldPeriod,FP]=useState(''),[fieldPersons,FN]=useState('1'),[fieldReference,FR]=useState(''),[fieldPayees,FPay]=useState('');
 const fieldRequest=useRef(0);
 const selectedRecord=!fieldSource?.ocr && fieldSource?.records?.find((r:any)=>r.key===selectedField);
 const documents=(s.documents||[]).filter((d:any)=>!/^Generated wages? approval sheet$/i.test(d.channel||''));
 const sources=documents.map((d:any)=>[d.id,d.name]);
 const books=documents.filter((d:any)=>String(d.id)!==String(fieldDoc)&&/\.xlsx?$/i.test(d.name)).map((d:any)=>[d.id,d.name]);

 function invalidateComparison(){C(null);D(null);A('');K(null);E('')}

 function applyFieldRecord(r:any,isImage=false){
  const count=String(r.persons||'1');
  SF(r.key);FI(r.identity||'');FU(r.ulb||'');FP(r.period||'');FN(count);FR(r.reference||'');
  FPay((r.payees||[]).join(', ')||(Number(count)===1?r.identity||'':''));
  DD(r.daily?.length?r.daily:[isImage?{date:"",h:"",s:"",l:"",d:"",m:""}:emptyDay()]);
 }
 async function selectFieldDoc(id:string){
  const request=++fieldRequest.current;
  invalidateComparison();FD(id);FS(null);SF('');FE('');FI('');FU('');FP('');FN('1');FR('');FPay('');DD([emptyDay()]);
  if(String(id)===String(systemDoc))SD('');
  if(!id)return;
  const doc=documents.find((x:any)=>String(x.id)===String(id));
  if(!doc||!(/\.(xlsx?|csv|png|jpe?g|webp)$/i.test(doc.name))){FE('This is a photo or unsupported file. Enter the worker details and counts from the image below.');return}
  try{
   const res=await fetch('/api/wages/field-source?doc='+encodeURIComponent(id));
   const body=await res.json();if(request!==fieldRequest.current)return;if(!res.ok)throw Error(typeof body.detail==='string'?body.detail:'This field workbook could not be read.');
   FS(body);
   if(body.ocr){DD([{date:"",h:"",s:"",l:"",d:"",m:""}]);if(!body.records.length)FE("OCR could not identify a labeled worker. Check the original photo and enter the worker and dated counts.")}
   if(body.records.length===1)applyFieldRecord(body.records[0],body.ocr);
   else if(body.records.length>1)FE('Choose a worker/group below to load their daily counts.');
  }catch(e:any){if(request===fieldRequest.current)FE(e.message||'This field workbook could not be read. Enter counts from the original sheet.')}
 }
 function editDay(index:number,key:string,value:string){invalidateComparison();DD(dailyDays.map((r,i)=>i===index?{...r,[key]:value}:r))}
 async function runComparison(data:any,base=config){
  const next=await api('compare',{...base,system:{...base.system,row:data}});
  C(next);A(String(data));
 }
 async function compareSelected(){if(!config||!accountRow)return;await runComparison(accountRow)}
 function addCurrent(){
  if(!comparison)return;
  const first=approvalRows[0];
  if(first&&(first.field.ulb.toLowerCase()!==comparison.field.ulb.toLowerCase()||first.field.period.toLowerCase()!==comparison.field.period.toLowerCase())){E('Keep one ULB and period on each approval sheet. Save this sheet, then start another for a different ULB or period.');return}
  if(approvalRows.some((r:any)=>r.field.identity.trim().toLowerCase()===comparison.field.identity.trim().toLowerCase())){E('This worker/group is already on the sheet.');return}
  AR([...approvalRows,comparison]);C(null);D(null);A('');E('');
 }
 async function saveApproval(){
  const comparisons=[...approvalRows,...(comparison?[comparison]:[])];
  if(!comparisons.length){E('Compare at least one worker/group first.');return}
  B(true);E('');
  try{
   const result=await api('wage-approval-sheets',{comparisons});
   const res=await fetch('/api/wage-approval-sheets/'+result.id+'/xlsx');
   if(!res.ok)throw Error('The sheet was saved, but the Excel download failed. Find it in Reports → Wage approval sheets.');
   const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Wages-approval.xlsx';a.click();URL.revokeObjectURL(url);
   await finish();
  }catch(x:any){E(x.message||'Could not save the approval sheet.');B(false)}
 }

 return <Modal title="Compare wage sheets" sub="Choose the field sheet and matching Scanify/Accounts workbook. This saves an approval Excel in Reports → Wage approval sheets. It does not create a wage claim or record a payment." wide onClose={close}>
  <div className="workflowNotice"><b>What this does</b><span>Reads both sources · compares H/S/L/D/M · uses the lower count in each category · calculates at the Accounts rate · saves the final approval sheet.</span></div>
  <Form label="Compare sources" cancel={close} onSave={async d=>{
   const payees=parseNames(fieldPayees);const persons=Number(fieldPersons||payees.length||1);
   if(!payees.length)throw Error('Enter the worker names that should appear on the final sheet.');
   if(!Number.isInteger(persons)||persons!==payees.length)throw Error('The number of worker names must match Number of persons. For one shared team, enter every payee name separated by commas.');
   if(fieldSource?.ocr && dailyDays.some(row=>!row.date || cats.some(([key])=>!/^\d+$/.test(row[key]))))throw Error("Confirm every date and category from the photo. Enter 0 for a confirmed zero.");
   const counts=Object.fromEntries(cats.map(([k])=>[k,String(dailyDays.reduce((a,r)=>a+Number(r[k]||0),0))]));
   const p={field:{doc:fieldDoc||d.fielddoc,format:selectedRecord?'field-register':'manual',record_key:selectedField,identity:fieldIdentity||d.identity,ulb:fieldUlb||d.ulb,period:fieldPeriod||d.period,days:String(dailyDays.length),persons:String(persons),payees,reference:fieldReference||d.reference,counts,daily:dailyDays},system:{doc:systemDoc||d.systemdoc,format:'accounts-register',m_mapping:mMapping||d.m_mapping||'combined'}};
   const next=await api('compare',p);K(p);D(next);A('');C(null);
   if(next.suggested_row)await runComparison(next.suggested_row,p);
  }}>
   <div className="linebox full"><h3>1. Choose both source files</h3><p className="muted">Choose the supervisor’s sheet or photo and the matching Scanify/Accounts workbook. Saved files in Uploaded files can be reused.</p>{sources.length===0&&<p className="flag">No saved files yet. Add the field sheet and Scanify workbook to Uploaded files once, then select them here.</p>}<div className="fields" style={{marginTop:12}}>
    <Field full name="fielddoc" label="Field worker sheet or photo" options={sources} value={fieldDoc} onChange={e=>selectFieldDoc(e.target.value)}/>
    {fieldSource?.records?.length>1&&<Field full name="fieldrecord" label="Worker/group found in field source" options={fieldSource.records.map((r:any)=>[r.key,`${r.identity} · ${r.ulb||'ULB missing'} · ${r.period||'period missing'}`])} value={selectedField} onChange={e=>{const r=fieldSource.records.find((x:any)=>x.key===e.target.value);if(r){invalidateComparison();applyFieldRecord(r,fieldSource.ocr)}}}/>}
    <Field full name="systemdoc" label="Scanify / Accounts workbook" options={books} value={systemDoc} onChange={e=>{invalidateComparison();SD(e.target.value)}}/>
    <Field full name="m_mapping" label="Accounts categories counted as M" options={[["combined","Street + Slum + CT/PT/U"],["street","Street only"],["slum","Slum only"],["ctptu","CT/PT/U only"]]} value={mMapping} onChange={e=>{invalidateComparison();MM(e.target.value)}}/>
   </div>{fieldError&&<p className="muted" role="status" style={{marginTop:10}}>{fieldError}</p>}{fieldSource?.ocr&&<div><p>Check the OCR against the original, including every worker and date. Enter any missing rows and counts.</p><a href={'/api/documents/'+fieldDoc+'/original'} target="_blank" rel="noreferrer">Open original photo</a><details><summary>Recognized text</summary><pre style={{whiteSpace:'pre-wrap'}}>{fieldSource.text||'No readable text found.'}</pre></details></div>}{fieldSource?.warnings?.map((w:string,i:number)=><p className="flag" key={i}>{w}</p>)}
   </div>
   <div className="linebox full"><h3>2. Confirm the worker and field counts</h3><p className="muted">A workbook can fill these details for you. Photo OCR suggests worker names and dated counts when it recognizes the labels. Shared work needs every payee’s name.</p><div className="fields" style={{marginTop:12}}>
    <Field name="identity" label="Worker or team name to match in Scanify" value={fieldIdentity} disabled={!!selectedRecord?.identity} onChange={e=>{invalidateComparison();FI(e.target.value);if(Number(fieldPersons)===1)FPay(e.target.value)}}/>
    <Field name="ulb" label="ULB" value={fieldUlb} disabled={!!selectedRecord?.ulb} onChange={e=>{invalidateComparison();FU(e.target.value)}}/>
    <Field name="period" label="Work period" placeholder="e.g. 13.7.26 to 15.7.26" value={fieldPeriod} disabled={!!selectedRecord?.period} onChange={e=>{invalidateComparison();FP(e.target.value)}}/>
    <Field name="persons" label="Number of persons" type="number" value={fieldPersons} disabled={!!selectedRecord?.persons} onChange={e=>{invalidateComparison();FN(e.target.value)}}/>
    <Field full name="payees" label="Names to include on final sheet (for a team, separate with commas)" value={fieldPayees} onChange={e=>{invalidateComparison();FPay(e.target.value)}} placeholder="e.g. Amit Lavate, Tanvi Pawar"/>
    <Field full name="reference" label="Book number / source note" value={fieldReference} disabled={!!selectedRecord?.reference} onChange={e=>{invalidateComparison();FR(e.target.value)}} required={false}/>
   </div><h4 style={{margin:'16px 0 8px'}}>Daily plate counts</h4><div className="tablewrap"><table><thead><tr><th>Date</th>{cats.map(([k,label])=><th key={k}>{label}</th>)}<th></th></tr></thead><tbody>{dailyDays.map((day,i)=><tr key={i}><td><Field name={'date'+i} label="" type="date" value={day.date} disabled={!!selectedRecord} onChange={e=>editDay(i,'date',e.target.value)}/></td>{cats.map(([k,label])=><td key={k}><Field name={k+i} label="" type="number" value={day[k]} disabled={!!selectedRecord} onChange={e=>editDay(i,k,e.target.value)}/></td>)}<td><button type="button" className="soft" onClick={()=>{invalidateComparison();DD(dailyDays.filter((_,n)=>n!==i))}} disabled={dailyDays.length===1||!!selectedRecord}>Remove</button></td></tr>)}</tbody></table></div><button type="button" className="soft" style={{marginTop:8}} onClick={()=>{invalidateComparison();DD([...dailyDays,fieldSource?.ocr?{date:'',h:'',s:'',l:'',d:'',m:''}:emptyDay()])}} disabled={!!selectedRecord}>Add work day</button><p className="muted" style={{marginTop:10}}>{selectedRecord?'Counts are read from the selected workbook row. Correct the source workbook if a count needs changing.':'Plate counts are whole numbers. Enter photo counts from the original sheet.'}</p></div>
  </Form>

  {candidateData&&!comparison&&<div className="pad"><h3>Choose the matching Scanify row</h3>{candidateData.issues?.map((x:string,i:number)=><p className="flag" key={i}>{x}</p>)}{candidateData.candidates?.length?<div className="fields"><Field full label="Scanify row · name · ULB · period · plates" options={candidateData.candidates.map((r:any)=>[r.row,`${r.name} · ${r.ulb} · ${r.period} · ${Object.values(r.categories).reduce((a:any,b:any)=>Number(a)+Number(b),0)} plates`])} value={accountRow} onChange={e=>A(e.target.value)}/><button type="button" className="primary" disabled={!accountRow} onClick={compareSelected}>Compare selected row</button></div>:<p className="muted">No matching Scanify record was found. Check the worker name, ULB and period, or choose the correct Accounts workbook.</p>}</div>}

  {comparison&&<div className="pad"><h3>3. Review the calculation</h3>{(!comparison.ulb_match||!comparison.period_match)&&<p className="flag">ULB or period differs between the two sources. Correct it before adding this row to approval.</p>}<p className="muted">The approved number is the lower count in each row. {comparison.mapping}</p><p className="sourceMatch">Scanify/Accounts match: <b>{comparison.system.name}</b> · {comparison.system.source}</p><div className="tablewrap"><table><thead><tr><th>Count type</th><th>Field sheet</th><th>Scanify / Accounts</th><th>Approved count · lower</th></tr></thead><tbody>{cats.map(([k,label])=><tr key={k}><td>{label}</td><td>{comparison.field.categories[k]}</td><td>{comparison.system.categories[k]}</td><td><b>{comparison.approved_categories[k]}</b></td></tr>)}<tr><th>Total plates · group</th><th>{comparison.field_total}</th><th>{comparison.system_total}</th><th>{comparison.approved_total}</th></tr></tbody></table></div><div className="balancebar"><div>Payees<b>{comparison.field.payees.join(', ')}</b></div><div>ULB · period<b>{comparison.field.ulb} · {comparison.field.period}</b></div><div>Amount per worker · nearest rupee<b>{money(comparison.per_person_amount||comparison.calculated_amount)}</b></div><div>Total for {comparison.field.payees.length} worker(s)<b>{money(comparison.calculated_amount)}</b></div></div>{error&&<p className="error" role="alert">{error}</p>}<div className="row" style={{marginTop:12}}><button type="button" className="soft" disabled={!comparison.ulb_match||!comparison.period_match} onClick={addCurrent}>Add this group to the sheet</button><button type="button" className="primary" disabled={!comparison.ulb_match||!comparison.period_match||busy} onClick={saveApproval}>{busy?'Saving…':'Save sheet and download Excel'}</button></div></div>}

  {approvalRows.length>0&&<div className="pad"><h3>Groups already added: {approvalRows.length}</h3><div className="tablewrap"><table><thead><tr><th>Payees</th><th>ULB</th><th>Period</th><th>Group plates</th><th>Wages per worker</th><th>Group wages</th><th></th></tr></thead><tbody>{approvalRows.map((r:any,i:number)=><tr key={i}><td>{r.field.payees.join(', ')}</td><td>{r.field.ulb}</td><td>{r.field.period}</td><td>{r.approved_total}</td><td>{money(r.per_person_amount||r.calculated_amount)}</td><td>{money(r.calculated_amount)}</td><td><button type="button" className="textbtn" onClick={()=>AR(approvalRows.filter((_,n)=>n!==i))}>Remove</button></td></tr>)}</tbody></table></div>{!comparison&&<div className="row" style={{marginTop:12}}><button type="button" className="primary" disabled={busy} onClick={saveApproval}>{busy?'Saving…':'Save final sheet for approval'}</button></div>}</div>}
  {error&&!comparison&&approvalRows.length===0&&<p className="error pad" role="alert">{error}</p>}
 </Modal>
}
