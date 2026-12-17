import {QrInbox} from './qr-inbox';
import React,{useState} from 'react';
import {api} from './lib';
import {Busy,DataTable,ErrorText,L,Note,Section,ddmmyyyy,inr,useLoad} from './workbench';
import {AdvanceForm} from './supervisor-settlement';
import {PersonDialog} from './field-team';
import {configuredPeriod} from './periods';

const endpoint='supervisor-expenses/qr';
function newEntry(){
 const now=new Date();
 const date=new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,10);
 return {date,supervisor:'',ulb:'',category:'',amount:'',description:'',bank:'',beneficiary:'',advance:'',token:crypto.randomUUID()};
}

export function QrPayments({canWrite,open}:any){
 const [opts,err,reloadPeople]=useLoad<any>('supervisor-expenses/options');
 const [tab,mode]=useState(0);
 if(err)return <ErrorText e={err}/>;
 if(!opts)return <p>Loading QR payments…</p>;
 return <div className="wb-grid">
  <div className="tabs">{['QR inbox','Company QR','Against QR advance'].map((label,i)=><button key={label} className={tab===i?'active':''} onClick={()=>mode(i)}>{label}</button>)}</div>
  {tab===0?<QrInbox reloadPeople={reloadPeople} opts={opts} canWrite={canWrite} open={open}/>:<Register reloadPeople={reloadPeople} key={tab} advance={tab===2} opts={opts} canWrite={canWrite} open={open}/>}
 </div>
}

