import React,{useEffect,useState} from 'react';
import {FileSpreadsheet,Plus} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,ErrorText,Busy,L,Note,Reload,Section,stamp} from './workbench';

/* Photos and sheets that supervisors send on WhatsApp: what came, who sent it, and what it was filed as. */
const KIND:any={bill:'Bill',qr:'Payment QR',wage:'Wage sheet',expense:'Expense sheet'};
const kinds=Object.entries(KIND) as [string,string][];
const phoneText=(v:string)=>v?'+'+v.slice(0,-10)+' '+v.slice(-10,-5)+' '+v.slice(-5):'';

export function WhatsAppInbox({close,changed}:any){
 const [d,err,load]=useLoad<any>('whatsapp-inbox',[]);
 const [tab,T]=useState('messages'),[msg,M]=useState(''),[move,Move]=useState<any>(null),[hand,Hand]=useState(false);
 useEffect(()=>{const timer=setInterval(()=>{if(!document.hidden)void load()},8000);return()=>clearInterval(timer)},[]);
 const done=async(text:string)=>{M(text);await load();changed&&changed()};
 const missing=d?.people.filter((p:any)=>!p.whatsapp).length||0;
 return <Modal title="WhatsApp" sub="Supervisors send a photo to the company WhatsApp number. FieldLedger reads it and files it under their name. Supervisor links keep working beside this." onClose={close} wide>
  <div className="pad">
   <ErrorText e={err}/>
   {d&&<>
    {d.attendance&&!d.attendance.problem?<Note kind="good"><b>Reading from attendance.</b> Photos from linked numbers appear here within about a minute.{d.last?` Last one ${stamp(d.last)}.`:''}</Note>:d.connected&&d.address?<Note kind="good"><b>Set up.</b> {d.last?`Last WhatsApp message received ${stamp(d.last)}.`:'No WhatsApp message has come yet. Send one photo from a linked number to check.'}</Note>
     :<Note kind="warn"><b>Not connected yet.</b> Photos do not come by themselves until the company WhatsApp number is connected. You can still add a photo saved from WhatsApp by hand, and it is filed the same way.</Note>}
    <div className="row gap wrap"><div className="row gap wrap" role="tablist">{[['messages','Messages'],['numbers','Supervisor numbers'+(missing?` · ${missing} not linked`:'')],...(d.can_set?[['setup','Connection']]:[])].map(([k,text])=>
     <button key={k} role="tab" aria-selected={tab===k} className={tab===k?'primary small':'soft small'} onClick={()=>T(k)}>{text}</button>)}</div><Reload load={load}/></div>
    {msg&&<p role="status" className="wb-note">{msg}</p>}
    {d.unknown.length>0&&tab!=='setup'&&<Unknown rows={d.unknown} people={d.people} done={done}/>}
    {tab==='messages'&&<Section title="Messages" sub="Newest first. If a photo was read as the wrong thing, press Change." actions={<button className="soft" onClick={()=>Hand(!hand)}><Plus size={15}/>Add a photo by hand</button>}>
     {hand&&<ByHand people={d.people.filter((p:any)=>p.whatsapp&&!p.off)} done={async(t:string)=>{Hand(false);await done(t)}}/>}
     <DataTable rows={d.jobs} empty="Nothing has come on WhatsApp yet." cols={[
      {key:'photo',label:'Photo',render:(j:any)=>!j.has_file?<span className="muted">—</span>:j.name.endsWith('.xlsx')?<a href={`/api/whatsapp-inbox/${j.id}/file`}><FileSpreadsheet size={22}/> Excel</a>
        :<a href={`/api/whatsapp-inbox/${j.id}/file`} target="_blank" rel="noopener">{j.name.endsWith('.pdf')?'PDF':<img className="wa-thumb" src={`/api/whatsapp-inbox/${j.id}/file`} alt={'Photo from '+j.who} loading="lazy"/>}</a>},
      {key:'who',label:'Supervisor',render:(j:any)=><>{j.who}<small>{j.code}{j.ulb?' · '+j.ulb:''}</small></>},
      {key:'received',label:'Received',render:(j:any)=><>{stamp(j.received)}<small>{j.source==='By hand'?'Added by hand':'From WhatsApp'}</small></>},
      {key:'kind',label:'Read as',render:(j:any)=>['Waiting','Reading'].includes(j.state)?<span className="pill grey">Reading…</span>:j.state==='Check'?<span className="pill bad">Needs Accounts</span>:<b>{KIND[j.kind]||'—'}</b>},
      {key:'result',label:'What happened',render:(j:any)=><>{j.result||'—'}{j.reply&&<details className="wa-reply"><summary>{j.replied==='Sent'?'Reply sent':j.replied==='Not sent'?'Reply could not be sent':j.source==='By hand'?'Reply they would get':'Reply not sent, replies are off'}</summary><span style={{whiteSpace:'pre-line'}}>{j.reply}</span></details>}</>},
      {key:'go',label:'',render:(j:any)=>j.can_move?<button className="soft small" onClick={()=>Move(j)}>Change</button>:null}]}/>
    </Section>}
    {tab==='numbers'&&<Numbers people={d.people} done={done}/>}
    {tab==='setup'&&<><FromAttendance d={d} done={done}/><Setup d={d} done={done}/></>}
   </>}
   {move&&<MoveForm job={move} close={()=>Move(null)} done={async(t:string)=>{Move(null);await done(t)}}/>}
  </div>
 </Modal>;
}

