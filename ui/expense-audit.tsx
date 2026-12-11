import React,{useState} from 'react';
import {api,sum} from './lib';
import {Busy,DataTable,ErrorText,L,Note,Pill,Reload,Section,ddmmyyyy,inr,useLoad} from './workbench';

export function ExpenseAudit({user,refresh,openClaim}:any){
 const [id,select]=useState(0);
 const [sheets,error,reload]=useLoad<any[]>('expense-audit',[id]);
 if(id)return <AuditSheet key={id} id={id} user={user} refresh={refresh} openClaim={openClaim} back={()=>select(0)}/>;
 return <Section title="Expense audit" sub="Line-by-line check of claims from the “Other claims” tab: bills, Rate master limits and the amount allocated. Field supervisor sheets are checked on the Supervisor expenses tab." actions={<Reload load={reload}/>}>
  <ErrorText e={error}/>
  <DataTable rows={sheets||[]} empty="Nothing to audit yet. Claims from the “Other claims” tab appear here once they are sent." onRow={s=>select(s.id)} cols={[
   {key:'employee',label:'Supervisor / employee'},{key:'title',label:'Sheet'},{key:'ulb',label:'ULB'},
   {key:'start',label:'Period',render:(r:any)=>`${ddmmyyyy(r.start)} – ${ddmmyyyy(r.end)}`},
   {key:'reviewed',label:'Lines reviewed',render:s=>s.reviewed+' / '+s.lines},{key:'stage',label:'Status'}]}/>
 </Section>
}

function AuditSheet({id,user,refresh,openClaim,back}:any){
 const [c,error,reload]=useLoad<any>('expense-audit/'+id);
 const [selected,select]=useState(0);
 const saved=async()=>{await reload();select(0);await refresh()};
 if(!c)return <Section title="Expense sheet" actions={<button onClick={back}>Back</button>}><ErrorText e={error}/></Section>;
 const editable=['Submitted','Verified','On hold'].includes(c.stage)&&c.person!==user.id;
 const line=c.lines.find(l=>l.id===selected);
 return <div className="wb-grid"><Section title={c.title} sub={[c.employee,c.contact,c.ulb,ddmmyyyy(c.start)+' – '+ddmmyyyy(c.end),c.stage].filter(Boolean).join(' · ')}
  actions={<><button className="soft" onClick={back}>All expense sheets</button><Reload load={reload}/></>}>
  <ErrorText e={error}/>
  <div className="summary4">{[['Supervisor’s stated total',c.stated_total],['Original lines added up',c.original_total],['Current line total',c.gross],['Allocated budget',c.budget?.allocated]].map(([k,v])=><div key={k}><small>{k}</small><b>{inr(v)}</b></div>)}</div>
  {Number(c.stated_difference)!==0&&<Note kind="warn">The total written on the sheet differs from its original lines. Difference (stated less calculated): {inr(c.stated_difference)}.</Note>}
  {c.budget?<Note kind={Number(c.budget.remaining)<0?'warn':'info'}>{Number(c.budget.remaining)<0?'Claim exceeds allocation':'Claim within allocation'} · {c.budget.reference}</Note>:<Note>Budget check pending. Enter the allocation for this sheet’s employee, ULB and period.</Note>}
  {editable&&<Budget key={c.version} c={c} saved={saved}/>}
  {c.budget&&<p>Budget less claimed expenses: <b>{inr(c.budget.remaining)}</b>. Budget remaining after review: <b>{inr(c.budget.after_review)}</b>.</p>}
  <h3>Submitted evidence</h3>{c.evidence.length?c.evidence.map(d=><p key={d.id}><a href={'/api/expense-audit/'+id+'/evidence/'+d.id}>{d.name}</a></p>):<p>No files attached.</p>}
  {editable&&<EvidenceUpload c={c} saved={saved}/>}
 </Section>
 <Section title="Expense lines"><DataTable rows={c.lines} onRow={l=>select(l.id)} cols={[
  {key:'date',label:'Date',date:true},{key:'description',label:'Description / journey'},{key:'category',label:'Category'},
  {key:'original_claimed',label:'Submitted',money:true},{key:'gross',label:'Current',money:true},
  {key:'check',label:'Policy allowance',render:l=>inr(l.check.eligible)},{key:'review',label:'Review',render:l=><Pill v={l.review?.decision||'Awaiting audit'}/>},
  {key:'id',label:'',render:l=><button className="soft small" onClick={()=>select(l.id)}>Open line</button>}]}/>
 </Section>
 {line&&<LineReview key={line.id+'-'+c.version} c={c} line={line} editable={editable} saved={saved}/>}
 <Section title="Expense settlement" actions={['Accounts','Signatory'].includes(user.role)&&<button className="soft" onClick={()=>openClaim(c.id)}>Open claim and approval</button>}><div className="settle">{[
  ['Current expenses',c.gross],['Approved deductions',c.deductions],['Rejected',c.rejected],['On hold',c.hold_amount],
  ['Advances allocated',c.advances],['Company QR allocated',c.qr],['Bank payments allocated',c.direct],['Current balance',c.balance],
  ['Proposed deductions awaiting decision',c.pending],['Balance if proposals pass',c.projected_balance]
 ].map(([k,v])=><div key={k}><span>{k}</span><b>{inr(v)}</b></div>)}</div></Section></div>
}

