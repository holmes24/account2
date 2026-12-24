import {wageWeek} from './periods';
import {UlbPicker} from './scanify';
import {scanifyTeam} from './scanify-team';
import {ReviewPanel,useStage} from './review-flow';
import React,{useEffect,useRef,useState} from 'react';
import {plainDetail} from './plain';
import {Plus,Trash2,Download,FileText,ArrowLeft} from 'lucide-react';
import {api} from './lib';
import {STAGE,stageOf} from './hub';
import {SnapshotCounts} from './snapshot-counts';
import {PayeeBank} from './bank';
import {WageInbox} from './supervisor-links';
import {DataTable,Pill,useLoad,Section,Note,ErrorText,Busy,Reload,L,ddmmyyyy,inr,stamp} from './workbench';

const CATS=['h','s','l','d','m'];
const manualRoles=['Photographer','Local supervisor'];
const manualStaff=l=>manualRoles.includes(l.role)&&!l.qr_emp_id&&l.basis!=='Per plate';
const blankLine=()=>({label:'',role:'Worker',basis:'Per plate',qr_emp_id:'',actual_staff:'',field:{h:'',s:'',l:'',d:'',m:''},accounts:{h:'',s:'',l:'',d:'',m:''},days:'',rate_source:'',field_rate:'',field_amount:'',remarks:'',payees:[{name:'',rate:'',person:''}]});

export function WageComparisons({s,user,seed,clearSeed,openId,clearOpenId}:any){
 const [kind,setKind]=useState(seed?.wage_type==='FE wages'?'FE wages':'Regular wages');
 const [open,O]=useState<any>(seed?{new:true,seed}:null);
 useEffect(()=>{if(seed){setKind(seed.wage_type==='FE wages'?'FE wages':'Regular wages');O({new:true,seed});clearSeed&&clearSeed()}},[seed]);
 useEffect(()=>{if(openId){O({id:openId});clearOpenId&&clearOpenId()}},[openId]);
 const [status,St]=useState('');const [list,,load]=useLoad<any[]>('wage-comparisons?status='+status,[status,open]);const [pay]=useLoad<any>('wage-payments/status',[status,open]);const [turns]=useLoad<any>('review/waiting',[status,open]);
 if(open?.new||open?.edit)return <Editor kind={kind} s={s} seed={open.seed} existing={open.edit} done={(id?:number)=>O(id?{id}:null)}/>;
 if(open?.id)return <Detail id={open.id} user={user} back={()=>O(null)} edit={(c:any)=>O({edit:c})} openId={(id:number)=>O({id})}/>;
 const fe=kind==='FE wages';
 const types=['Regular wages','FE wages'];
 if(list?.some(row=>row.wage_type==='Scanning')||kind==='Scanning')types.push('Scanning');
 return <><nav className="tabs" aria-label="Wage type">{types.map(type=><button key={type} className={kind===type?'active':''} aria-pressed={kind===type} onClick={()=>setKind(type)}>{type}</button>)}</nav>
 {!fe&&kind!=='Scanning'&&['Accounts','Signatory','Auditor'].includes(user?.role)&&<WageInbox canWrite={user?.role!=='Auditor'} openSheet={(id:number)=>O({id})} start={(r:any)=>O({new:true,seed:{ulb_name:r.ulb,from_date:r.period_start,to_date:r.period_end,field_doc:String(r.doc)}})}/>}
 <Section title={kind} sub={fe?'Prepare FE wages directly from Scanify work records.':kind==='Scanning'?'Previously saved scanning wage sheets.':'Compare supervisor counts with Scanify plate counts.'}
  actions={<><select value={status} onChange={e=>St(e.target.value)} aria-label="Status"><option value="">All statuses</option>{['Draft','Submitted','Coordinator confirmed','Approved','Rejected','Revised'].map(x=><option key={x}>{x}</option>)}</select><Reload load={load}/>{kind!=='Scanning'&&<button className="primary" onClick={()=>O({new:true})}><Plus size={15}/>{fe?'New FE wage sheet':'New regular wage sheet'}</button>}</>}>
  <DataTable key={kind} rows={(list||[]).filter(row=>row.wage_type===kind)} onRow={r=>O({id:r.id})} cols={[{key:'id',label:'Ref',render:r=><span className="nowrap">WC-{String(r.id).padStart(5,'0')}</span>},{key:'ulb',label:'ULB'},{key:'period_from',label:'Period',render:(r:any)=><span className="nowrap">{ddmmyyyy(r.period_from)}<small>to {ddmmyyyy(r.period_to)}</small></span>},{key:'accounts_source',label:'Accounts source',render:r=>r.accounts_source+(r.snapshot?' #'+r.snapshot:'')},...(fe?[]:[{key:'unique_plates',label:'Unique plates',num:true}]),{key:'workers',label:'Workers',num:true},{key:'total',label:'Proposed wages',money:true},{key:'blocking',label:'Issues',num:true,cls:r=>r.blocking?'warn':''},{key:'status',label:'Status',render:r=>{const at=STAGE[stageOf(turns?.items||[],'wage_comparison',r.id)?.stage];return at?<span className="pill blue">{at}</span>:<Pill v={r.status}/>}},{key:'payment',label:'Payment',render:r=>{const x=pay?.[String(r.id)];if(r.status!=='Approved'||!x)return <span className="muted">—</span>;return <span className={'pill '+(x.state==='Paid'?'good':x.state==='Part paid'?'amber':'grey')}>{x.state}{x.state==='Part paid'?` ${x.paid}/${x.payees}`:''}</span>}}]}/>
 </Section></>
}