function Unknown({rows,people,done}:any){
 const [to,To]=useState<any>({});
 return <Section title="Numbers not linked yet" sub="Someone wrote from these numbers. Choose who it is, then ask them to send the photo again.">
  {rows.map((r:any)=><div className="row gap wrap wa-line" key={r.phone}><span><b>{phoneText(r.phone)}</b> {r.name}<br/><small className="muted">{r.messages} message{r.messages===1?'':'s'} · last {stamp(r.last)}</small></span>
   <select aria-label={'Supervisor for '+phoneText(r.phone)} value={to[r.phone]||''} onChange={e=>To({...to,[r.phone]:e.target.value})}><option value="">Choose supervisor…</option>{people.map((p:any)=><option key={p.id} value={p.id}>{p.name} · {p.code}</option>)}</select>
   <Busy cls="soft small" label="Link number" disabled={!to[r.phone]} confirm="Are you sure this number belongs to this supervisor?" run={async()=>{await api('supervisor-links/interakt/'+to[r.phone],{phone:r.phone});await done('Number linked. Ask them to send the photo again.')}}/></div>)}
 </Section>;
}

function Numbers({people,done}:any){
 const [edit,E]=useState<any>({});
 return <Section title="Supervisor numbers" sub="Photos are accepted only from these numbers. Each number belongs to one supervisor.">
  <DataTable rows={people} cols={[{key:'name',label:'Supervisor',render:(p:any)=><>{p.name}<small>{p.code}{p.ulb?' · '+p.ulb:''}</small></>},
   {key:'whatsapp',label:'WhatsApp number',render:(p:any)=>p.whatsapp&&edit[p.id]===undefined?<b>{phoneText(p.whatsapp)}</b>:<input type="tel" aria-label={'WhatsApp number of '+p.name} placeholder="10-digit number" value={edit[p.id]??p.phone??''} onChange={e=>E({...edit,[p.id]:e.target.value})}/>},
   {key:'go',label:'',render:(p:any)=>p.off?<span className="muted small">Turned off in Supervisor links</span>:p.whatsapp&&edit[p.id]===undefined?<span className="row gap"><button className="soft small" onClick={()=>E({...edit,[p.id]:p.whatsapp})}>Change</button>
      <Busy cls="textbtn small" label="Remove" confirm={`Stop accepting WhatsApp photos from ${p.name}?`} run={async()=>{await api('supervisor-links/interakt/'+p.id,{phone:''});await done('Number removed for '+p.name+'.')}}/></span>
    :<Busy cls="primary small" label="Link number" disabled={!String(edit[p.id]??p.phone??'').trim()} run={async()=>{await api('supervisor-links/interakt/'+p.id,{phone:String(edit[p.id]??p.phone).trim()});const next={...edit};delete next[p.id];E(next);await done('WhatsApp number linked for '+p.name+'.')}}/>}]}
   empty="No field supervisors yet. Add them under “PCs and field supervisors”."/>
 </Section>;
}

