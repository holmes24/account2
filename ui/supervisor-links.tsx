import React,{useState} from 'react';
import {Copy,MessageCircle,ExternalLink} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,ErrorText,Busy,L,Note,Section,stamp,ddmmyyyy} from './workbench';

/* The private phone link of each field supervisor, and the wage sheets that arrive through it. */
export function SupervisorLinks({close}:any){
 const [d,err,load]=useLoad<any>('supervisor-links',[]);
 const [msg,M]=useState(''),[web,W]=useState<string|null>(null),[edit,E]=useState(false);
 const full=(path:string)=>(d.address||location.origin)+path;
 const copy=async(r:any,path:string)=>{
  try{await navigator.clipboard.writeText(full(path));M(`Link for ${r.name} copied.${d.address?' Send it only to them.':''}`)}
  catch{M('Copy this link: '+full(path))}
 };
 const act=async(r:any,action:string)=>{const x=await api('supervisor-links/'+r.supervisor,{action});await load();return x.path};
 const words=(r:any)=>`Namaste ${r.name}, this is your private FieldLedger link for expense sheets, wage sheets, bills and payment QR. Please do not share it.\n${full(r.path)}`;
 const phone=(r:any)=>{const n=String(r.phone||'').replace(/\D/g,'');return n.length===10?'91'+n:n.length>10?n:''};
 return <Modal title="Supervisor links" sub="Each field supervisor gets one private link. It opens on their phone without a login. The expense sheet opens already filled with the bills and QRs recorded for that cycle; they correct it, add what is missing and send it." onClose={close} wide>
  <div className="pad">
   <ErrorText e={err}/>
   {d&&(d.address?<p className="muted small">Links open from any phone at <b>{d.address}</b>. This computer, FieldLedger and the “Start supervisor links” window must be running. <button className="textbtn small" onClick={()=>{W(d.address);E(true)}}>Change address</button></p>
    :<Note kind="warn">For now these links open only on this computer, so you can try them here. To let phones outside open them, run “Start supervisor links” in the FieldLedger folder. <button className="textbtn small" onClick={()=>{W('');E(true)}}>I have my own web address</button></Note>)}
   {edit&&<div className="row gap"><L label="Web address for supervisors"><input value={web||''} onChange={e=>W(e.target.value)} placeholder="https://…"/></L><Busy cls="soft" label="Save address" run={async()=>{await api('supervisor-links/address',{address:web});E(false);await load()}}/><button className="textbtn" onClick={()=>E(false)}>Cancel</button></div>}
   {msg&&<p role="status" className="wb-note">{msg}</p>}
   <DataTable rows={(d?.items||[]).map((x:any)=>({...x,id:x.supervisor}))} cols={[{key:'name',label:'Supervisor',render:(r:any)=><>{r.name}<small>{[r.code,r.ulb,r.pc_name&&'PC '+r.pc_name].filter(Boolean).join(' · ')}</small></>},
    {key:'state',label:'Link',render:(r:any)=><><span className={'pill '+(r.state==='On'?'good':'grey')}>{r.state==='On'?'Working':r.state==='Off'?'Turned off':'Not made yet'}</span>{r.state==='On'&&<small>{r.last_opened?'Last opened '+stamp(r.last_opened):'Not opened yet'}</small>}</>},
    {key:'sent',label:'Sheets sent',num:true},{key:'unsent',label:'Being filled',num:true},
    {key:'go',label:'',render:(r:any)=>r.state==='On'?<span className="row gap wrap"><button className="primary small" onClick={()=>copy(r,r.path)}><Copy size={13}/>Copy link</button>
      <button className="soft small" onClick={()=>copy(r,r.path+'#/new/wage')}>Copy wage sheet</button>
      <button className="soft small" onClick={()=>copy(r,r.path+'#/new/expense')} title="The sheet opens already filled with the bills and QRs recorded for the cycle">Copy expense sheet</button>
      {d.address&&<a className="soft small" target="_blank" rel="noopener noreferrer" href={`https://wa.me/${phone(r)}?text=${encodeURIComponent(words(r))}`}><MessageCircle size={13}/>Send on WhatsApp</a>}
      <a className="soft small" target="_blank" rel="noopener" href={r.path}><ExternalLink size={13}/>Open</a>
      <Busy cls="textbtn small" label="Make new link" confirm={`Make a new link for ${r.name}? The old link stops working at once.`} run={async()=>{await act(r,'renew');M('New link made. Copy it and send it to '+r.name+'.')}}/>
      <Busy cls="textbtn small" label="Turn off" run={async()=>{await act(r,'off');M('Link turned off for '+r.name+'.')}}/></span>
     :<Busy cls="soft small" label={r.state==='Off'?'Turn on':'Make link'} run={async()=>{const path=await act(r,'create');await copy(r,path)}}/>}]}
    empty="No field supervisors yet. Add them under “PCs and field supervisors”."/>
  </div>
 </Modal>;
}