function Editor({kind,s,seed,existing,done}:any){
 const week=wageWeek();
 const init=existing?{ulb:existing.ulb,app_id:existing.app_id||'',period_from:existing.period_from,period_to:existing.period_to,wage_type:existing.wage_type,snapshot:existing.snapshot||'',accounts_doc:existing.accounts_doc||'',field_doc:existing.field_doc||'',pcs:existing.pcs||'',note:existing.note||'',
  lines:existing.lines.map(l=>({label:l.label,role:l.role,basis:l.basis,qr_emp_id:l.qr_emp_id??'',actual_staff:l.actual_staff,book_ref:l.book_ref,field:Object.fromEntries(CATS.map(c=>[c,l['field_'+c]??''])),accounts:Object.fromEntries(CATS.map(c=>[c,existing.snapshot?'':(l['acct_'+c]??'')])),days:l.days||'',rate_source:l.rate_source,field_rate:l.field_rate||'',field_amount:l.field_amount||'',remarks:l.remarks,payees:l.payees.map(p=>({name:p.name,rate:p.rate,person:p.person||'',beneficiary:p.beneficiary||''}))}))}
  :{ulb:seed?.ulb_name||'',app_id:seed?.app_id||'',period_from:seed?.from_date||week[0],period_to:seed?.to_date||week[1],wage_type:kind,snapshot:seed?.id||'',accounts_doc:'',field_doc:seed?.field_doc||'',pcs:'',note:'',lines:[blankLine()]};
 const [f,F]=useState<any>(init),[preview,P]=useState<any>(null),[err,E]=useState('');
 useEffect(()=>{
  // A supervisor's wage sheet names its ULB: choose the same one in Scanify when exactly one fits.
  if(!seed?.field_doc||!seed.ulb_name)return;
  const same=(v:any)=>String(v||'').trim().toLowerCase()===seed.ulb_name.trim().toLowerCase();
  api('scanify/ulbs').then((all:any[])=>{const hit=all.filter(u=>same(u.local_ulb)||same(u.name));if(hit.length===1)F((p:any)=>p.app_id?p:{...p,app_id:String(hit[0].app_id),ulb:hit[0].local_ulb||hit[0].name})}).catch(()=>{});
 },[]);
 const [snaps]=useLoad<any[]>(f.app_id?'scanify/snapshots?kind='+'property_counts'+'&app_id='+f.app_id:null,[f.app_id,f.wage_type]);
 useEffect(()=>{
  if(!seed?.field_doc||!snaps||!f.app_id)return;
  const matches=snaps.filter(x=>String(x.app_id)===String(f.app_id)&&x.status==='Current'&&String(x.user_id)==='-1'&&!x.search&&x.from_date===seed.from_date&&x.to_date===seed.to_date);
  if(matches.length===1)F(p=>p.snapshot||p.field_doc!==seed.field_doc||p.period_from!==seed.from_date||p.period_to!==seed.to_date?p:{...p,snapshot:String(matches[0].id)});
 },[snaps,f.app_id]);
 const historyKey=f.app_id&&f.period_from&&f.snapshot?'wage-comparisons/rates?'+new URLSearchParams({app_id:f.app_id,start:f.period_from,wage_type:f.wage_type}):null;
 const [rates,setRates]=useState({key:'',values:[] as any[],error:''});
 useEffect(()=>{
  if(!historyKey)return;
  let active=true;
  api(historyKey).then(values=>{if(active)setRates({key:historyKey,values,error:''})})
    .catch(e=>{if(active)setRates({key:historyKey,values:[],error:e.message})});
  return ()=>{active=false};
 },[historyKey]);
 const historyError=rates.key===historyKey?rates.error:'';
 const history=new Map<number,any[]>();
 if(rates.key===historyKey)for(const row of rates.values){
  const list=history.get(row.qr_emp_id)||[];
  list.push(row);history.set(row.qr_emp_id,list);
 }
 function lastRate(id,role,basis,name,worker){
  if(!historyKey||!worker)return;
  const found=history.get(Number(id))?.filter(h=>h.role===role&&h.basis===basis&&h.name===name&&h.scanify_name===worker);
  if(found?.length===1)return found[0];
 }
 const [snap]=useLoad<any>(f.snapshot?'scanify/snapshots/'+f.snapshot:null,[f.snapshot]);

 const people=(s.people||[]).filter(p=>!['Accounts','Signatory','Auditor'].includes(p.role));
 const filePicker=useRef<HTMLInputElement>(null);
 const [uploads,setUploads]=useState<any[]>([]);
 const [uploading,setUploading]=useState(false),[uploadError,setUploadError]=useState('');
 const savedDocs=s.documents||[];
 const docs=[...savedDocs,...uploads.filter(file=>!savedDocs.some(d=>d.id===file.id))];
 async function attachSupervisor(file:File){
  setUploading(true);setUploadError('');
  try{
   if(file.name.toLowerCase().endsWith('.zip'))throw Error('Choose one supervisor sheet from the archive.');
   const data=new FormData();data.set('file',file);
   const result=await api('upload',data);
   const uploaded=result.files[0];
   if(!uploaded?.id)throw Error(uploaded?.error||'Could not attach the supervisor sheet.');
   setUploads(previous=>[...previous.filter(d=>d.id!==uploaded.id),uploaded]);
   F(previous=>({...previous,field_doc:String(uploaded.id)}));P(null);R('');
  }catch(error:any){setUploadError(error.message)}finally{setUploading(false)}
 }
 const set=(i,patch)=>F({...f,lines:f.lines.map((l,j)=>j===i?{...l,...patch}:l)});
 const body=()=>({...f,snapshot:f.snapshot?Number(f.snapshot):null,accounts_doc:f.accounts_doc?Number(f.accounts_doc):null,field_doc:f.field_doc?Number(f.field_doc):null,pcs:f.pcs?Number(f.pcs):null,
  lines:f.lines.map(l=>({...l,qr_emp_id:l.qr_emp_id===''?null:Number(l.qr_emp_id),field:Object.fromEntries(CATS.map(c=>[c,l.field[c]===''?null:l.field[c]])),accounts:Object.fromEntries(CATS.map(c=>[c,l.accounts[c]===''?null:l.accounts[c]])),
   payees:l.payees.map(p=>({...p,person:p.person?Number(p.person):null,beneficiary:p.beneficiary?Number(p.beneficiary):null}))}))});
 const runPreview=async()=>{E('');try{P(await api('wage-comparisons/preview',body()))}catch(x:any){E(x.message);P(null)}};
 const usingSnap=!!f.snapshot;
 const [reviewed,R]=useState('');
 const [staffOverrides,setStaffOverrides]=useState({});
 const scope=[f.snapshot,f.field_doc,f.ulb,f.period_from,f.period_to].join('|');
 const isFE=f.wage_type==='FE wages';
 const countsFirst=usingSnap&&!existing&&reviewed!==scope;
 function addStaff(role:string){
  const row={...blankLine(),role,basis:'Per day'};
  F({...f,lines:countsFirst?[row]:[...f.lines,row]});
  R(scope);
  P(null);
 }
 const staffButtons=f.wage_type==='Regular wages'&&manualRoles.map(role=>
  <button key={role} className="soft" onClick={()=>addStaff(role)}><Plus size={14}/>Add {role.toLowerCase()}</button>);

 return <div className="wb-grid"><Section title={existing?`Edit draft WC-${String(existing.id).padStart(5,'0')}`:isFE?'New FE wage sheet':'New regular wage sheet'} sub={isFE?'Choose Property counts and enter rates for FE workers.':'Download the Scanify sheet first. Attach the supervisor sheet, compare counts, then enter rates.'}
  actions={<button className="soft" onClick={()=>done(existing?.id)}><ArrowLeft size={15}/>Back</button>}>
  <div className="fields four">
   <L label="Scanify ULB (for snapshots)"><UlbPicker value={f.app_id} onChange={(v,u)=>F({...f,app_id:v,ulb:u?.local_ulb||u?.name||'',snapshot:''})}/></L>
   <L label="ULB name on the sheet"><input value={f.ulb} onChange={e=>F({...f,ulb:e.target.value})}/></L>
   <L label="Work period from"><input type="date" value={f.period_from} onChange={e=>F({...f,period_from:e.target.value})}/></L>
   <L label="Work period to"><input type="date" value={f.period_to} onChange={e=>F({...f,period_to:e.target.value})}/></L>
   <L label="Accounts source: Scanify snapshot"><select value={f.snapshot} onChange={e=>{const item=snaps?.find(x=>String(x.id)===e.target.value);R('');P(null);F({...f,snapshot:e.target.value,period_from:item?.from_date||f.period_from,period_to:item?.to_date||f.period_to})}} disabled={!f.app_id}><option value="">{f.app_id?'Select snapshot…':'Choose a Scanify ULB first'}</option>{(snaps||[]).map(x=><option key={x.id} value={x.id}>#{x.id} · {ddmmyyyy(x.from_date)}–{ddmmyyyy(x.to_date)} · {x.source} · {x.status}</option>)}</select></L>
   {!isFE&&<>{existing&&!existing.snapshot&&<L label="Accounts workbook (if no snapshot)"><select value={f.accounts_doc} onChange={e=>F({...f,accounts_doc:e.target.value})}><option value="">None</option>{docs.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}</select></L>}
   <div><L label="Field supervisor sheet"><select value={f.field_doc} disabled={uploading} onChange={e=>{F({...f,field_doc:e.target.value});P(null);R('')}}><option value="">Not attached</option>{docs.map(d=><option key={d.id} value={d.id}>{d.name}</option>)}{f.field_doc&&!docs.some(d=>String(d.id)===String(f.field_doc))&&<option value={f.field_doc}>Wage sheet from the supervisor</option>}</select></L>
    <input hidden ref={filePicker} type="file" accept=".xlsx,.xls,.csv,.png,.jpg,.jpeg,.webp,.pdf,.docx,.txt" onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)attachSupervisor(file)}}/>
    <button type="button" className="soft small" disabled={uploading} onClick={()=>filePicker.current?.click()}>{uploading?'Uploading…':'Upload supervisor sheet'}</button><ErrorText e={uploadError}/></div></>}
   <L label="Coordinator confirmation"><select value={f.pcs} onChange={e=>F({...f,pcs:e.target.value})}><option value="">Not required</option>{(s.people||[]).filter(p=>p.role==='PCS').map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L>
  </div>
  {usingSnap&&!isFE&&snap&&<Note>Snapshot #{snap.id}: {snap.records?.length} employees · Master plates are included in house, street and liquid totals.</Note>}
 </Section>
 {countsFirst&&!isFE&&<div className="row gap">{staffButtons}</div>}
 <ErrorText e={historyError}/>
 {isFE?<FeRateSheet lastRate={lastRate} key={String(f.snapshot)} snap={String(snap?.id)===String(f.snapshot)?snap:null} existing={existing} done={done} header={body()}/>:!existing&&!usingSnap?<Note>Select a Scanify snapshot to continue.</Note>:countsFirst?(String(snap?.id)===String(f.snapshot)?<SnapshotCounts key={scope} snap={snap} doc={f.field_doc} ulb={f.ulb} overrides={staffOverrides[f.snapshot]||{}} updateStaff={(id,name)=>setStaffOverrides(prev=>({...prev,[f.snapshot]:{...prev[f.snapshot],[id]:name}}))} ready={rows=>{F({...f,lines:rows.length?rows.map(row=>({...blankLine(),...row})):[blankLine()]});P(null);R(scope)}}/>:<p>Loading Scanify sheet…</p>):<Section title="Workers and wage rates" sub="Confirm the names on the approval sheet and enter the accountant’s rate for each worker. For plate work, wages use the accepted plate count and round to the nearest rupee per worker." actions={<>{staffButtons}<button className="soft" onClick={()=>F({...f,lines:[...f.lines,blankLine()]})}><Plus size={14}/>Add row</button></>}>
  {f.lines.map((l,i)=><div className="wcline" key={i}>
   <div className="fields six">
    <L label={manualStaff(l)?l.role+' name':'Worker / team (as on field sheet)'}><input value={l.label} onChange={e=>set(i,manualStaff(l)?{label:e.target.value,payees:[{...l.payees[0],name:e.target.value},...l.payees.slice(1)]}:{label:e.target.value})}/></L>
    <L label="Type"><select disabled={usingSnap} value={l.role} onChange={e=>set(i,{role:e.target.value})}>{['Worker','Team','Contractor','Other than contractor','Photographer','Local supervisor','FE','Scanning','Other'].map(x=><option key={x}>{x}</option>)}</select></L>
    <L label="Pay basis"><select value={l.basis} onChange={e=>set(i,{basis:e.target.value})}>{(manualStaff(l)?['Per day','Fixed amount']:['Per plate','Per day','Fixed amount']).map(x=><option key={x}>{x}</option>)}</select></L>
    {!manualStaff(l)&&<><L label="Scanify ID">{usingSnap&&snap?<select value={l.qr_emp_id} onChange={e=>{const r=snap.records.find(x=>String(x.qr_emp_id)===e.target.value);const defaults=l.payees.length===1&&!l.payees[0].name&&!l.payees[0].rate&&!l.payees[0].person&&!l.payees[0].beneficiary;
    const previous=scanifyTeam(l.actual_staff||'');
    const untouched=previous.length===l.payees.length&&l.payees.every((p,j)=>p.name===previous[j]&&!p.rate&&!p.person&&!p.beneficiary);
    const payees=defaults||untouched?scanifyTeam(r?.emp_name||'').map(name=>({name,rate:'',person:''})):l.payees;
    set(i,{payees,qr_emp_id:e.target.value,label:l.label||r?.emp_name||'',actual_staff:r?.emp_name||'',role:r?.engagement||'Contractor'})}}><option value="">Select…</option>{snap.records.filter(r=>r.worker_type==='Regular').map(r=><option key={r.id} value={r.qr_emp_id}>{r.emp_name} · {r.qr_emp_id}</option>)}</select>:<input value={l.qr_emp_id} onChange={e=>set(i,{qr_emp_id:e.target.value.replace(/\D/g,'')})}/>}</L>
    <L label="Actual working staff"><input value={l.actual_staff} onChange={e=>set(i,{actual_staff:e.target.value})} placeholder="If different from Scanify name"/></L></>}
    {l.basis==='Per day'&&<L label="Approved days"><input value={l.days} onChange={e=>set(i,{days:e.target.value})} inputMode="decimal"/></L>}
   </div>
   {!manualStaff(l)&&<table className="dt counts"><thead><tr><th></th>{CATS.map(c=><th key={c}>{c.toUpperCase()}</th>)}</tr></thead><tbody>
    <tr><th>Field sheet</th>{CATS.map(c=><td key={c}><input inputMode="numeric" value={l.field[c]} onChange={e=>set(i,{field:{...l.field,[c]:e.target.value.replace(/\D/g,'')}})} aria-label={'Field '+c}/></td>)}</tr>
    {!usingSnap&&<tr><th>Accounts workbook</th>{CATS.map(c=><td key={c}><input inputMode="numeric" value={l.accounts[c]} onChange={e=>set(i,{accounts:{...l.accounts,[c]:e.target.value.replace(/\D/g,'')}})} aria-label={'Accounts '+c}/></td>)}</tr>}
   </tbody></table>}
   <div className="fields six"><L label="Remarks"><input value={l.remarks} onChange={e=>set(i,{remarks:e.target.value})}/></L></div>
   <div className="payees">{l.payees.map((p,k)=><div className="row gap" key={k}><L label="Worker on approval sheet"><input placeholder="Worker name" value={p.name} onChange={e=>set(i,{payees:l.payees.map((x,j)=>j===k?{...x,name:e.target.value}:x)})} aria-label="Worker on approval sheet"/></L>
    <L label={l.basis==='Per plate'?'Average per plate (₹)':l.basis==='Per day'?'Rate per day (₹)':'Fixed amount (₹)'}><input placeholder="Enter amount" inputMode="decimal" value={p.rate} onChange={e=>set(i,{payees:l.payees.map((x,j)=>j===k?{...x,rate:e.target.value}:x)})} /></L>
    <PreviousRate prior={lastRate(l.qr_emp_id,l.role,l.basis,p.name,snap?.records?.find(r=>String(r.qr_emp_id)===String(l.qr_emp_id))?.emp_name)}
      apply={rate=>set(i,{payees:l.payees.map((x,j)=>j===k?{...x,rate}:x)})}/>
    <details><summary>Optional wage claim setup</summary><select value={p.person} onChange={e=>set(i,{payees:l.payees.map((x,j)=>j===k?{...x,person:e.target.value,name:x.name||people.find(q=>String(q.id)===e.target.value)?.name||''}:x)})} aria-label="Team member"><option value="">Not linked to a team member</option>{people.map(q=><option key={q.id} value={q.id}>{q.name}</option>)}</select>
    <select value={p.beneficiary||''} onChange={e=>set(i,{payees:l.payees.map((x,j)=>j===k?{...x,beneficiary:e.target.value}:x)})} aria-label="Beneficiary"><option value="">Beneficiary later</option>{(s.beneficiaries||[]).map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></details>
    {l.payees.length>1&&<button className="iconbtn" aria-label="Remove worker" onClick={()=>set(i,{payees:l.payees.filter((_,j)=>j!==k)})}><Trash2 size={14}/></button>}</div>)}
    {!manualStaff(l)&&<button className="textbtn" onClick={()=>set(i,{payees:[...l.payees,{name:'',rate:l.payees[0]?.rate||'',person:''}],role:'Team'})}><Plus size={13}/>Add worker (shared team)</button>}
    {f.lines.length>1&&<button className="textbtn danger" onClick={()=>F({...f,lines:f.lines.filter((_,j)=>j!==i)})}><Trash2 size={13}/>Remove row</button>}</div>
  </div>)}
  <div className="row gap"><button className="soft" onClick={runPreview}>Calculate wages</button>
   <Busy label={existing?.status==='Submitted'?'Save check edits':existing?'Save draft':'Save comparison'} run={async()=>{if(existing){await api('wage-comparisons/'+existing.id,{...body(),version:existing.version});done(existing.id)}else{const r=await api('wage-comparisons',body());done(r.id)}}}/></div>
  <ErrorText e={err}/>
 </Section>}
 {!countsFirst&&preview&&<ComparisonTable c={preview} live/>}
 </div>
}

function PreviousRate({prior,apply}:any){
 if(!prior)return null;
 return <button type="button" className="textbtn small" title={'Approved sheet WC-'+prior.id}
  onClick={()=>apply(prior.rate)}>Use {inr(prior.rate)} · {ddmmyyyy(prior.period_to)}</button>;
}

type FeMember = {name:string, share?:string, person?:number|null, beneficiary?:number|null};
type FeTeam = {rate:string, members:FeMember[]};

function teamWage(plates:number, rate:string){
 if(!/^\d+(?:\.\d{1,12})?$/.test(rate))return null;
 const [whole,fraction='']=rate.split('.');
 const scale=10n**BigInt(fraction.length);
 const numerator=BigInt(plates)*BigInt(whole+fraction);
 const total=Number((2n*numerator+scale)/(2n*scale));
 return Number.isSafeInteger(total)?total:null;
}

function divideTeamWage(total:number, members:FeMember[]){
 const automatic=members.filter(p=>p.share===undefined).length;
 const available=Math.max(0,total-members.reduce((sum,p)=>sum+Number(p.share||0),0));
 if(!automatic)return members.map(p=>p.share!);
 const base=Math.floor(available/automatic);
 let extra=available%automatic;
 return members.map(p=>{
  if(p.share!==undefined)return p.share;
  if(extra>0){extra--;return String(base+1)}
  return String(base);
 });
}

function PropertyFeSheet({snap,existing,done,header,lastRate}:any){
 const [edits,setEdits]=useState<Record<string,FeTeam>>({});
 const workers=snap.records.filter(r=>r.worker_type==='FE');
 function team(row):FeTeam{
  if(edits[row.qr_emp_id])return edits[row.qr_emp_id];
  const saved=existing?.lines.find(l=>l.qr_emp_id===row.qr_emp_id && String(existing.snapshot)===String(snap.id));
  if(saved){
   const members=saved.payees.map(p=>({name:p.name,beneficiary:p.beneficiary,person:p.person}));
   const equal=divideTeamWage(Number(saved.proposed),members);
   return {rate:saved.team_rate??saved.payees[0].rate,members:members.map((p,i)=>({...p,share:Number(equal[i])===Number(saved.payees[i].amount)?undefined:saved.payees[i].amount}))};
  }
  const names=scanifyTeam(row.emp_name);
  return {rate:'',members:names.map(name=>({name}))};
 }
 const update=(r,next:FeTeam)=>setEdits(prev=>({...prev,[r.qr_emp_id]:next}));
 const total=(r,t:FeTeam)=>teamWage(CATS.reduce((n,c)=>n+Number(r.categories[c.toUpperCase()]?.value??0),0),t.rate);
 function allocation(r){
  const t=team(r), wage=total(r,t), shares=divideTeamWage(wage??0,t.members);
  const setMembers=(members:FeMember[])=>update(r,{...t,members});
  const reset=(members:FeMember[])=>setMembers(members.map(p=>({...p,share:undefined})));
  return <div>{t.members.map((p,i)=><div key={i} className="row gap">
   <input aria-label={'Payee '+(i+1)+' for '+r.emp_name} value={p.name} placeholder="Worker name" onChange={e=>setMembers(t.members.map((m,j)=>i===j?{name:e.target.value,share:m.share}:m))}/>
   <input style={{width:88}} aria-label={'Wage share for '+p.name} inputMode="numeric" placeholder="₹ share" disabled={wage===null} value={wage===null?'':shares[i]} onChange={e=>{const value=e.target.value;if(/^\d*$/.test(value))setMembers(t.members.map((m,j)=>i===j?{...m,share:value||undefined}:m))}}/>
   <button type="button" className="iconbtn" disabled={t.members.length===1} aria-label={'Remove '+p.name} onClick={()=>reset(t.members.filter((_,j)=>j!==i))}><Trash2 size={14}/></button>
  </div>)}<div className="row gap"><button className="textbtn" disabled={t.members.length>=20} onClick={()=>reset([...t.members,{name:''}])}>Add person</button>
  {t.members.some(p=>p.share!==undefined)&&<button className="textbtn" onClick={()=>reset(t.members)}>Split equally</button>}
  {wage!==null&&<small>Team wage {inr(wage)}</small>}</div></div>;
 }
 async function save(){
  const lines=workers.filter(r=>team(r).rate.trim()).map(r=>{
   const t=team(r), wage=total(r,t);
   if(wage===null)throw Error('Enter a valid rate for '+r.emp_name);
   const shares=divideTeamWage(wage,t.members);
   return {label:r.emp_name+' · '+r.qr_emp_id,qr_emp_id:r.qr_emp_id,role:'FE',basis:'Per plate',team_rate:t.rate,payees:t.members.map((p,i)=>({...p,share:shares[i]}))};
  });
  const result=await api('wage-comparisons'+(existing?'/'+existing.id:''),{...header,lines,field_doc:null,accounts_doc:null,version:existing?.version});
  done(existing?.id||result.id);
 }
 return <Section title="FE wages from Scanify" sub="Enter the team's rate per plate. Edit a share to divide the rest among the other workers.">
  <DataTable rows={workers} empty="No worker names end in FE in this snapshot." cols={[
   {key:'emp_name',label:'Scanify worker / team'},...CATS.map(c=>({key:c,label:c.toUpperCase(),render:r=>r.categories[c.toUpperCase()]?.value??'Missing'})),
   {key:'rate',label:'Team rate per plate (₹)',render:r=><><input style={{width:85}} aria-label={'Rate for '+r.emp_name} inputMode="decimal" value={team(r).rate} onChange={e=>update(r,{...team(r),rate:e.target.value})}/><PreviousRate prior={lastRate(r.qr_emp_id,'FE','Per plate','',r.emp_name)} apply={rate=>update(r,{...team(r),rate})}/></>},
   {key:'members',label:'Payees and shares (₹)',render:allocation}
  ]}/><Busy label="Save FE wage sheet" disabled={!workers.some(r=>team(r).rate.trim())} run={save}/>
 </Section>;
}

function FeRateSheet({snap,existing,done,header,lastRate}:any){
 const [rates,update]=useState<any>({});
 if(!snap)return <Note>Select a Scanify property-count snapshot to prepare FE wages.</Note>;
 if(snap.kind==='property_counts')return <PropertyFeSheet lastRate={lastRate} snap={snap} existing={existing} done={done} header={header}/>;
 const records=(snap.summary||[]).filter(r=>r.worker_type==='FE'||existing?.lines.some(l=>l.book_ref===JSON.stringify([r.emp_code,r.emp_type])));
 const key=r=>JSON.stringify([r.emp_code,r.emp_type]);
 const value=r=>{
  const prior=existing?.lines.find(l=>l.book_ref===key(r));
  return rates[key(r)]||(prior?{basis:prior.basis,rate:prior.payees[0]?.rate||''}:{basis:'',rate:''});
 };
 const change=(r,patch)=>update({...rates,[key(r)]:{...value(r),...patch}});
 return <Section title="FE wages from Scanify" actions={<a className="soft" href={'/api/scanify/snapshots/'+snap.id+'/xlsx'}>Download FE work sheet</a>}>
 <DataTable rows={records} cols={[{key:'emp_code',label:'Employee code'},{key:'emp_name',label:'Worker'},{key:'days',label:'Dates with records'},{key:'total',label:'Scanify Total'},{key:'issues',label:'Flagged rows'},
 {key:'basis',label:'Pay basis',render:r=><select aria-label="FE pay basis" value={value(r).basis} onChange={e=>change(r,{basis:e.target.value})}><option value="">Choose basis</option><option>Per day</option><option>Per FE unit</option></select>},
 {key:'rate',label:'Rate (₹)',render:r=><input aria-label="FE rate" inputMode="decimal" value={value(r).rate} onChange={e=>change(r,{rate:e.target.value})}/>} ]}/>
 <Busy label="Save FE wage sheet" disabled={!records.length} run={async()=>{
 const selected=records.filter(r=>value(r).basis||value(r).rate);
 if(!selected.length||selected.some(r=>!value(r).basis||!Number(value(r).rate)))throw Error('Choose a pay basis and enter a positive rate for each worker to include.');
 const lines=selected.map(r=>({label:r.emp_name+' · '+r.emp_code+' · '+r.emp_type,role:'FE',basis:value(r).basis,book_ref:key(r),payees:[{name:r.emp_name,rate:value(r).rate}]}));
 const result=await api('wage-comparisons'+(existing?'/'+existing.id:''),{...header,field_doc:null,accounts_doc:null,lines,version:existing?.version});
 done(existing?.id||result.id);
 }}/>
 </Section>
}

export function ComparisonTable({c,live=false}:any){
 if(c.wage_type==='FE wages'&&c.lines.every(l=>['Per FE unit','Per day','Per plate'].includes(l.basis)))return <Section title="FE wage calculation"><DataTable rows={c.lines} cols={[{key:'scanify_name',label:'Scanify employee'},{key:'basis',label:'Pay basis'},{key:'days',label:'Payable quantity',render:l=>l.basis==='Per plate'?l.accepted_total:l.days},{key:'rate',label:'Rate',render:l=>inr(l.team_rate??l.payees[0]?.rate)},{key:'proposed',label:'Wages',money:true},...(c.lines.some(l=>l.team_rate!=null)?[{key:'payees',label:'Payee shares',render:l=>l.payees.map((p,i)=><small key={i} className="block">{p.name} · {inr(p.amount)}</small>)}]:[])]}/></Section>;
 const lines=c.lines.map(l=>live?{...l,...Object.fromEntries(CATS.flatMap(x=>[['field_'+x,l.field[x]],['acct_'+x,l.accounts[x]],['accepted_'+x,l.accepted[x]]])),mismatch:CATS.filter(x=>l.field[x]!=null&&l.accounts[x]!=null&&l.field[x]!==l.accounts[x])}:l);
 return <Section title="Accepted plate counts and wages" sub={`${c.ulb} · ${ddmmyyyy(c.period_from)} to ${ddmmyyyy(c.period_to)} · ${c.accounts_source}${c.snapshot?' #'+c.snapshot:''}`}>
  <div className="summary4"><div><small>Unique accepted plates</small><b>{c.unique_plates}</b></div><div><small>Workers on sheet</small><b>{c.workers}</b></div><div><small>Proposed wages</small><b>{inr(c.total)}</b></div><div><small>Blocking issues</small><b className={c.blocking?'warn':''}>{c.blocking}</b></div></div>
  {c.blocking>0&&<Note kind="warn">{(c.issues||lines.flatMap(l=>l.issues.map(x=>l.label+': '+x))).slice(0,12).map((x,i)=><span key={i} className="block">{x}</span>)}</Note>}
  <div className="dt-wrap dt-cards"><table className="dt compare"><thead><tr><th>Worker / Team</th>{CATS.map(x=><th key={x} className="num">{x.toUpperCase()} accepted</th>)}<th className="num">Total Accepted Plates</th><th className="num">Approved Rate</th><th className="num">Proposed Wage</th><th>Remarks</th></tr></thead>
  <tbody>{lines.map((l,i)=><React.Fragment key={i}><tr>
   <td data-label="Worker / Team"><b>{l.label}</b><small className="block">{l.role} · {l.basis}</small></td>
   {CATS.map(x=><td key={x} data-label={x.toUpperCase()+' accepted'} className="num">{l['accepted_'+x]??'—'}</td>)}
   <td data-label="Total plates" className="num"><b>{l.accepted_total??'—'}</b></td><td data-label="Approved rate" className="num">{[...new Set(l.payees.map(p=>p.rate))].map(r=>'₹'+r).join(' / ')}{l.payees.length>1?' × '+l.payees.length:''}</td><td data-label="Proposed wage" className="num"><b>{inr(l.proposed)}</b></td><td data-label={l.remarks?'Remarks':undefined}>{l.remarks||''}</td></tr>
   <tr className="explain"><td colSpan={10}>{l.payees.map(p=><span key={p.name} className="chip">{p.name}: {inr(p.amount)}{Number(p.unrounded)!==Number(p.amount)?` (rounded from ${inr(p.unrounded)})`:''}</span>)}<details><summary>Source counts and calculation</summary><table className="dt"><thead><tr><th>Source</th>{CATS.map(x=><th key={x}>{x.toUpperCase()}</th>)}</tr></thead><tbody>{[['Supervisor','field'],[c.snapshot?'Scanify':'Accounts','acct']].map(([label,key])=><tr key={key}><th>{label}</th>{CATS.map(x=><td key={x}>{l[key+'_'+x]??'—'}</td>)}</tr>)}</tbody></table><ul>{l.explanation.map((e,k)=><li key={k}>{e}</li>)}{l.issues.map((e,k)=><li key={'i'+k} className="warn">{e}</li>)}</ul></details></td></tr></React.Fragment>)}</tbody></table></div>
 </Section>
}

function Detail({id,user,back,edit,openId}:any){
 const [c,err,load]=useLoad<any>('wage-comparisons/'+id,[id]);const [note,N]=useState(''),[msg,M]=useState('');
 const rv=useStage('wage',id,c?.version);
 if(err)return <ErrorText e={err}/>;if(!c)return <p className="muted">Loading…</p>;
 const sign=user?.role==='Signatory',fin=['Accounts','Signatory'].includes(user?.role),pcs=user?.role==='PCS'&&user.id===c.pcs;
 const act=(action:string)=>async()=>{const r=await api('wage-comparisons/'+id+'/action',{action,version:c.version,note});N('');if(action==='Revise'&&r.id!==id)openId(r.id);else load()};
 return <div className="wb-grid"><Section title={`WC-${String(c.id).padStart(5,'0')} · ${c.ulb}`} sub={`${ddmmyyyy(c.period_from)} to ${ddmmyyyy(c.period_to)} · ${c.wage_type} · prepared by ${c.author_name} ${stamp(c.created)}`}
  actions={<><Pill v={c.status}/><a className="soft small" href={`/api/wage-comparisons/${id}/xlsx`}><Download size={14}/>Excel</a><a className="soft small" href={`/api/wage-comparisons/${id}/pdf`}><FileText size={14}/>PDF</a><button className="soft small" onClick={back}><ArrowLeft size={14}/>All comparisons</button></>}>
  <div className="kv"><span>Submitted</span><b>{c.submitted?`${c.submitted_name} · ${stamp(c.submitted)}`:'—'}</b><span>Coordinator</span><b>{c.pcs?`${c.pcs_name}: ${c.confirmed?`confirmed ${stamp(c.confirmed)} – ${c.confirm_note}`:'awaiting confirmation'}`:'Not required'}</b>
  <span>Signatory approval</span><b>{c.approved?`${c.approved_name} · ${stamp(c.approved)} ${c.approve_note}`:'—'}</b><span>Wage claims</span><b>{c.claims.length?c.claims.map(x=>'FL-'+String(x.id).padStart(5,'0')).join(', '):'None created'}</b>
  {c.revises&&<><span>Revises</span><b>WC-{String(c.revises).padStart(5,'0')}</b></>}{c.closed_reason&&<><span>Closed</span><b>{c.closed_reason}</b></>}</div>
  <Note>Approval is not payment. After paying, mark the workers paid below, or upload the filled bank sheet in Wages, Paid wages.</Note>
  <div className="row gap wrap">
   {(fin||pcs)&&['Draft','Submitted','Coordinator confirmed','Approved'].includes(c.status)&&<input className="grow" placeholder="Note or reason (required for confirm, return, reject and revise)" value={note} onChange={e=>N(e.target.value)} aria-label="Note"/>}
   {rv?.can.check&&<button className="soft" onClick={()=>edit(c)}>Edit wages during {rv.stage.toLowerCase()}</button>}
   {fin&&c.status==='Draft'&&<><button className="soft" onClick={()=>edit(c)}>Edit draft</button><Busy label="Send for checking" run={act("Submit")}/></>}
   {sign&&rv?.stage==='Signatory approval'&&<Busy label="Approve (Signatory)" run={act('Approve')} disabled={rv.open_remarks>0}/>}
   {sign&&['Submitted','Coordinator confirmed'].includes(c.status)&&rv?.stage&&rv.stage!=='Signatory approval'&&<span className="muted small">Approval comes after the {rv.stage.toLowerCase()} (see Checking below).</span>}
   {fin&&['Submitted','Coordinator confirmed'].includes(c.status)&&<Busy cls="soft" label="Return to draft" run={act('Return')}/>}
   {fin&&['Draft','Submitted','Coordinator confirmed'].includes(c.status)&&<Busy cls="soft" label="Reject" run={act('Reject')}/>}
   {fin&&['Submitted','Coordinator confirmed','Approved'].includes(c.status)&&<Busy cls="soft" label="Revise" run={act('Revise')}/>}
   {fin&&c.status==='Approved'&&<Busy cls="soft" label="Create wage claims (separate step)" confirm="Linked workers will be paid through claims and excluded from wage bank sheets. Already paid workers are skipped. Continue?" run={async()=>{const r=await api('wage-comparisons/'+id+'/claims',{version:c.version});M(`Created ${r.created.length} claim(s).`+(r.skipped.length?' Skipped: '+r.skipped.join('; '):''));load()}}/>}
  </div>{msg&&<Note>{msg}</Note>}
 </Section>
 {c.status!=='Draft'&&c.status!=='Rejected'&&<ReviewPanel key={c.version} entity="wage" id={id} user={user} changed={load}/>}
 <ComparisonTable c={c}/>
 {fin&&<PayeeBank c={c} changed={load}/>}
 <Section title="History"><DataTable search={false} rows={c.history} cols={[{key:'time',label:'Time',render:r=>stamp(r.time)},{key:'name',label:'By'},{key:'event',label:'Action'},{key:'detail',label:'Detail',render:r=><span className="wrapcell">{plainDetail(r.detail)}</span>}]}/></Section></div>
}