function ByHand({people,done}:any){
 const [who,W]=useState(''),[kind,K]=useState(''),[file,F]=useState<File|null>(null);
 return <div className="wb-note">{!people.length?<p>Link a supervisor's number first, under Supervisor numbers.</p>:<div className="row gap wrap">
  <L label="Who sent it"><select value={who} onChange={e=>W(e.target.value)}><option value="">Choose…</option>{people.map((p:any)=><option key={p.id} value={p.id}>{p.name} · {p.code}</option>)}</select></L>
  <L label="Photo, PDF or Excel"><input type="file" accept=".jpg,.jpeg,.png,.webp,.pdf,.xlsx" onChange={e=>F(e.target.files?.[0]||null)}/></L>
  <L label="What is it"><select value={kind} onChange={e=>K(e.target.value)}><option value="">Let FieldLedger decide</option>{kinds.map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></L>
  <Busy label="Add" disabled={!who||!file} run={async()=>{const f=new FormData();f.set('file',file!);f.set('caption',kind);const r=await api('supervisor-links/import/'+who,f);await done(r.result)}}/></div>}</div>;
}

function MoveForm({job,close,done}:any){
 const [kind,K]=useState(''),[start,S]=useState(''),[end,E]=useState('');
 const sheet=kind==='wage'||kind==='expense';
 return <Modal title={'What is this photo?'} sub={`Sent by ${job.who}. It is ${KIND[job.kind]&&job.state!=='Check'?'filed as '+KIND[job.kind].toLowerCase():'not filed yet'}.`} onClose={close}><div className="pad">
  {!/\.(pdf|xlsx)$/.test(job.name)&&<img className="wa-big" src={`/api/whatsapp-inbox/${job.id}/file`} alt={'Photo from '+job.who}/>}
  <div className="row gap wrap">{kinds.filter(([k])=>job.state==='Check'||k!==job.kind).map(([k,v])=><button key={k} className={kind===k?'primary':'soft'} aria-pressed={kind===k} onClick={()=>K(k)}>{v}</button>)}</div>
  {sheet&&<div className="row gap wrap"><L label="Sheet from"><input type="date" value={start} onChange={e=>S(e.target.value)}/></L><L label="Sheet to"><input type="date" value={end} min={start} onChange={e=>E(e.target.value)}/></L><p className="muted small">Enter the first and last date written on the sheet. Leave both empty only if the dates are easy to read.</p></div>}
  <Busy label="Save" disabled={!kind||!!start!==!!end} run={async()=>{const r=await api(`whatsapp-inbox/${job.id}/move`,{kind,...(sheet?{start,end}:{})});await done(r.result)}}/>
 </div></Modal>;
}

/* Interakt keeps sending to the attendance app; FieldLedger looks at that app's photo list and takes the linked supervisors' photos. */
function FromAttendance({d,done}:any){
 const [address,A]=useState('https://'),[login,N]=useState(''),[password,P]=useState('');
 const a=d.attendance;
 return <Section title="Read photos from the attendance website" sub="Use this when Interakt sends every message to attendance and must stay that way. FieldLedger looks once a minute and takes only photos from numbers linked here. Nothing changes in Interakt or attendance.">
  {a&&<Note kind={a.problem?'warn':'good'}>{a.problem?<b>{a.problem}</b>:<><b>On.</b> Signed in as {a.login}. {a.looked?`Last looked ${stamp(a.looked)}.`:''} Photos taken: {a.found}.{a.seen&&<><br/>Photos the attendance website lists today from linked numbers: <b>{a.seen.listed}</b>{a.seen.last?`, last one received ${stamp(a.seen.last)}`:''}.{a.seen.anyone&&<><br/>Newest photo there from anyone: <b>{stamp(a.seen.anyone)}</b>.</>}</>}</>}</Note>}
  {!!a?.seen?.registered.length&&<Note kind="warn"><b>Bills can be lost.</b> The number ending {a.seen.registered.join(', ')} is registered for attendance. The attendance website may keep only one photo a day from it.</Note>}
  <div className="row gap wrap"><L label="Attendance website"><input type="url" value={address} onChange={e=>A(e.target.value)}/></L>
   <L label="Attendance login name"><input autoComplete="off" value={login} onChange={e=>N(e.target.value)}/></L>
   <L label="Attendance password"><input type="password" autoComplete="new-password" value={password} onChange={e=>P(e.target.value)}/></L>
   <Busy label={a?'Sign in again':'Start reading'} disabled={address.length<12||!login.trim()||!password} run={async()=>{const r=await api('whatsapp-inbox/attendance',{address,login,password});P('');await done(r.problem||`Signed in. ${r.found} photo${r.found===1?'':'s'} taken from today.`)}}/>
   {a&&<Busy cls="textbtn small" label="Stop reading" run={async()=>{await api('whatsapp-inbox/attendance',{stop:true});await done('Stopped reading from attendance.')}}/>}</div>
  <p className="muted small">The password is used once and is not saved. Only photos come this way, not Excel files. The supervisor's number must not be registered for attendance.</p>
 </Section>;
}

function Setup({d,done}:any){
 const [secret,S]=useState(''),[key,K]=useState(''),[other,O]=useState('');
 const p=d.passing;
 const ready=d.address?.startsWith('https://');
 return <Section title="Connect the company WhatsApp number" sub="Done once, with your Interakt account. A number only for bills and sheets is best. If the attendance app uses the same number, fill in step 1 first.">
  <ol className="wa-steps">
   <li><b>Same number as another app?</b> {p?<>On. Messages from numbers that are not linked here go to <code>{p.url}</code>. Passed on: {p.passed}{p.last?`, last ${stamp(p.last)}`:''}.</>:'If Interakt already has a webhook address, for example for attendance, copy it here before you change anything in Interakt. Messages from people who are not linked here will still reach that app. This computer must stay on.'}
    {p?.failed>0&&<Note kind="warn"><b>{p.failed} message{p.failed===1?' was':'s were'} not passed on.</b> Last: {p.problem}</Note>}
    <div className="row gap wrap"><L label="Address now in Interakt"><input type="url" value={other} onChange={e=>O(e.target.value)} placeholder={p?'Saved. Type to replace':'https://…'}/></L>
    <Busy label="Save address" disabled={!other.trim()} run={async()=>{await api('whatsapp-inbox/pass-on',{address:other});O('');await done('Saved. Messages from other numbers will be passed on.')}}/>{p&&<Busy cls="textbtn small" label="Stop passing on" confirm="Messages from numbers that are not linked here will no longer reach the other app. Continue?" run={async()=>{await api('whatsapp-inbox/pass-on',{address:''});await done('Stopped passing on.')}}/>}</div></li>
   <li><b>Web address.</b> {ready?<>In Interakt, open Developer Settings and put this as the webhook address: <code>{d.address}/interakt</code></>:'Run “Start supervisor links” in the FieldLedger folder first. The address to use will then show here.'}</li>
   <li><b>Secret key.</b> Type the same secret key in Interakt and here. It proves that a message really came from Interakt.
    <div className="row gap wrap"><L label="Interakt secret key"><input type="password" autoComplete="new-password" value={secret} onChange={e=>S(e.target.value)} placeholder={d.connected?'Saved. Type to replace':'At least 8 characters'}/></L>
    <Busy label="Save secret key" disabled={secret.trim().length<8} run={async()=>{await api('supervisor-links/webhook/secret',{secret});S('');await done('Secret key saved on this computer.')}}/></div></li>
   <li><b>Replies (optional).</b> {d.replies?'On. Each supervisor gets a short reply in Hindi and English when a photo arrives.':'Off. Add the API key from Interakt to send “Bill received” in Hindi and English after each photo.'}
    <div className="row gap wrap"><L label="Interakt API key"><input type="password" autoComplete="new-password" value={key} onChange={e=>K(e.target.value)} placeholder={d.replies?'Saved. Type to replace':'Copy from Interakt'}/></L>
    <Busy label="Turn on replies" disabled={!key.trim()} run={async()=>{await api('whatsapp-inbox/reply-key',{key});K('');await done('Replies are on.')}}/>{d.replies&&<Busy cls="textbtn small" label="Turn off replies" run={async()=>{await api('whatsapp-inbox/reply-key',{key:''});await done('Replies are off.')}}/>}</div></li>
   <li><b>Numbers.</b> Link each supervisor's number under Supervisor numbers, then send one photo to check.</li>
  </ol>
 </Section>;
}