/** A reason box; the supervisor reads these words on their phone. */
export function SendBack({path,done}:any){
 const [open,O]=useState(false),[reason,R]=useState('');
 if(!open)return <button type="button" className="soft small" onClick={()=>O(true)}>Send back to supervisor</button>;
 return <span className="row gap wrap"><input autoFocus aria-label="What should the supervisor correct" placeholder="What should they correct? They see this on their phone." value={reason} onChange={e=>R(e.target.value)} style={{minWidth:300}}/>
  <Busy cls="primary small" label="Send back" disabled={reason.trim().length<3} run={async()=>{await api(path,{reason});O(false);R('');await done()}}/><button type="button" className="textbtn small" onClick={()=>O(false)}>Cancel</button></span>;
}

const TONE:any={New:'amber',Used:'good','Sent back':'red'};
export function WageInbox({start,openSheet,canWrite}:any){
 const [d,err,load]=useLoad<any>('supervisor-submissions/wages',[]);
 const [all,A]=useState(false);
 const [made]=useLoad<any[]>('wage-comparisons?status=',[d]);
 const cover=(r:any)=>(made||[]).find((c:any)=>c.wage_type==='Regular wages'&&!['Rejected','Revised'].includes(c.status)&&c.ulb===r.ulb&&c.period_from<=r.period_end&&c.period_to>=r.period_start);
 const twice=(r:any)=>items.filter((x:any)=>x.state==='New'&&x.code===r.code&&x.ulb===r.ulb&&x.period_start===r.period_start&&x.period_end===r.period_end).length>1;
 const items=d?.items||[],fresh=items.filter((x:any)=>x.state==='New');
 if(!items.length)return err?<ErrorText e={err}/>:null;
 return <Section title="Wage sheets from supervisors" sub="Sent from their phones. Start a wage sheet to compare the plates with Scanify." actions={items.length>fresh.length&&<button className="soft small" aria-expanded={all} onClick={()=>A(!all)}>{all?'Show new only':`Show all (${items.length})`}</button>}>
  <DataTable key={String(all)} search={items.length>8} rows={all?items:fresh} empty="No new wage sheets." cols={[{key:'name',label:'Supervisor',render:(r:any)=><>{r.name}<small>{r.code}{r.pc_name?' · PC '+r.pc_name:''}</small></>},{key:'ulb',label:'ULB',render:(r:any)=>r.ulb||'—'},
   {key:'period_start',label:'Work dates',render:(r:any)=><span className="nowrap">{ddmmyyyy(r.period_start)}<small>to {ddmmyyyy(r.period_end)}</small></span>},
   {key:'total',label:'Plates',num:true,render:(r:any)=>r.source==='form'?<>{r.total}<small>{r.count} team{r.count===1?'':'s'}{r.rate?` · says ₹${r.rate} a plate`:''}</small></>:<small>Read from the {r.source==='photo'?'photo':'Excel file'}</small>},
   {key:'sent',label:'Sent',render:(r:any)=><span className="nowrap">{stamp(r.sent)}</span>},
   {key:'state',label:'Status',render:(r:any)=><><span className={'pill '+(TONE[r.state]||'grey')}>{r.state==='Used'?'On a wage sheet':r.state}</span>{(r.note||r.remark)&&<small>{r.note||r.remark}</small>}{r.state==='New'&&twice(r)&&<small className="fs-red">Same dates sent twice</small>}{r.state==='New'&&cover(r)&&<small className="fs-red">WC-{String(cover(r).id).padStart(5,'0')} is already made for this ULB and dates</small>}</>},
   {key:'go',label:'',render:(r:any)=><span className="row gap wrap"><a className="soft small" href={`/api/documents/${r.doc}/original`} target="_blank" rel="noopener">{r.source==='photo'?'See photo':'Excel'}</a>
     {r.comparison&&<button className="soft small" onClick={()=>openSheet(r.comparison)}>Open wage sheet</button>}
     {canWrite&&r.state==='New'&&<>{cover(r)&&<button className="primary small" onClick={()=>openSheet(cover(r).id)}>Open WC-{String(cover(r).id).padStart(5,'0')}</button>}<button className={(cover(r)?'soft':'primary')+' small'} onClick={()=>start(r)}>Start wage sheet</button>{r.source==='form'&&<SendBack path={`supervisor-submissions/wages/${r.id}/return`} done={load}/>}<Busy cls="textbtn small" label="Not needed" run={async()=>{await api(`supervisor-submissions/wages/${r.id}/return`,{not_needed:true});await load()}}/></>}</span>}]}/>
 </Section>;
}
