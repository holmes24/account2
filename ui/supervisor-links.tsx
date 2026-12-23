import React,{useState} from 'react';
import {Copy,MessageCircle,ExternalLink} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,ErrorText,Busy,L,Note,Section,stamp,ddmmyyyy} from './workbench';

/* The private phone link of each field supervisor, and the wage sheets that arrive through it. */
export function SupervisorLinks({close}:any){
 const [d,err,load]=useLoad<any>('supervisor-links',[]);
 const [msg,M]=useState(''),[web,W]=useState<string|null>(null),[edit,E]=useState(false);
 const [secret,setSecret]=useState('');
 const [chosen,choose]=useState<any>(null),[cycle,setCycle]=useState(1);
 const full=(path:string)=>(d.address||location.origin)+path;
 const copy=async(r:any,path:string)=>{
  try{await navigator.clipboard.writeText(full(path));M(`Link for ${r.name} copied.${d.address?' Send it only to them.':''}`)}
  catch{M('Copy this link: '+full(path))}
 };
 const act=async(r:any,action:string)=>{const x=await api('supervisor-links/'+r.supervisor,{action});await load();return x.path};
 const words=(r:any)=>`Namaste ${r.name}, this is your private FieldLedger link for expense sheets, wage sheets, bills and payment QR. Please do not share it.\n${full(r.path)}`;
 const sheet=(r:any)=>r.path+'#/sheet/'+r.cycles[cycle].join('/');
 const days=(r:any)=>r.cycles[cycle].map((x:string)=>ddmmyyyy(x).slice(0,5)).join(' to ');
 const ask=(r:any)=>`Namaste ${r.name}, please check your expense sheet for ${r.cycles[cycle].map((x:string)=>ddmmyyyy(x)).join(' to ')}. The bills and QR you sent are already on it. Correct any wrong amount, add what is missing and press Send. This link is private, please do not share it.\n${full(sheet(r))}`;
 const phone=(r:any)=>{const n=String(r.phone||'').replace(/\D/g,'');return n.length===10?'91'+n:n.length>10?n:''};
 return <Modal title="Supervisor links" sub="Each field supervisor gets one private link. It opens on their phone without a login. They can only send their own sheets, bills and QRs, and see what happened to them." onClose={close} wide>
  <div className="pad">
   <ErrorText e={err}/>
   {d&&(d.address?<p className="muted small">Links open from any phone at <b>{d.address}</b>. This computer, FieldLedger and the “Start supervisor links” window must be running. <button className="textbtn small" onClick={()=>{W(d.address);E(true)}}>Change address</button></p>
    :<Note kind="warn">For now these links open only on this computer, so you can try them here. To let phones outside open them, run “Start supervisor links” in the FieldLedger folder. <button className="textbtn small" onClick={()=>{W('');E(true)}}>I have my own web address</button></Note>)}
   {edit&&<div className="row gap"><L label="Web address for supervisors"><input value={web||''} onChange={e=>W(e.target.value)} placeholder="https://…"/></L><Busy cls="soft" label="Save address" run={async()=>{await api('supervisor-links/address',{address:web});E(false);await load()}}/><button className="textbtn" onClick={()=>E(false)}>Cancel</button></div>}
   {d&&<details className="wb-note"><summary>WhatsApp · Interakt {d.interakt?'· secret configured':'· setup needed'} · {d.incoming.length} recent messages</summary>
    <p>Use the field server’s HTTPS address ending in <b>/interakt</b>. Only linked numbers can submit. Choose WhatsApp setup beside a supervisor to link a number or import a saved attachment.</p>
    {d.address?.startsWith('https://')&&<p>Callback <code>{d.address}/interakt</code></p>}
    {d.configure_webhook&&<div className="row gap wrap">
     <L label="Interakt webhook secret"><input type="password" autoComplete="new-password" value={secret} onChange={e=>setSecret(e.target.value)} placeholder={d.interakt?'Saved · enter to replace':'Paste secret here'}/></L>
     <Busy label="Save webhook secret" disabled={!secret.trim()} run={async()=>{await api('supervisor-links/webhook/secret',{secret});setSecret('');await load();M('Webhook secret saved locally. Send a test message from a linked number.')}}/>
    </div>}
    <button className="soft small" onClick={()=>load()}>Refresh messages</button>
    {d.incoming.map(x=><p key={x.id}>{stamp(x.received)} · {x.name} ({x.code}) · {x.state} · {x.result}</p>)}
   </details>}
   {chosen&&<WhatsAppSetup key={chosen.supervisor} row={chosen} close={()=>choose(null)} load={load}/>}
   <div className="row gap wrap"><L label="Expense sheet link for"><select value={cycle} onChange={e=>setCycle(Number(e.target.value))}><option value={0}>This expense cycle</option><option value={1}>Last expense cycle</option></select></L>
    <p className="muted small">At the end of a cycle, send each supervisor their sheet. It opens already filled with the bills and QRs you have. They correct or add, press Send, and it comes to you for comparison.</p></div>
   {msg&&<p role="status" className="wb-note">{msg}</p>}
   <DataTable rows={(d?.items||[]).map((x:any)=>({...x,id:x.supervisor}))} cols={[{key:'name',label:'Supervisor',render:(r:any)=><>{r.name}<small>{[r.code,r.ulb,r.pc_name&&'PC '+r.pc_name].filter(Boolean).join(' · ')}</small></>},
    {key:'state',label:'Link',render:(r:any)=><><span className={'pill '+(r.state==='On'?'good':'grey')}>{r.state==='On'?'Working':r.state==='Off'?'Turned off':'Not made yet'}</span>{r.state==='On'&&<small>{r.last_opened?'Last opened '+stamp(r.last_opened):'Not opened yet'}</small>}</>},
    {key:'sent',label:'Sheets sent',num:true},{key:'unsent',label:'Being filled',num:true},
    {key:'go',label:'',render:(r:any)=>r.state==='On'?<span className="row gap wrap"><button className="primary small" onClick={()=>copy(r,r.path)}><Copy size={13}/>Copy link</button>
      <button className="soft small" onClick={()=>copy(r,r.path+'#/new/wage')}>Copy wages</button>
      <button className="soft small" onClick={()=>copy(r,sheet(r))}>Copy expense sheet {days(r)}</button>
      <button className="soft small" onClick={()=>{choose(r);M('');setTimeout(()=>document.getElementById('wa-setup')?.scrollIntoView({block:'center'}),60)}}>WhatsApp setup {r.whatsapp?'✓':''}</button>
      {d.address&&<a className="soft small" target="_blank" rel="noopener noreferrer" href={`https://wa.me/${phone(r)}?text=${encodeURIComponent(words(r))}`}><MessageCircle size={13}/>WhatsApp</a>}
      {d.address&&<a className="soft small" target="_blank" rel="noopener noreferrer" href={`https://wa.me/${phone(r)}?text=${encodeURIComponent(ask(r))}`}><MessageCircle size={13}/>Ask for sheet {days(r)}</a>}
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
 const items=d?.items||[],fresh=items.filter((x:any)=>x.state==='New');
 if(!items.length)return err?<ErrorText e={err}/>:null;
 return <Section title="Wage sheets from supervisors" sub="Sent from their phones. Start a wage sheet to compare the plates with Scanify." actions={items.length>fresh.length&&<button className="soft small" aria-expanded={all} onClick={()=>A(!all)}>{all?'Show new only':`Show all (${items.length})`}</button>}>
  <DataTable key={String(all)} search={items.length>8} rows={all?items:fresh} empty="No new wage sheets." cols={[{key:'name',label:'Supervisor',render:(r:any)=><>{r.name}<small>{r.code}{r.pc_name?' · PC '+r.pc_name:''}</small></>},{key:'ulb',label:'ULB',render:(r:any)=>r.ulb||'—'},
   {key:'period_start',label:'Work dates',render:(r:any)=><span className="nowrap">{ddmmyyyy(r.period_start)}<small>to {ddmmyyyy(r.period_end)}</small></span>},
   {key:'total',label:'Plates',num:true,render:(r:any)=>r.source==='form'?<>{r.total}<small>{r.count} team{r.count===1?'':'s'}{r.rate?` · says ₹${r.rate} a plate`:''}</small></>:<small>Read from the {r.source==='photo'?'photo':'Excel file'}</small>},
   {key:'sent',label:'Sent',render:(r:any)=>stamp(r.sent)},
   {key:'state',label:'Status',render:(r:any)=><><span className={'pill '+(TONE[r.state]||'grey')}>{r.state==='Used'?'On a wage sheet':r.state}</span>{(r.note||r.remark)&&<small>{r.note||r.remark}</small>}</>},
   {key:'go',label:'',render:(r:any)=><span className="row gap wrap"><a className="soft small" href={`/api/documents/${r.doc}/original`} target="_blank" rel="noopener">{r.source==='photo'?'See photo':'Excel'}</a>
     {r.comparison&&<button className="soft small" onClick={()=>openSheet(r.comparison)}>Open wage sheet</button>}
     {canWrite&&r.state==='New'&&<><button className="primary small" onClick={()=>start(r)}>Start wage sheet</button>{r.source==='form'&&<SendBack path={`supervisor-submissions/wages/${r.id}/return`} done={load}/>}<Busy cls="textbtn small" label="Not needed" run={async()=>{await api(`supervisor-submissions/wages/${r.id}/return`,{not_needed:true});await load()}}/></>}</span>}]}/>
 </Section>;
}

function WhatsAppSetup({row,load,close}:any){
 const [phone,P]=useState(row.whatsapp||row.phone||''),[result,R]=useState(''),[file,F]=useState<File|null>(null),[caption,C]=useState('');
 const bind=async(number:string)=>{await api('supervisor-links/interakt/'+row.supervisor,{phone:number});P(number);R(number?'WhatsApp number linked.':'Number removed.');await load()};
 return <section id="wa-setup" className="wb-note">
  <div className="row gap wrap"><strong>{row.name} · {row.code} · {row.ulb}</strong><button className="soft small" onClick={close}>Close</button></div>
  <div className="row gap wrap">
   <L label="Verified WhatsApp number"><input type="tel" value={phone} placeholder="+91…" onChange={e=>P(e.target.value)}/></L>
   <Busy label="Link number" disabled={!phone.trim()} confirm={'Have you verified this number belongs to '+row.name+'?'} run={()=>bind(phone.trim())}/>
   <Busy cls="soft" label="Unlink" confirm="Stop receiving messages from this number?" run={()=>bind('')}/>
  </div>
  <h4>Import a saved WhatsApp attachment</h4>
  <p>Manual import writes to this supervisor’s records. Use Bill, QR, Wages or Expenses. For sheet photos include both dates, e.g. Wages 14/12/2026 to 20/12/2026. QR uploads use today’s date and stay pending.</p>
  <div className="row gap wrap">
   <L label="Attachment"><input type="file" accept=".xlsx,.jpg,.jpeg,.png,.webp,.pdf" onChange={e=>{F(e.target.files?.[0]||null);R('')}}/></L>
   <L label="Caption"><input value={caption} onChange={e=>C(e.target.value)} placeholder="Auto detect"/></L>
   <Busy label="Import attachment" disabled={!file} run={async()=>{
    if(!file)return;
    R('');const data=new FormData();data.set('file',file);data.set('caption',caption);
    const out=await api('supervisor-links/import/'+row.supervisor,data);R(out.result);await load();
   }}/>
  </div>
  {result&&<p role="status"><b>{result}</b></p>}
 </section>
}