function Register({reloadPeople,advance,opts,canWrite,open}:any){
 const [data,error,reload]=useLoad<any>(endpoint);
 const [adding,add]=useState(false);
 const [form,set]=useState(newEntry);
 const [target,select]=useState('');
 const [sheetId,pick]=useState('');
 const [issue,show]=useState(false);
 const [saved,done]=useState(0);
 if(error)return <ErrorText e={error}/>;
 if(!data||!opts)return <p>Loading QR payments…</p>;
 const supervisor=opts.supervisors.find(x=>String(x.id)===form.supervisor);
 const drafts=data.drafts.filter(x=>x.supervisor===supervisor?.id&&x.ulb===form.ulb&&x.period_start<=form.date&&x.period_end>=form.date);
 const sheet=drafts.find(x=>String(x.id)===sheetId)||(drafts.length===1?drafts[0]:null);
 const matches=data.lines.filter(x=>x.sheet===sheet?.id&&x.date===form.date&&x.category===form.category);
 const destination=target||(matches.length?'':'new');
 const period=configuredPeriod(form.date,opts.cycles,form.supervisor,form.ulb);
 const advances=data.advances.filter(x=>x.supervisor===supervisor?.id&&x.date<=form.date&&Number(x.left)>0);
 const rows=data.items.filter(x=>!!x.advance===advance);
 function update(patch:any){
  set({...form,...patch});select('');pick('');done(0);
 }
 async function save(){
  const result=await api(endpoint,{...form,funding:advance?'advance':'company',advance:advance?form.advance:'',
   sheet:sheet?.id,version:sheet?.version,line:destination==='new'?null:destination,period_start:period[0],period_end:period[1]});
  done(result.id);select('');pick('');
  set({...newEntry(),date:form.date,ulb:form.ulb,supervisor:form.supervisor});
  await reload();
 }
 return <div className="wb-grid">
  {canWrite&&<Section title={advance?'Record spending from a QR advance':'Record a company QR payment'}
   sub={advance?'Choose the advance already matched to the sheet. Spending uses its balance without a second deduction.':'The company-paid amount comes off the supervisor’s reimbursement.'}>
   <div className="fields four">
    <L label="Payment date"><input type="date" value={form.date} onChange={e=>update({date:e.target.value,advance:''})}/></L>
    <L label="Field supervisor"><select value={form.supervisor} onChange={e=>{const s=opts.supervisors.find(x=>String(x.id)===e.target.value);update({supervisor:e.target.value,ulb:s?.ulb||'',advance:''})}}>
     <option value="">Choose supervisor…</option>{opts.supervisors.map(x=><option key={x.id} value={x.id}>{x.name} · {x.code}</option>)}</select></L>
    <button type="button" className="soft small" onClick={()=>add(true)}>+ New supervisor</button>
    {adding&&<PersonDialog kind="fs" close={()=>add(false)} saved={r=>{
     add(false);update({supervisor:String(r.id),ulb:r.ulb,advance:''});void reloadPeople();
    }}/>}
    <L label="ULB"><input list="qr-ulbs" placeholder="Type or select ULB" value={form.ulb} onChange={e=>update({ulb:e.target.value})}/><datalist id="qr-ulbs">{opts.ulbs.map(x=><option key={x} value={x}/>)}</datalist></L>
    <L label="Expense head"><select value={form.category} onChange={e=>update({category:e.target.value})}><option value="">Choose head…</option>{opts.categories.map(x=><option key={x}>{x}</option>)}</select></L>
    {advance&&<><L label="QR advance"><select value={form.advance} onChange={e=>set({...form,advance:e.target.value})}><option value="">Choose advance…</option>{advances.map(x=><option key={x.id} value={x.id}>#{x.id} · {ddmmyyyy(x.date)} · {inr(x.left)} unspent · {x.note}</option>)}</select></L>
    <button className="soft" disabled={!supervisor} onClick={()=>show(true)}>Record advance given</button></>}
    <L label="Amount (₹)"><input inputMode="decimal" value={form.amount} onChange={e=>set({...form,amount:e.target.value})}/></L>
    <L label="Bank, number or QR details (optional)"><input value={form.bank} onChange={e=>set({...form,bank:e.target.value})}/></L>
    <L label="Beneficiary (optional)"><input value={form.beneficiary} onChange={e=>set({...form,beneficiary:e.target.value})}/></L>
    {drafts.length>1&&<L label="Draft sheet"><select value={sheetId} onChange={e=>{pick(e.target.value);select('')}}><option value="">Choose period…</option>{drafts.map(x=><option key={x.id} value={x.id}>#{x.id} · {ddmmyyyy(x.period_start)} – {ddmmyyyy(x.period_end)}</option>)}</select></L>}
   </div>
   {form.date&&supervisor&&form.category&&form.ulb&&(!drafts.length||sheet)&&<>
    <p className="small">{sheet?'Draft #'+sheet.id:'New draft'} · {ddmmyyyy(sheet?.period_start||period[0])} – {ddmmyyyy(sheet?.period_end||period[1])}</p>
    <div className="fields"><L label="Expense line"><select value={destination} onChange={e=>select(e.target.value)}>
     {matches.length>0&&<option value="">Choose a matching line or create one…</option>}
     {matches.map(x=><option key={x.id} value={x.id}>#{x.id} · {x.description||x.category} · {inr(x.claimed)} claimed · {inr(x.paid)} company QR</option>)}
     <option value="new">Create a new {form.category} line for this amount</option></select></L>
     {destination==='new'&&<L label="Description"><input value={form.description} placeholder={form.category} onChange={e=>set({...form,description:e.target.value})}/></L>}</div>
   </>}
   <Busy label={destination==='new'?'Add payment and expense line':'Link payment to expense'} disabled={!supervisor||!form.date||!form.ulb.trim()||!form.category||!(Number(form.amount)>0)||!destination||(drafts.length>0&&!sheet)||(advance&&!form.advance)} run={save}/>
   {saved>0&&<Note>Payment recorded. <button className="textbtn" onClick={()=>open(saved)}>Open expense sheet #{saved}</button></Note>}
   {issue&&<AdvanceForm supervisor={supervisor.id} name={supervisor.name} kind="Advance for QR payments" close={()=>show(false)} saved={()=>{show(false);reload()}}/>}
  </Section>}
  <Section title={advance?'QR advance spending':'Company QR register'}>
   <DataTable key={String(advance)} rows={rows} empty="No payments recorded." cols={[
    {key:'date',label:'Date',date:true},{key:'ulb',label:'ULB'},{key:'name',label:'Supervisor'},{key:'category',label:'Expense head'},
    {key:'description',label:'Description'},{key:'amount',label:'Amount',money:true},
    ...(advance?[{key:'advance',label:'Advance #'}]:[]),{key:'bank',label:'Bank / QR'},{key:'beneficiary',label:'Beneficiary'},
    {key:'sheet',label:'Sheet',render:r=><button className="textbtn" onClick={()=>open(r.sheet)}>#{r.sheet} · {r.status}</button>},
    {key:'id',label:'',render:r=>canWrite&&r.id&&r.status==='Draft'?<Busy cls="textbtn danger small" label="Unlink" confirm="Remove this payment link? The expense line stays on the sheet." run={async()=>{await api(endpoint+'/'+r.id+'/undo',{});done(0);await reload()}}/>:null}
   ]}/>
  </Section>
 </div>
}