function EvidenceUpload({c,saved}:any){
 const [file,setFile]=useState<File|null>(null);
 return <div className="row gap"><L label="Add bill, Tracko-field report or other audit evidence"><input key={c.version} type="file" onChange={e=>setFile(e.target.files?.[0]||null)}/></L>
  <Busy cls="soft" label="Attach evidence" disabled={!file} run={async()=>{
   const data=new FormData();data.append('file',file!);data.append('version',String(c.version));
   await api('expense-audit/'+c.id+'/evidence',data);setFile(null);await saved()
  }}/></div>
}

function Budget({c,saved}:any){
 const [allocated,set]=useState(c.budget?.allocated??''),[reference,ref]=useState(c.budget?.reference||'');
 return <details><summary>{c.budget?'Edit allocation':'Record allocation'}</summary><div className="fields">
 <L label="Budget for this sheet (₹)"><input inputMode="decimal" value={allocated} onChange={e=>set(e.target.value)}/></L>
 <L label="Allocation reference"><input value={reference} onChange={e=>ref(e.target.value)}/></L></div>
 <Busy label="Save allocation" run={async()=>{await api('expense-audit/'+c.id+'/budget',{version:c.version,allocated,reference});await saved()}}/></details>
}

function EvidenceReview({c,line}:any){
 const pictures=c.evidence.filter(d=>/\.(png|jpe?g|webp)$/i.test(d.name));
 const linked=line.audit_source||line.source||line.attachments?.[0];
 const [selected,setSelected]=useState(()=>pictures.find(d=>d.id===linked)?.id||pictures[0]?.id);
 const doc=pictures.find(d=>d.id===selected);
 if(!doc)return null;
 const path='/api/expense-audit/'+c.id+'/evidence/'+doc.id;
 return <aside className="auditEvidence"><h3>Original evidence</h3>
  <L label="View attached image"><select value={doc.id} onChange={e=>setSelected(Number(e.target.value))}>{pictures.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></L>
  <a href={path}><img src={path} alt={'Expense evidence: '+doc.name}/></a><a href={path} download>Download original</a>
 </aside>;
}

function LineReview({c,line,editable,saved}:any){
 const [decision,choose]=useState(line.review?.decision||'Accepted'),[note,setNote]=useState(line.review?.note||'');
 const deductions=line.deductions.filter(d=>['Approved','Proposed'].includes(d.status));
 const [passing,setPassing]=useState(sum([line.gross,...deductions.map(d=>'-'+d.amount)]));
 const [source,setSource]=useState(line.audit_source||line.source||''),[km,setKm]=useState(line.verified_km??'');
 const [check,setCheck]=useState(line.check);
 const path='expense-audit/'+c.id+'/lines/'+line.id;
 const body={version:c.version,decision,note,source,verified_km:km,passing};
 return <Section title={line.category+' · '+inr(line.gross)} sub={[ddmmyyyy(line.date),line.description,line.locator].filter(Boolean).join(' · ')}>
  <div className="auditReviewLayout"><EvidenceReview c={c} line={line}/><div>
  <dl className="sheetFacts">{Object.entries(line.fields||{}).map(([k,v])=><div key={k}><dt>{k.replaceAll('_',' ')}</dt><dd>{String(v)}</dd></div>)}</dl>
  {line.attachments.map(id=>{const d=c.evidence.find(x=>x.id===id);return d&&<p key={id}><a href={'/api/expense-audit/'+c.id+'/evidence/'+id}>{d.name}</a></p>})}
  {line.review&&<p>{line.review.decision} · {line.review.reviewer} · {line.review.note}</p>}
  {line.deductions.map(d=><p key={d.id}>Deduction {inr(d.amount)} · {d.status}</p>)}
  {editable&&<div className="row gap"><L label="Auditor-verified distance (km)"><input inputMode="decimal" value={km} onChange={e=>{setKm(e.target.value);setCheck(null)}}/></L>
   <Busy label="Calculate allowance" cls="soft" run={async()=>setCheck(await api(path+'?preview=true',body))}/></div>}
  {check&&<><p><b>{check.rule_label}</b> · Allowance {inr(check.eligible)}</p>{check.explanation.map((s,i)=><p key={i}>{s}</p>)}{check.issues.map((s,i)=><Note key={i} kind="warn">{s}</Note>)}</>}
  {editable&&<><div className="fields"><L label="Audit decision"><select value={decision} onChange={e=>choose(e.target.value)}>{['Accepted','On hold','Clarification requested','Rejected'].map(v=><option key={v}>{v}</option>)}</select></L>
   {decision==='Accepted'&&<L label="Passing amount after deductions (₹)"><input inputMode="decimal" value={passing} onChange={e=>setPassing(e.target.value)}/></L>}
   <L label="Supporting document"><select value={source} onChange={e=>setSource(e.target.value)}><option value="">Select evidence</option>{c.evidence.map(d=><option value={d.id} key={d.id}>{d.name}</option>)}</select></L>
   <L label="Evidence checked and reason" wide><textarea value={note} onChange={e=>setNote(e.target.value)} placeholder="Bill number, route or call reference, and what you confirmed"/></L></div>
   {check?.eligible!=null&&decision==='Accepted'&&<button className="soft" onClick={()=>setPassing(check.eligible)}>Use policy allowance</button>}
   <Busy label="Save line review" run={async()=>{await api(path,body);await saved()}}/></>}</div></div>
 </Section>
}
