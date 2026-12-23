/* The field supervisor's phone page, opened from their private link. No login: the link is the key.
   Expense sheet, wage sheet, bill photos, payment QR and paper sheets; each goes to Accounts to verify. */
import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ArrowLeft,Banknote,Bike,Bus,Camera,Check,ChevronRight,CloudOff,Coffee,Copy,CupSoda,Files,FileText,Fuel,Hotel,ImagePlus,Languages,Package,Pencil,Plus,QrCode,ReceiptText,Trash2,Volume2,TrainFront,Utensils,UsersRound,X,Home as HomeIcon,ReceiptIndianRupee} from 'lucide-react';
import {WORDS} from './field-words';

const token=location.pathname.split('/')[2]||'';
const base='/f/'+token+'/api/';
class LinkOff extends Error{}
class NoNet extends Error{}
async function api(path:string,data?:any,keepalive=false){
 const options:any={keepalive};
 if(data!==undefined){options.method='POST';if(data instanceof FormData)options.body=data;else{options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(data)}}
 let res:Response;
 try{res=await fetch(base+path,options)}catch{throw new NoNet('')}
 const body=await res.json().catch(()=>null);
 if(!body)throw new NoNet('');
 if(body.link==='off')throw new LinkOff(body.detail);
 if(!res.ok)throw Error(typeof body.detail==='string'?body.detail:'Please try again.');
 return body;
}
const store={get:(k:string)=>{try{return localStorage.getItem(k)}catch{return null}},set:(k:string,v:string|null)=>{try{v===null?localStorage.removeItem(k):localStorage.setItem(k,v)}catch{/* private browsing */}}};
let lang=store.get('fl-lang')==='hi'?1:0;
/* Reads the words aloud with the phone's own voice, for people who do not read easily. */
const speak=(text:string)=>{const s=window.speechSynthesis;if(!s)return;s.cancel();const u=new SpeechSynthesisUtterance(text);u.lang=lang?'hi-IN':'en-IN';u.rate=.9;s.speak(u)};
const easy=()=>store.get('fl-view')!=='type';
const t=(key:string)=>WORDS[key]?.[lang]??key;
const say=(e:any)=>e instanceof NoNet?t(navigator.onLine?'server':'offline'):e.message;
const uid=()=>Math.random().toString(36).slice(2)+Date.now().toString(36);
const rs=(v:any)=>'₹'+Number(v||0).toLocaleString('en-IN',{maximumFractionDigits:2});
const at=(d:string)=>new Date(d+'T12:00:00');
const iso=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
const locale=()=>lang?'hi-IN':'en-IN';
const week=(d:string)=>at(d).toLocaleDateString(locale(),{weekday:'short'});
const dm=(d:string)=>at(d).toLocaleDateString(locale(),{day:'numeric',month:'short'});
const span=(a:string,b:string)=>a===b?dm(a):a.slice(0,7)===b.slice(0,7)?Number(a.slice(8))+' – '+dm(b):dm(a)+' – '+dm(b);
const daysOf=(a:string,b:string)=>{const out:string[]=[],d=at(a);while(iso(d)<=b&&out.length<40){out.push(iso(d));d.setDate(d.getDate()+1)}return out};
const digits=(v:string)=>v.replace(/\D/g,'').slice(0,5);
const money=(v:string)=>{const [a,...b]=v.replace(/[^\d.]/g,'').split('.');return a.slice(0,6)+(b.length?'.'+b.join('').slice(0,2):'')};
const TYPES=['h','s','l','d'];
const dayPlates=(v:any)=>!v?0:TYPES.some(k=>v[k])?TYPES.reduce((n,k)=>n+Number(v[k]||0),0):Number(v.t||0);
const teamPlates=(x:any)=>Object.values(x.days||{}).reduce((n:number,v:any)=>n+dayPlates(v),0) as number;
const sumEntries=(list:any[])=>list.reduce((n,x)=>n+Math.round(Number(x.amount||0)*100),0)/100;

/* A phone photo is 4 to 8 MB. Reading size is enough and goes quickly on a weak signal. */
async function shrink(file:File):Promise<File>{
 if(!file.type.startsWith('image/')||file.size<600_000)return file;
 try{
  const img=await createImageBitmap(file,{imageOrientation:'from-image'} as any);
  const k=Math.min(1,2000/Math.max(img.width,img.height));
  const canvas=document.createElement('canvas');canvas.width=Math.round(img.width*k);canvas.height=Math.round(img.height*k);
  canvas.getContext('2d')!.drawImage(img,0,0,canvas.width,canvas.height);
  const blob:Blob|null=await new Promise(done=>canvas.toBlob(done,'image/jpeg',.85));
  return blob&&blob.size<file.size?new File([blob],file.name.replace(/\.\w+$/,'')+'.jpg',{type:'image/jpeg'}):file;
 }catch{return file}
}

function Pick({label,icon:Icon=Camera,camera=false,multiple=false,accept='image/jpeg,image/png,image/webp',onFiles,busy=false,kind='line'}:any){
 return <label className={'btn '+kind+(busy?' busy':'')}><Icon size={20}/>{busy?t('up_wait'):label}
  <input type="file" accept={accept} multiple={multiple} disabled={busy} {...(camera?{capture:'environment'}:{})} onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';if(files.length)onFiles(files)}}/></label>;
}
const Warn=({children}:any)=>children?<p className="warn" role="alert">{children}</p>:null;
const Seg=({value,set,options,label}:any)=><div className="seg" role="group" aria-label={label}>{options.map(([v,text]:any)=><button type="button" key={v} aria-pressed={value===v} onClick={()=>set(v)}>{text}</button>)}</div>;
const go=(to:string)=>{location.hash=to};
const replace=(to:string)=>{history.replaceState(null,'','#'+to);dispatchEvent(new HashChangeEvent('hashchange'))};

function Screen({title,sub,children,foot,right}:any){
 return <div className={'screen'+(foot?' hasfoot':'')}><header className="bar"><button className="round" aria-label={t('back')} onClick={()=>history.length>1?history.back():go('/')}><ArrowLeft/></button><div><h1>{title}</h1>{sub&&<p>{sub}</p>}</div>{right}</header>
  <main>{children}</main>{foot&&<footer className="foot">{foot}</footer>}</div>;
}

/* ---------------- First screen ---------------- */
const TONE:any={draft:'amber',changing:'amber',returned:'red',received:'blue',checking:'blue',approved:'green',part:'green',paid:'green',rejected:'red'};
function FormRow({f,fill=false}:any){
 const open=f.source==='form';
 const what=open?(f.kind==='expense'?rs(f.total)+' · '+f.count+' '+t(f.count===1?'entry1':'entries'):f.total+' '+t('plates')+(f.ulb?' · '+f.ulb:'')):f.file;
 const inner=<><span className={'tile '+f.kind}>{f.kind==='expense'?<ReceiptText size={20}/>:<UsersRound size={20}/>}</span>
  <span className="grow"><b>{t(f.kind)}</b><small>{span(f.period_start,f.period_end)} · {what}</small>
   <span className={'pill '+TONE[f.state.key]}>{t('s_'+f.state.key)}</span>
   {f.state.approved!==undefined&&<small>{t('approved_amt')} {rs(f.state.approved)}{Number(f.state.paid)>0&&<> · {t('paid_amt')} {rs(f.state.paid)}</>}</small>}
   {f.state.note&&<em>{f.state.note}</em>}</span>{open&&<ChevronRight size={20} className="dim"/>}</>;
 return open?<button className="item" onClick={()=>go('/form/'+f.id+(fill?'/fill':''))}>{inner}</button>:<div className="item">{inner}</div>;
}
function Late({x,reload}:any){
 const [busy,B]=useState(false),[err,E]=useState(''),[ok,O]=useState(false);
 const send=async(files:File[])=>{B(true);E('');try{const d=new FormData();d.set('file',await shrink(files[0]));d.set('line',String(x.id));await api('bills',d);O(true);setTimeout(reload,1200)}catch(e){E(say(e))}finally{B(false)}};
 return <div className="item"><span className="grow"><b>{x.category} · {rs(x.amount)}</b><small>{week(x.date)} {dm(x.date)}{x.description?' · '+x.description:''}</small><Warn>{err}</Warn></span>{ok?<span className="pill green">{t('late_ok')}</span>:<Pick label={t('bill')} busy={busy} onFiles={send} kind="line small"/>}</div>;
}
function Home({h,reload,flip}:any){
 const [busy,B]=useState(false),[err,E]=useState(''),[view,V]=useState('work'),[kind,K]=useState('all');
 const tiles:[string,any,string][]=[['bills',Camera,'/bills'],['qr',QrCode,'/qr'],['paper',Files,'/paper']];
 const open=h.forms.filter((f:any)=>['draft','changing','returned'].includes(f.state.key));
 const sent=h.forms.filter((f:any)=>!open.includes(f));
 const current=h.forms.find((f:any)=>f.kind==='expense'&&f.source==='form'&&f.period_start<=h.today&&f.period_end>=h.today);
 const quick=async()=>{
  B(true);E('');
  try{
   const [period_start,period_end]=h.periods[0];
   const sheet=current||await api('forms',{kind:'expense',period_start,period_end});
   const path='/form/'+sheet.id;
   if(current&&!['draft','changing'].includes(current.state.key)){go(path);return}
   history.pushState(null,'','#'+path);
   go(path+'/entry/today');
  }catch(e){E(say(e))}finally{B(false)}
 };
 const needsReview=current&&!['draft','changing'].includes(current.state.key);
 const list=(items:any[])=>items.length?<div className="list">{items.map(f=><FormRow key={f.id} f={f}/>)}</div>:<p className="hint">{t('nothing')}</p>;
 return <div className="screen home">
  <header className="hero"><div><small>{t('hello')} · {dm(h.today)}</small><h1>{h.name}</h1><p>{[h.code,h.ulb,h.pc&&'PC '+h.pc].filter(Boolean).join(' · ')}</p></div>
   <button className="langbtn" onClick={()=>flip()}><Languages size={17}/>{lang?'English':'हिंदी'}</button></header>
  <main>
   <div className="phoneTabs">{['work','follow','history'].map((v,i)=>
    <button key={v} aria-pressed={view===v} onClick={()=>{V(v);if(i)reload()}}>{t(v)}{i===1&&open.length+h.late.length>0&&<b>{open.length+h.late.length}</b>}</button>)}</div>
   {view==='work'&&<>
    <button className="btn line toEasy" onClick={()=>{store.set('fl-view',null);flip(true)}}><Camera size={20}/>{t('ez_photo')}</button>
    <button className="todayAction" disabled={busy} onClick={quick}>
     <span>{needsReview?<ReceiptText/>:<Plus/>}</span>
     <div><b>{t(needsReview?'open_today':'add_today')}</b><small>{t('expense')} · {current?span(current.period_start,current.period_end):span(...h.periods[0] as [string,string])}</small></div>
     <ChevronRight size={21}/>
    </button>
    <Warn>{err}</Warn>
    <div className="two">{(['expense','wage'] as const).map(k=><button key={k} className={'big '+k} onClick={()=>go('/new/'+k)}>{k==='expense'?<ReceiptIndianRupee size={26}/>:<UsersRound size={26}/>}<b>{t(k)}</b><small>{t(k+'_sub')}</small></button>)}</div>
    <div className="three">{tiles.map(([k,Icon,to])=><button key={k} className="mini" onClick={()=>go(to)}><Icon size={24}/><b>{t(k)}</b><small>{t(k+'_sub')}</small></button>)}</div>
    <Recent h={h}/>
    {open.length>0&&<section><h2>{t('unfinished')}</h2>{list(open.slice(0,2))}</section>}
    {(open.length>2||h.late.length>0)&&<button className="btn line mt" onClick={()=>V('follow')}>{t('follow')} · {open.length+h.late.length}<ChevronRight/></button>}
   </>}
   {view==='follow'&&<>
    {h.late.length>0&&<section><h2>{t('late')}</h2><p className="hint">{t('late_sub')}</p><div className="list">{h.late.map((x:any)=><Late key={x.id} x={x} reload={reload}/>)}</div></section>}
    <section><h2>{t('unfinished')}</h2>{open.length?list(open):<p className="hint">{t('no_drafts')}</p>}</section>
   </>}
   {view==='history'&&<section><h2>{t('sent')}</h2>
    <div className="chips">{['all','expense','wage'].map(k=><button key={k} aria-pressed={kind===k} onClick={()=>K(k)}>{t(k)}</button>)}</div>
    {list(sent.filter((f:any)=>kind==='all'||kind===f.kind))}
   </section>}
   <p className="hint center">{t('private')}</p>
  </main></div>
}

/* ---------------- Easy screen: one big button for each thing, then a photo, then Send ---------------- */
type Snap={kind:string,file:File,key:string};
let snap:Snap|null=null;
const EASY:[string,any][]=[['bill',ReceiptText],['qr',QrCode],['wage',UsersRound],['expense',ReceiptIndianRupee]];
const hold=(kind:string)=>(files:File[])=>{snap={kind,file:files[0],key:uid()};go('/snap/'+snap.key)};
const Listen=({text}:{text:string})=>'speechSynthesis' in window?<button type="button" className="listen" aria-label={t('ez_listen')+': '+text} onClick={()=>speak(text)}><Volume2 size={24}/></button>:null;
function Language({choose}:any){
 return <div className="screen success easyLang"><Languages size={54}/><button className="btn main" lang="hi" onClick={()=>choose(1)}>हिंदी</button><button className="btn line" onClick={()=>choose(0)}>English</button></div>;
}
function Easy({h,reload,flip}:any){
 const back=h.forms.filter((f:any)=>['draft','changing','returned'].includes(f.state.key)),sent=h.forms.filter((f:any)=>!back.includes(f)).slice(0,3);
 return <div className="screen home easy">
  <header className="hero"><div><h1>{h.name}</h1><p>{h.ulb}</p></div><button className="langbtn" onClick={()=>flip()}><Languages size={17}/>{lang?'English':'हिंदी'}</button></header>
  <main>
   <div className="easyAsk"><h2>{t('ez_ask')}</h2><Listen text={t('ez_ask')+' '+EASY.map(([k])=>t('ez_'+k)).join(', ')}/></div>
   <div className="easyCards">{EASY.map(([k,Icon])=><section key={k} className={'easyCard '+k}>
    <label className="easyShoot"><span className="easyIcon"><Icon size={40}/><i><Camera size={17}/></i></span><b>{t('ez_'+k)}</b><small>{t('ez_'+k+'_sub')}</small>
     <input type="file" accept="image/*" capture="environment" aria-label={t('ez_'+k)+': '+t('camera')} onChange={e=>{const f=Array.from(e.target.files||[]);e.target.value='';if(f.length)hold(k)(f)}}/></label>
    <div className="easyFoot"><Listen text={t('ez_'+k)+'. '+t('ez_'+k+'_sub')}/><Pick label={t('ez_gallery')} icon={ImagePlus} accept="image/jpeg,image/png,image/webp" onFiles={hold(k)} kind="line small"/></div></section>)}</div>
   <h2 className="easyOr">{t('ez_or')}</h2>
   <div className="two">{(['wage','expense'] as const).map(k=><button key={k} className={'fillCard '+k} onClick={()=>go('/fill/'+k)}>{k==='wage'?<UsersRound size={26}/>:<ReceiptIndianRupee size={26}/>}<b>{t(k)}</b><small>{t('fill_'+k+'_sub')}</small><span className="fillDemo" aria-hidden="true"><i/><u>{k==='wage'?'25':'₹ 40'}</u><i/><u>{k==='wage'?'30':'₹ 90'}</u></span></button>)}</div>
   {h.late.length>0&&<section><h2>{t('late')}</h2><div className="list">{h.late.map((x:any)=><Late key={x.id} x={x} reload={reload}/>)}</div></section>}
   {back.length>0&&<section><h2>{t('unfinished')}</h2><div className="list">{back.slice(0,3).map((f:any)=><FormRow key={f.id} f={f} fill/>)}</div></section>}
   {sent.length+h.bills.length+h.qrs.length>0&&<section><h2>{t('ez_mine')}</h2><div className="list">{sent.map((f:any)=><FormRow key={f.id} f={f}/>)}
    {h.bills.slice(0,3).map((b:any)=><div className="item" key={'b'+b.id}><span className="tile expense"><ReceiptText size={20}/></span><span className="grow"><b>{t('ez_bill')}{b.amount?' · '+rs(b.amount):''}</b><span className={'pill '+(b.tab==='processed'?'green':'blue')}>{t(b.tab==='processed'?'processed':'s_received')}</span></span></div>)}
    {h.qrs.slice(0,3).map((q:any)=><div className="item" key={'q'+q.id}><span className="tile expense"><QrCode size={20}/></span><span className="grow"><b>{t('ez_qr')}{q.merchant?' · '+q.merchant:''}</b><span className={'pill '+(q.status==='confirmed'?'green':q.status==='dismissed'?'red':'blue')}>{t(q.status==='pending'?'s_received':q.status==='confirmed'?'s_paid':'dismissed')}</span></span></div>)}</div></section>}
   <button className="btn plain mt" onClick={()=>{store.set('fl-view','type');flip(true)}}>{t('ez_type')}<ChevronRight size={18}/></button>
   <p className="hint center">{t('private')}</p>
  </main></div>;
}
function CheckPhoto({h}:any){
 const [x,X]=useState<Snap|null>(snap),[url,U]=useState(''),[busy,B]=useState(false),[err,E]=useState(''),[done,D]=useState('');
 const sheet=x?.kind==='wage'||x?.kind==='expense',choices=(x?.kind==='wage'?h.weeks:h.periods).slice(0,2);
 // A sheet is usually sent just after its dates end, so in the first days the earlier dates are chosen.
 const days=(a:string,b:string)=>Math.round((at(b).getTime()-at(a).getTime())/864e5);
 const [amount,Amount]=useState('');
 const [pick,P]=useState(days(choices[0][0],h.today)<3?1:0),[ulb,Ulb]=useState(h.ulb||h.my_ulbs[0]||'');
 useEffect(()=>{if(!x){replace('/');return}const u=URL.createObjectURL(x.file);U(u);return()=>URL.revokeObjectURL(u)},[x]);
 if(!x)return null;
 const leave=()=>{snap=null;replace('/')};
 const send=async()=>{
  B(true);E('');
  try{
   const d=new FormData();d.set('file',await shrink(x.file));let r:any;
   if(x.kind==='bill')r=await api('bills',d);
   else if(x.kind==='qr'){d.set('date',h.today);d.set('key',x.key);d.set('amount',amount);r=await api('qr',d)}
   else{d.set('kind',x.kind);d.set('period_start',choices[pick][0]);d.set('period_end',choices[pick][1]);d.set('ulb',ulb);r=await api('paper',d)}
   const text=t(r.duplicate?'ez_dup':'ez_sent');D(text);speak(text);
  }catch(e){E(e instanceof NoNet?t('ez_keep'):say(e));if(e instanceof NoNet)speak(t('ez_keep'))}finally{B(false)}
 };
 if(done)return <div className="screen success"><span className="tick"><Check size={52}/></span><h1>{done}</h1><p className="lead">{t('ez_'+x.kind)}</p><p className="hint">{t('ez_sent_sub')}</p>
  <Pick label={t('another')} camera kind="main" accept="image/*" onFiles={(f:File[])=>{snap={kind:x.kind,file:f[0],key:uid()};X(snap);D('');Amount('')}}/><button className="btn line" onClick={leave}>{t('home')}</button></div>;
 return <div className="screen hasfoot easyCheck"><header className="bar"><button className="round" aria-label={t('back')} disabled={busy} onClick={leave}><ArrowLeft/></button><div><h1>{t('ez_'+x.kind)}</h1></div></header>
  <main className={x.kind==='bill'?'':'withAsk'}>{url&&<img className="easyPhoto" src={url} alt={t('ez_'+x.kind)}/>}
   <div className="easyAsk"><h2>{t('ez_clear')}</h2><Listen text={t('ez_clear')+' '+t('ez_send')+', '+t('ez_again')}/></div>
   {x.kind==='qr'&&<label className="f">{t('ez_much')}<span className="rupee"><i>₹</i><input inputMode="decimal" placeholder="0" value={amount} onChange={e=>Amount(money(e.target.value))}/></span></label>}
   {sheet&&<><h2>{t(x.kind==='wage'?'which_week':'which_period')}</h2><div className="choices">{choices.map((p:string[],i:number)=><button type="button" key={p[0]} aria-pressed={pick===i} onClick={()=>P(i)}><b>{span(p[0],p[1])}</b><small>{x.kind==='wage'?t(i?'last_week':'this_week'):i?'':t('now_period')}</small></button>)}</div>
    {x.kind==='wage'&&(h.my_ulbs.length!==1||!ulb)&&<><h2>{t('which_ulb')}</h2><Town h={h} value={ulb} set={Ulb}/></>}</>}
  </main>
  <footer className="foot"><Warn>{err}</Warn><div className="easyActs"><button className="btn main easySend" disabled={busy||(x.kind==='wage'&&!ulb.trim())} onClick={send}>{busy?t('ez_wait'):<><Check size={26}/>{t('ez_send')}</>}</button>
   {!busy&&<Pick label={t('ez_again')} camera accept="image/*" onFiles={(f:File[])=>{snap={...x,file:f[0],key:uid()};X(snap);E('')}}/>}</div></footer></div>;
}

/* ---------------- Choosing dates and town ---------------- */
function Dates({kind,h,value,set}:any){
 const ready=kind==='expense'?h.periods:h.weeks;
 const custom=!ready.some((p:any)=>p.join()===value.join());
 const tag=(i:number)=>kind==='expense'?(i?'':t('now_period')):t(i?'last_week':'this_week');
 return <><div className="choices">{ready.map((p:any,i:number)=><button type="button" key={p[0]} aria-pressed={p.join()===value.join()} onClick={()=>set(p)}><b>{span(p[0],p[1])}</b><small>{i<2?tag(i):''}</small></button>)}
   <button type="button" aria-pressed={custom} onClick={()=>set(['',''])}><b>{t('other_dates')}</b><small>{custom&&value[0]&&value[1]?span(value[0],value[1]):''}</small></button></div>
  {custom&&<div className="two gap"><label className="f">{t('from')}<input type="date" max={h.today} value={value[0]} onChange={e=>set([e.target.value,value[1]])}/></label><label className="f">{t('to')}<input type="date" min={value[0]} value={value[1]} onChange={e=>set([value[0],e.target.value])}/></label></div>}</>;
}
let ulbCache:string[]|null=null;
function Town({h,value,set}:any){
 const [all,A]=useState<string[]>(ulbCache||[]),[find,F]=useState(!h.my_ulbs.includes(value));
 useEffect(()=>{if(!ulbCache)api('ulbs').then(r=>{ulbCache=r.items;A(r.items)}).catch(()=>{})},[]);
 const q=value.trim().toLowerCase(),hits=find&&q?all.filter(x=>x.toLowerCase().includes(q)&&x.toLowerCase()!==q).slice(0,6):[];
 return <>{h.my_ulbs.length>0&&<div className="chips">{h.my_ulbs.map((x:string)=><button type="button" key={x} aria-pressed={x===value} onClick={()=>{set(x);F(false)}}>{x}</button>)}</div>}
  <input className="text" aria-label={t('which_ulb')} placeholder={t('ulb_ph')} value={value} autoComplete="off" onChange={e=>{set(e.target.value);F(true)}}/>
  {hits.length>0&&<div className="hits">{hits.map(x=><button type="button" key={x} onClick={()=>{set(x);F(false)}}>{x}</button>)}</div>}</>;
}
function NewForm({kind,h,fill=false}:any){
 const [dates,D]=useState<string[]>(kind==='expense'?h.periods[0]:h.weeks[new Date(h.today+'T12:00').getDay()===1?1:0]);
 const [ulb,U]=useState(h.ulb||h.my_ulbs[0]||''),[copy,C]=useState(true),[err,E]=useState(''),[busy,B]=useState(false);
 const start=async()=>{E('');B(true);try{const r=await api('forms',{kind,period_start:dates[0],period_end:dates[1],ulb,copy});replace('/form/'+r.id+(fill?'/fill':''))}catch(e){E(say(e))}finally{B(false)}};
 return <Screen title={t(kind)} foot={<><Warn>{err}</Warn><button className="btn main" disabled={busy||!dates[0]||!dates[1]||(kind==='wage'&&!ulb.trim())} onClick={start}>{t('start')}<ChevronRight size={20}/></button></>}>
  <h2>{t(kind==='expense'?'which_period':'which_week')}</h2><Dates kind={kind} h={h} value={dates} set={D}/>
  {kind==='wage'&&<><h2>{t('which_ulb')}</h2><Town h={h} value={ulb} set={U}/><label className="check"><input type="checkbox" checked={copy} onChange={e=>C(e.target.checked)}/><Copy size={18}/>{t('copy')}</label></>}
 </Screen>;
}

/* ---------------- A sheet being filled: saved by itself while typing ---------------- */
function useSheet(id:number){
 const key='fl-form-'+token.slice(0,8)+'-'+id;
 const [f,F]=useState<any>(null),[err,E]=useState(''),[save,S]=useState<'ok'|'busy'|'wait'>('ok');
 const [conflict,setConflict]=useState<any>(null);
 const live=useRef<any>({dirty:false,version:0,timer:0,running:null,cache:null});
 const remember=()=>{
  const l=live.current;
  l.cache=JSON.stringify({version:l.version,data:l.f.data,ulb:l.f.ulb});
  store.set(key,l.cache);
 };
 const forget=()=>{
  // A second tab may have written its own pending edit while we waited for the server.
  if(store.get(key)===live.current.cache)store.set(key,null);
 };
 const load=async()=>{
  E('');
  try{
   const x=await api('forms/'+id);
   const l=live.current;
   l.cache=store.get(key);
   const kept=JSON.parse(l.cache||'null');
   l.version=x.version;
   if(kept){
    if(x.editing&&kept.version===x.version){
     x.data=kept.data;x.ulb=kept.ulb;l.dirty=true;
    }else if(JSON.stringify(x.data)===JSON.stringify(kept.data)&&x.ulb===kept.ulb){
     forget();
    }else{
     setConflict({...x,data:kept.data,ulb:kept.ulb,editing:false});
    }
   }
   l.f=x;F(x);
   if(l.dirty)void flush().catch(()=>{});
  }catch(e){E(say(e))}
 };
 const flush=async(last=false):Promise<void>=>{
  const l=live.current;clearTimeout(l.timer);
  while(l.running)await l.running.catch(()=>{});
  if(!l.dirty||!l.f?.editing)return;
  l.dirty=false;S('busy');
  l.running=api('forms/'+id,{version:l.version,data:l.f.data,ulb:l.f.ulb},last);
  try{l.version=(await l.running).version;if(!l.dirty){forget();S('ok');E('')}else remember()}
  catch(e){l.dirty=true;S('wait');E(say(e));if(e instanceof NoNet&&!l.closed)l.timer=setTimeout(()=>void flush().catch(()=>{}),8000);throw e}
  finally{l.running=null}
 };
 const change=(patch:any)=>{
  const l=live.current;l.f={...l.f,...patch,data:{...l.f.data,...(patch.data||{})}};l.dirty=true;F(l.f);S('wait');
  remember();
  clearTimeout(l.timer);l.timer=setTimeout(()=>void flush().catch(()=>{}),900);
 };
 useEffect(()=>{
  void load();
  const hide=()=>{if(document.hidden)void flush(true).catch(()=>{})};
  const online=()=>void flush().catch(()=>{});
  window.addEventListener('online',online);
  document.addEventListener('visibilitychange',hide);
  return ()=>{live.current.closed=true;window.removeEventListener('online',online);document.removeEventListener('visibilitychange',hide);clearTimeout(live.current.timer);void flush(true).catch(()=>{})};
 },[id]);
 const send=async()=>{await flush();await api('forms/'+id+'/send',{version:live.current.version});forget()};
 const addPhoto=async(file:File)=>{const d=new FormData();d.set('form',String(id));d.set('file',await shrink(file));return api('photos',d)};
 return {f,err,save,change,send,load,flush,addPhoto,conflict,discard:()=>{forget();setConflict(null)},current:()=>live.current.f};
}
const Saved=({s}:any)=><span className={'saved '+s} role="status">{s==='ok'?<><Check size={14}/>{t('saved')}</>:s==='busy'?t('saving'):<><CloudOff size={14}/>{t('notsaved')}</>}</span>;

function Sheet({id,sub,arg,h}:any){
 const s=useSheet(id),{f}=s;
 const [sure,Sure]=useState(false),[sent,Sent]=useState(false),[busy,B]=useState(false),[err,E]=useState('');
 if(!f)return <Screen title="…">{s.err?<><Warn>{s.err}</Warn><button className="btn line" onClick={s.load}>{t('retry')}</button></>:<p className="hint">{t('loading')}</p>}</Screen>;
 if(s.conflict){
  const local=s.conflict;
  return <Screen title={t('conflict')} sub={span(f.period_start,f.period_end)}>
   <Warn>{t('conflict_help')}</Warn>
   {[local,f].map((item,i)=><section key={i}>
    <h2>{t(i?'on_server':'on_phone')} · {item.ulb}</h2>
    {item.kind==='expense'?<Entries f={{...item,editing:false}} h={h} id={id}/>:<Teams f={{...item,editing:false}} today={h.today}/>}
    {item.data.note&&<p>{item.data.note}</p>}
   </section>)}
   <button className="btn line" onClick={()=>{if(confirm(t('discard_confirm')))s.discard()}}>{t('discard')}</button>
  </Screen>
 }
 const x=f.kind==='expense';
 const total=x?rs(sumEntries(f.data.entries)):f.data.teams.reduce((n:number,v:any)=>n+teamPlates(v),0)+' '+t('plates');
 const count=x?f.data.entries.length+' '+t(f.data.entries.length===1?'entry1':'entries'):f.data.teams.length+' '+t('teams');
 const title=t(f.kind),under=span(f.period_start,f.period_end)+(f.ulb?' · '+f.ulb:'');
 const send=async()=>{B(true);E('');try{await s.send();Sent(true);Sure(false)}catch(e){E(say(e));Sure(false)}finally{B(false)}};
 if(sent)return <div className="screen success"><span className="tick"><Check size={44}/></span><h1>{t('sent_ok')}</h1><p><b>{title}</b><br/>{under}<br/>{count} · {total}</p><p className="hint">{t('sent_sub')}</p><button className="btn main" onClick={()=>replace('/')}>{t('home')}</button></div>;
 if(x&&f.editing&&sub==='entry'){
  const entry=f.data.entries.find((e:any)=>e.id===arg);
  return <Entry today={arg==='today'} key={arg} f={f} h={h} entry={entry} addPhoto={s.addPhoto} remove={()=>{s.change({data:{entries:s.current().data.entries.filter((e:any)=>e.id!==arg)}});history.back()}}
   commit={(made:any[])=>{const list=s.current().data.entries;s.change({data:{entries:entry?list.flatMap((e:any)=>e.id===arg?made:[e]):[...list,...made]}})}}/>;
 }
 const noBill=x?f.data.entries.filter((e:any)=>!e.photos.length&&e.bill!=='with'&&e.paid!=='company').length:0;
 const filled=x?f.data.entries.filter((e:any)=>String(e.id).startsWith('rec-')).length:0;
 const empty=x?!f.data.entries.length:!f.data.teams.length;
 const idle=x?0:f.data.teams.filter((v:any)=>!teamPlates(v)&&v.names.some(Boolean)).length;
 const simple=sub==='fill'&&f.editing&&!f.data.split;
 const foot=f.editing?<><Warn>{err||(s.save==='wait'?s.err:'')}</Warn>
   {s.save==='wait'&&s.err&&<button className="btn line" onClick={()=>void s.flush().catch(()=>{})}>{t('retry')}</button>}
   <div className="totals"><span>{t('total')}<small>{count}</small></span><b>{total}</b></div>
   <div className={simple&&x?'':'two gap'}>{simple&&x?null:x?<button className="btn main" onClick={()=>go(`/form/${id}/entry/new`)}><Plus size={20}/>{t('add_exp')}</button>:<button className="btn line" onClick={()=>addTeam()}><Plus size={20}/>{t('add_team')}</button>}
    <button className={'btn '+(x&&!simple?'line':'main')} disabled={empty||busy||(!x&&!f.data.teams.some((v:any)=>teamPlates(v)))} onClick={()=>{E('');Sure(true)}}>{t('check_send')}</button></div></>
  :f.can_change?<><Warn>{err}</Warn><button className="btn main" disabled={busy} onClick={async()=>{B(true);E('');try{await api(`forms/${id}/reopen`,{});await s.load()}catch(e){E(say(e))}finally{B(false)}}}>{t('change')}</button></>:<p className="hint center">{t('cant_change')}</p>;
 function addTeam(){const id=uid();s.change({data:{teams:[...s.current().data.teams,{id,names:[''],days:{},note:''}]}});setTimeout(()=>{const el=document.getElementById('n-'+id);el?.scrollIntoView({block:'center'});el?.focus()},60)}
 return <Screen title={title} sub={under} right={f.editing?<Saved s={s.save}/>:<span className={'pill '+TONE[f.state.key]}>{t('s_'+f.state.key)}</span>} foot={foot}>
  {f.note&&<p className="callout"><b>{t('correct')}</b> {f.note}</p>}
  {f.editing&&filled>0&&<p className="callout filled"><b>{filled} {t(filled===1?'entry1':'entries')} {t('filled')}</b> {t('filled_help')}</p>}
  {simple?<Fill f={f} h={h} s={s}/>:x?<>{f.editing&&<Ledger f={f} h={h} change={s.change}/>}{!empty&&<Entries f={f} h={h} id={id}/>}</>:<Teams f={f} today={h.today} change={s.change}/>}
  {(f.editing||f.data.note)&&!empty&&<label className="f mt">{t('note')}<textarea rows={2} maxLength={500} readOnly={!f.editing} value={f.data.note||''} onChange={e=>s.change({data:{note:e.target.value}})}/></label>}
  {simple&&<button className="btn plain mt" onClick={()=>replace('/form/'+id)}>{t('full_sheet')}<ChevronRight size={18}/></button>}
  {f.editing&&!f.sent&&<button className="btn plain danger" onClick={async()=>{if(!confirm(t('del_sure')))return;try{s.current().editing=false;await api(`forms/${id}/delete`,{});store.set('fl-form-'+token.slice(0,8)+'-'+id,null);replace('/')}catch(e){s.current().editing=true;E(say(e))}}}><Trash2 size={17}/>{t('del_sheet')}</button>}
  {sure&&<Dialog close={()=>Sure(false)} title={t('sure')}><div className="summary"><span>{title}<small>{under}</small></span><b>{total}<small>{count}</small></b></div>
   {x&&<div className="payerBreakdown">{['me','company'].map(payer=><div key={payer}><span>{t(payer)}</span><b>{rs(sumEntries(f.data.entries.filter((e:any)=>e.paid===payer)))}</b></div>)}</div>}
   {!x&&idle>0&&<p className="callout amber">{idle} {t(idle===1?'team':'teams')} {t('left_out')}</p>}
   {noBill>0&&<p className="callout amber">{noBill} {t(noBill===1?'entry1':'entries')} {t('nobill_warn')}</p>}
   <p className="hint">{t('sure_sub')}</p><button className="btn main" disabled={busy} onClick={send}>{busy?t('sending'):t('send')}</button><button className="btn plain" onClick={()=>Sure(false)}>{t('back')}</button></Dialog>}
 </Screen>;
}
function Dialog({title,children,close}:any){
 useEffect(()=>{const k=(e:any)=>{if(e.key==='Escape')close()};addEventListener('keydown',k);return()=>removeEventListener('keydown',k)},[]);
 return <div className="veil" onClick={e=>{if(e.target===e.currentTarget)close()}}><section role="dialog" aria-modal="true" aria-label={title} className="sheet"><h2>{title}</h2>{children}</section></div>;
}

/* ---------------- Expense sheet ---------------- */
const COMMON=['Auto','Petrol','Govt / private bus','Train fare','Breakfast','Lunch','Dinner','Water bottle','Xerox','Hotel / Lodge','Room rent','Courier'];
const ICON:any={Auto:Bike,Petrol:Fuel,'Govt / private bus':Bus,'Train fare':TrainFront,Breakfast:Coffee,Lunch:Utensils,Dinner:Utensils,'Water bottle':CupSoda,Xerox:FileText,'Hotel / Lodge':Hotel,'Room rent':HomeIcon,Courier:Package};
const SHORT:any={'Govt / private bus':['Bus','बस'],'Train fare':['Train','ट्रेन'],Auto:['Auto','ऑटो'],Petrol:['Petrol','पेट्रोल'],Xerox:['Xerox','ज़ेरॉक्स'],'Hotel / Lodge':['Hotel','होटल'],'Water bottle':['Water','पानी'],Courier:['Courier','कूरियर'],Lunch:['Lunch','दोपहर खाना'],Dinner:['Dinner','रात का खाना']};
const catName=(h:any,name:string)=>SHORT[name]?.[lang]??(lang?h.categories?.find((c:any)=>c.name===name)?.hindi:'')??name;
const label=(h:any,name:string)=>catName(h,name)||name;
const Thumb=({id,onRemove}:any)=><span className="thumb"><a href={base+'photos/'+id} target="_blank" rel="noreferrer"><img src={base+'photos/'+id} alt={t('bill')} loading="lazy" onError={e=>{(e.target as any).replaceWith(document.createTextNode('PDF'))}}/></a>{onRemove&&<button type="button" aria-label={t('remove')} onClick={onRemove}><X size={15}/></button>}</span>;

function Recent({h}:any){
 const [tab,setTab]=useState('');
 const tabs=['readable','unclear','processed','qr'];
 const items=(key:string)=>key==='qr'?h.qrs:h.bills.filter(b=>b.tab===key);
 if(!h.bills?.length&&!h.qrs?.length)return null;
 return <section><h2>{t('recent')}</h2><div className="history-tabs chips">{tabs.map(k=><button key={k} aria-pressed={tab===k} onClick={()=>setTab(tab===k?'':k)}>{k==='qr'?'QR':t(k)} {items(k).length}</button>)}</div>
 {tab&&<div className="upload-list list">{items(tab).map(x=><div className="item" key={x.id}><span className="grow"><b>{x.name||x.merchant||'QR #'+x.id}</b><small>{[x.date,x.category&&label(h,x.category)].filter(Boolean).join(' · ')}</small></span>{tab==='qr'?t(x.status):x.amount?rs(x.amount):'—'}</div>)}</div>}</section>
}

/* One amount typed for one date and one expense, as used by the grid and by the simple list. */
function putAmount(entries:any[],date:string,category:string,raw:string){
 const list=entries.filter(x=>x.date===date&&x.category===category);
 if(list.length>1)return entries;
 const amount=money(raw),old=list[0];
 const plain=old&&!old.photos.length&&!old.description&&!old.km&&!old.bill&&old.paid==='me';
 if(old)return !amount&&plain?entries.filter(x=>x!==old):entries.map(x=>x===old?{...x,amount}:x);
 return amount?[...entries,{id:uid(),date,category,amount,paid:'me',description:'',photos:[],bill:'',km:''}]:entries;
}
const nextBox=(e:any)=>{if(e.key!=='Enter')return;const all=Array.from(document.querySelectorAll<HTMLInputElement>('.fillRows input.box:not([readonly])'));const n=all[all.indexOf(e.currentTarget)+1];if(n)n.focus();else e.currentTarget.blur()};
/* The simple sheet: choose one day (or one expense, or one team), then type the value beside each name. */
function Fill({f,h,s}:any){
 const x=f.kind==='expense',days=daysOf(f.period_start,f.period_end).filter(d=>d<=h.today);
 const entries=f.data.entries||[],teams=f.data.teams||[];
 const [by,By]=useState('day'),[day,Day]=useState(days.at(-1)||f.period_start),[all,All]=useState(false),[busy,B]=useState(''),[err,E]=useState('');
 const known=(c:string)=>!h.categories||h.categories.some((k:any)=>k.name===c);
 // The order is fixed on opening, so a row never moves while someone is typing in it.
 const [usual]=useState<string[]>(()=>[...new Set<string>([...COMMON.slice(0,9),...entries.map((e:any)=>e.category),...(h.frequent||[]).slice(0,6)])].filter(known));
 const heads=all?[...usual,...(h.categories||[]).map((c:any)=>c.name).filter((c:string)=>!usual.includes(c))]:usual;
 const [cat,Cat]=useState(usual[0]),[team,Team]=useState(teams[0]?.id||'');
 const strip=useRef<HTMLDivElement>(null);
 useEffect(()=>{strip.current?.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest',inline:'center'})},[by]);
 const person=teams.find((v:any)=>v.id===team)||teams[0];
 const teamName=(v:any,n:number)=>v.names.filter(Boolean).join(' & ')||t('team')+' '+(n+1);
 const plates=(id:string,d:string,raw:string)=>s.change({data:{teams:s.current().data.teams.map((v:any)=>v.id===id?{...v,days:{...v.days,[d]:{t:digits(raw)}}}:v)}});
 const attach=async(d:string,c:string,files:File[])=>{const key=d+c;B(key);E('');try{for(const file of files){const p=await s.addPhoto(file);s.change({data:{entries:s.current().data.entries.map((e:any)=>e.date===d&&e.category===c?{...e,bill:'photo',photos:[...new Set([...e.photos,p.id])]}:e)}})}}catch(e){E(say(e))}finally{B('')}};
 const done=(d:string)=>x?entries.some((e:any)=>e.date===d):teams.some((v:any)=>dayPlates(v.days[d])>0);
 const row=(d:string,c:string,head:any,name:string)=>{
  const list=entries.filter((e:any)=>e.date===d&&e.category===c),one=list.length===1?list[0]:null;
  const open=()=>go('/form/'+f.id+'/entry/'+list[0].id);
  return <div className={'fillRow'+(list.length?' has':'')} key={d+c}>{list.length?<button type="button" className="fillName" onClick={open}>{head}</button>:<label className="fillName" htmlFor={'v'+d+c}>{head}</label>}
   {one&&(one.photos.length||one.bill==='with'?<span className="fillBill ok" title={t('bill')}><Check size={20}/></span>:<label className={'fillBill'+(busy===d+c?' busy':'')}><Camera size={20}/><input type="file" accept="image/*" capture="environment" disabled={!!busy} aria-label={t('bill_photo')+': '+name} onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';if(files.length)void attach(d,c,files)}}/></label>)}
   <span className="fillBox"><i>₹</i><input id={'v'+d+c} className="box" aria-label={name} inputMode="decimal" enterKeyHint="next" autoComplete="off" placeholder="–" readOnly={list.length>1} value={list.length>1?sumEntries(list):one?.amount||''} onKeyDown={nextBox} onFocus={e=>e.target.select()} onClick={()=>{if(list.length>1)open()}} onChange={e=>s.change({data:{entries:putAmount(s.current().data.entries,d,c,e.target.value)}})}/></span></div>};
 const box=(v:any,d:string,name:string)=><span className="fillBox"><input id={'v'+d+v.id} className="box" aria-label={name} inputMode="numeric" enterKeyHint="next" autoComplete="off" placeholder="–" value={v.days[d]?dayPlates(v.days[d])||'':''} onKeyDown={nextBox} onFocus={e=>e.target.select()} onChange={e=>plates(v.id,d,e.target.value)}/></span>;
 const dayHead=(d:string)=><><b className="fillDate">{Number(d.slice(8))}</b><span>{week(d)}<small>{dm(d)}</small></span></>;
 const help=t(x?(by==='day'?'fill_day_help':'fill_exp_help'):(by==='day'?'fill_wday_help':'fill_team_help'));
 return <div className="fill">
  <Seg label={help} value={by} set={By} options={[['day',t('by_day')],['item',t(x?'by_exp':'by_team')]]}/>
  <div className="easyAsk"><p>{help}</p><Listen text={help}/></div>
  <Warn>{err}</Warn>
  {by==='day'?<div className="strip" ref={strip}>{days.map(d=><button type="button" key={d} aria-pressed={d===day} aria-label={week(d)+' '+dm(d)} onClick={()=>Day(d)}><small>{week(d)}</small><b>{Number(d.slice(8))}</b><i className={done(d)?'on':''}/></button>)}</div>
  :x?<div className="strip" ref={strip}>{heads.map(c=>{const Icon=ICON[c]||Banknote;return <button type="button" key={c} aria-pressed={c===cat} onClick={()=>Cat(c)}><Icon size={20}/><small>{label(h,c)}</small></button>})}</div>
  :<div className="strip" ref={strip}>{teams.map((v:any,n:number)=><button type="button" key={v.id} aria-pressed={v===person} onClick={()=>Team(v.id)}><b>{teamName(v,n)}</b></button>)}</div>}
  {!x&&!teams.length&&<div className="blank"><UsersRound size={34}/><p>{t('no_team')}</p></div>}
  {(x||teams.length>0)&&<div className="fillRows">
   {x&&by==='day'&&heads.map(c=>{const Icon=ICON[c]||Banknote;return row(day,c,<><Icon size={21}/><span>{label(h,c)}</span></>,label(h,c))})}
   {x&&by==='item'&&days.map(d=>row(d,cat,dayHead(d),label(h,cat)+' '+dm(d)))}
   {!x&&by==='day'&&teams.map((v:any,n:number)=><div className={'fillRow'+(dayPlates(v.days[day])?' has':'')} key={v.id}><span className="fillPeople">{v.names.map((who:string,i:number)=><label key={i}><input id={i?undefined:'n-'+v.id} className="fillPerson" placeholder={t('worker_ph')} aria-label={t('worker')+' '+(n+1)+(i?' / '+(i+1):'')} maxLength={80} value={who} onChange={e=>s.change({data:{teams:s.current().data.teams.map((o:any)=>o.id===v.id?{...o,names:o.names.map((old:string,j:number)=>j===i?e.target.value:old)}:o)}})}/><Pencil size={15}/></label>)}</span>
     {!teamPlates(v)&&<button type="button" className="fillBill" aria-label={t('remove')+': '+teamName(v,n)} onClick={()=>s.change({data:{teams:s.current().data.teams.filter((o:any)=>o.id!==v.id)}})}><X size={18}/></button>}{box(v,day,teamName(v,n))}</div>)}
   {!x&&by==='item'&&person&&days.map(d=><div className={'fillRow'+(dayPlates(person.days[d])?' has':'')} key={d}><label className="fillName" htmlFor={'v'+d+person.id}>{dayHead(d)}</label>{box(person,d,dm(d))}</div>)}
   <div className="fillSum"><span>{by==='day'?dm(day):x?label(h,cat):teamName(person,teams.indexOf(person))}</span><b>{x?rs(sumEntries(entries.filter((e:any)=>by==='day'?e.date===day:e.category===cat))):(by==='day'?teams.reduce((n:number,v:any)=>n+dayPlates(v.days[day]),0):teamPlates(person))+' '+t('plates')}</b></div>
  </div>}
  {x&&<button type="button" className="btn plain" onClick={()=>All(!all)}>{t(all?'less':'more')}</button>}
 </div>;
}

function Ledger({f,h,change}:any){
 const entries=f.data.entries,days=daysOf(f.period_start,f.period_end);
 const [focus,setFocus]=useState<any>(null),[modal,show]=useState<any[]|null>(null),[filter,search]=useState('');
 const [heads]=useState<string[]>(()=>[...new Set<string>([...entries.map(x=>x.category),...(h.frequent||[]),...COMMON,...(h.categories||[]).map(x=>x.name)])].filter(c=>!h.categories||h.categories.some(x=>x.name===c)));
 const selected=heads.filter(c=>[c,label(h,c)].join(' ').toLowerCase().includes(filter.toLowerCase()));
 const items=(date:string,c:string)=>entries.filter(x=>x.date===date&&x.category===c);
 const missing=entries.filter(x=>!x.photos.length&&x.bill!=='with'&&x.paid!=='company');
 const open=(x:any)=>go('/form/'+f.id+'/entry/'+x.id);
 const write=(d:string,c:string,list:any[],raw:string)=>{
  if(list.length<2)change({data:{entries:putAmount(entries,d,c,raw)}});
 };
 const active=focus?items(focus.d,focus.c):[];
 return <>
 <p className="hint">{t('sheet_hint')}</p>
 <div className="ledger-tools"><input className="text" type="search" placeholder={t('find')} aria-label={t('find')} value={filter} onChange={e=>search(e.target.value)}/>
 <button className="missing-count" disabled={!missing.length} onClick={()=>show(missing)}>{t('missing_count')} · {missing.length}</button></div>
 {focus&&active.length>0&&<div className="cell-actions"><span>{dm(focus.d)} · {label(h,focus.c)}</span><button onClick={()=>active.length===1?open(active[0]):show(active)}>{t('edit_cell')} ›</button></div>}
 <div className="ledger"><table><thead><tr><th>{t('work_day')}</th>{selected.map(c=><th key={c}>{label(h,c)}</th>)}<th>{t('total')}</th></tr></thead>
 <tbody>{days.map(d=><tr key={d} className={d===h.today?'current':''}><th>{dm(d)}</th>{selected.map(c=>{
  const group=items(d,c),multi=group.length>1;
  return <td key={c} className={group.length?'filled':''}><input aria-label={c+' '+d} disabled={d>h.today} readOnly={multi} inputMode="decimal" placeholder="–"
   onFocus={e=>{setFocus({d,c});e.target.select()}} onClick={()=>{if(multi)show(group)}} value={multi?sumEntries(group):group[0]?.amount||''}
   onChange={e=>write(d,c,group,e.target.value)}/></td>})}<td>{rs(sumEntries(entries.filter(x=>x.date===d)))}</td></tr>)}</tbody>
 <tfoot><tr><th>{t('total')}</th>{selected.map(c=><td key={c}>{rs(sumEntries(entries.filter(x=>x.category===c)))}</td>)}<td>{rs(sumEntries(entries))}</td></tr></tfoot></table></div>
 {modal&&<Dialog title={modal.length===missing.length&&modal.every((x,i)=>x.id===missing[i].id)?t('missing_count'):t('edit_cell')} close={()=>show(null)}>
 <div className="list">{modal.map(x=><button className="item" key={x.id} onClick={()=>open(x)}>{dm(x.date)} · {label(h,x.category)} · {rs(x.amount)}</button>)}</div>
 <button className="btn line" onClick={()=>show(null)}>{t('close')}</button></Dialog>}
 </>;
}

function Entries({f,h,id}:any){
 const days=[...new Set(f.data.entries.map((e:any)=>e.date))].sort() as string[];
 if(!days.length)return <div className="blank"><ReceiptText size={34}/><p>{t('no_exp')}</p></div>;
 return <>{days.map(d=>{const list=f.data.entries.filter((e:any)=>e.date===d);return <section key={d}><h2 className="dayhead"><span>{week(d)}, {dm(d)}</span><span>{rs(sumEntries(list))}</span></h2>
  <div className="list">{list.map((e:any)=>{const Icon=ICON[e.category]||Banknote;const inner=<><span className="tile expense"><Icon size={19}/></span><span className="grow"><b>{label(h,e.category)}</b><small>{[e.description,e.km&&e.km+' km',e.paid==='company'&&t('company')].filter(Boolean).join(' · ')}</small>
   <small className={e.photos.length||e.bill==='with'?'ok':'dim'}>{e.bill==='with'&&!e.photos.length?<><Check size={13}/> {t('bill_with')}</>:e.photos.length?<><Camera size={13}/> {t('bill')}{e.photos.length>1?' × '+e.photos.length:''}</>:e.bill==='later'?t('bill_later'):e.bill==='none'?t('bill_none'):''}</small></span><b className="amt">{rs(e.amount)}</b></>;
   return f.editing?<button key={e.id} className="item" onClick={()=>go(`/form/${id}/entry/${e.id}`)}>{inner}</button>:<div key={e.id} className="item">{inner}</div>})}</div></section>})}</>;
}

function Entry({f,h,entry,commit,remove,addPhoto,today}:any){
 const all=daysOf(f.period_start,f.period_end).filter(d=>d<=h.today);
 const fresh=(days:string[])=>({category:'',amount:'',description:'',km:'',paid:'me',bill:'',photos:[] as number[],days,suggested:true});
 const lastDay=f.data.entries.at(-1)?.date;
 const [x,X]=useState<any>(entry?{...entry,days:[entry.date],suggested:false}:fresh([!today&&lastDay&&all.includes(lastDay)?lastDay:all.at(-1)!].filter(Boolean)));
 const [more,M]=useState(false),[q,Q]=useState(''),[busy,B]=useState(false),[err,E]=useState(''),[count,N]=useState(0);
 const set=(p:any)=>{X((o:any)=>({...o,...p}));E('')};
 const common=[...new Set([...h.frequent.filter((c:string)=>h.categories.some((k:any)=>k.name===c)),...COMMON])].slice(0,12);
 if(x.category&&!common.includes(x.category)&&!more)common[common.length-1]=x.category;
 const found=h.categories.filter((c:any)=>!q||[c.name,c.label,c.hindi].join(' ').toLowerCase().includes(q.toLowerCase()));
 const amount=useRef<HTMLInputElement>(null);
 const [datesOpen,setDatesOpen]=useState(false);
 const past=(h.bills||[]).filter(b=>['Added','To check'].includes(b.status)&&(b.tab==='unclear'||!b.date||(b.date>=f.period_start&&b.date<=f.period_end)));
 const reuse=async(b:any)=>{B(true);E('');try{
  const p=await api('forms/'+f.id+'/bill/'+b.id,{});
  set({bill:'photo',photos:[...new Set([...x.photos,p.id])],amount:x.amount||(b.tab!=='unclear'&&b.amount)||'',category:x.category||b.category||''});
 }catch(e){E(say(e))}finally{B(false)}};
 const photos=async(files:File[])=>{B(true);E('');try{for(const file of files){const p=await addPhoto(file);X((o:any)=>({...o,bill:'photo',photos:o.photos.includes(p.id)?o.photos:[...o.photos,p.id]}))}}catch(e){E(say(e))}finally{B(false)}};
 const choose=(c:string)=>{set({category:c});M(false);Q('');if(!x.amount)setTimeout(()=>amount.current?.focus(),30)};
 const save=(again:boolean)=>{
  if(!x.category)return E(t('need_cat'));
  if(!(Number(x.amount)>0))return E(t('need_amt'));
  if(!x.days.length)return E(t('need_day'));
  const duplicate=f.data.entries.some((other:any)=>other.id!==entry?.id&&x.days.includes(other.date)&&other.category===x.category&&Number(other.amount)===Number(x.amount)&&other.paid===x.paid);
  if(duplicate&&!confirm(t('possible_duplicate')))return;
  const {days,suggested,...rest}=x;
  if(!['Petrol','Auto'].includes(rest.category))rest.km='';
  commit([...days].sort().map((date:string,i:number)=>({...rest,date,id:i===0&&entry?entry.id:uid()})));
  if(again){X(fresh(days.slice(-1)));N(count+1);scrollTo(0,0)}else history.back();
 };
 return <Screen title={t(entry?'edit_exp':'add_exp')} sub={span(f.period_start,f.period_end)} right={count>0?<span className="pill green">+{count}</span>:null}
  foot={<><Warn>{err}</Warn><div className={entry?'':'two gap'}>{!entry&&<button className="btn line" disabled={busy} onClick={()=>save(true)}>{t('save_more')}</button>}<button className="btn main" disabled={busy} onClick={()=>save(false)}><Check size={20}/>{t('save')}</button></div></>}>
  <div className="quick-expense"><h2>{t('what')}</h2>
  <div className="expense-picks"><button className="btn line" onClick={()=>{M(!more);Q('')}}>{label(h,x.category)||t('find')} ›</button></div></div>
  {more?<><input className="text" autoFocus aria-label={t('find')} placeholder={t('find')} value={q} onChange={e=>Q(e.target.value)}/><div className="hits tall">{(x.category&&!q?[...found].sort((a,b)=>Number(b.name===x.category)-Number(a.name===x.category)):found).map((c:any)=><button type="button" key={c.name} aria-pressed={c.name===x.category} onClick={()=>choose(c.name)}><b>{lang?c.hindi:c.label}</b><small>{lang?c.label:c.hindi}</small></button>)}</div><button type="button" className="btn plain" onClick={()=>M(false)}>{t('less')}</button></>
   :!entry&&<><div className="cats">{common.map(c=>{const Icon=ICON[c]||Banknote;return <button type="button" key={c} aria-pressed={c===x.category} onClick={()=>choose(c)}><Icon size={22}/><span>{label(h,c)}</span></button>})}</div><button type="button" className="btn plain" onClick={()=>M(true)}>{t('more')}<ChevronRight size={17}/></button></>}
  <div className="amountrow"><label className="f">{t('amount')}<span className="rupee"><i>₹</i><input ref={amount} inputMode="decimal" autoComplete="off" placeholder="0" value={x.amount} onChange={e=>set({amount:money(e.target.value)})}/></span></label>
   {['Petrol','Auto'].includes(x.category)&&<label className="f km">{t('km')}<input className="text" inputMode="decimal" value={x.km} onChange={e=>set({km:money(e.target.value)})}/></label>}</div>
  <button className="btn line date-pick mt" onClick={()=>setDatesOpen(!datesOpen)}>{t('date_pick')} · {x.days.map(dm).join(', ')}</button>
  {(!entry||datesOpen)&&<div className="days">{all.map(d=><button type="button" key={d} aria-pressed={x.days.includes(d)} aria-label={week(d)+' '+dm(d)} onClick={()=>set({suggested:false,days:entry||x.suggested/* the first tap replaces the day we guessed */?[d]:x.days.includes(d)?x.days.filter((k:string)=>k!==d):[...x.days,d]})}><small>{week(d)}</small><b>{Number(d.slice(8))}</b></button>)}</div>}{!entry&&<p className="hint">{t('days_many')}</p>}
  <label className="f mt">{t('detail')}<input className="text" maxLength={300} placeholder={t('detail_ph')} value={x.description} onChange={e=>set({description:e.target.value})}/></label>
  <h2>{t('bill')}</h2>{x.photos.length>0&&<div className="thumbs">{x.photos.map((p:number)=><Thumb key={p} id={p} onRemove={()=>set({photos:x.photos.filter((k:number)=>k!==p)})}/>)}</div>}
  <div className="two gap"><Pick label={t('camera')} camera busy={busy} onFiles={photos}/><Pick label={t('gallery')} icon={ImagePlus} multiple accept="image/jpeg,image/png,image/webp,.pdf" busy={busy} onFiles={photos}/></div>
  {past.length>0&&<details className="past-bills"><summary>{t('past_bills')} · {past.length}</summary>{past.map(b=><button key={b.id} className="btn line" disabled={busy} onClick={()=>reuse(b)}>{[b.name,b.date,b.amount&&rs(b.amount)].filter(Boolean).join(' · ')}</button>)}</details>}
  {x.bill==='with'&&!x.photos.length&&<p className="hint"><Check size={14}/> {t('bill_with')}</p>}
  {!x.photos.length&&x.bill!=='with'&&<Seg label={t('bill')} value={x.bill} set={(bill:string)=>set({bill:x.bill===bill?'':bill})} options={[['later',t('bill_later')],['none',t('bill_none')]]}/>}
  <h2>{t('who_paid')}</h2><Seg label={t('who_paid')} value={x.paid} set={(paid:string)=>set({paid})} options={[['me',t('me')],['company',t('company')]]}/>
  {entry&&<button className="btn plain danger" onClick={remove}><Trash2 size={17}/>{t('remove')}</button>}
 </Screen>;
}

/* ---------------- Wage sheet ---------------- */
function Teams({f,today,change}:any){
 const range=daysOf(f.period_start,f.period_end),edit=f.editing,split=f.data.split;
 const long=range.length>14,last=f.period_end<today?f.period_end:today;
 const entered=Array.from(new Set<string>(f.data.teams.flatMap((x:any)=>Object.keys(x.days).filter(d=>dayPlates(x.days[d])>0)))).sort();
 const [workDay,pickDay]=useState<string>(()=>entered.at(-1)||last);
 const days=long?[workDay]:range;
 const set=(id:string,fn:any)=>change({data:{teams:f.data.teams.map((x:any)=>x.id===id?fn(x):x)}});
 const cell=(x:any,d:string,k:string)=>{const v=x.days[d]||{};const shown=k==='t'?(TYPES.some(c=>v[c])?String(dayPlates(v)):v.t||''):v[k]||'';
  return <input key={d} inputMode="numeric" aria-label={`${x.names[0]||t('team')} ${k==='t'?'':t(k)+' '}${week(d)} ${dm(d)}`} disabled={!edit||d>today} value={shown}
   onFocus={e=>e.target.select()} onKeyDown={e=>{if(e.key==='Enter'){const all=Array.from(document.querySelectorAll<HTMLInputElement>('.grid input:not(:disabled)'));all[all.indexOf(e.currentTarget)+1]?.focus()}}}
   onChange={e=>{const n=digits(e.target.value);set(x.id,(o:any)=>({...o,days:{...o.days,[d]:k==='t'?{t:n}:{...o.days[d],t:'',[k]:n}}}))}}/>};
 return <>{long&&<>
  <label className="f">{t('work_day')}<input type="date" min={f.period_start} max={last} value={workDay}
    onChange={e=>{const d=e.target.value;if(d>=f.period_start&&d<=last)pickDay(d)}}/></label>
  {!!entered.length&&<div className="chips">{entered.map(d=><button type="button" key={d} aria-pressed={workDay===d} onClick={()=>pickDay(d)}>{d.split('-').reverse().join('/')}</button>)}</div>}
 </>}{edit&&<label className="check"><input type="checkbox" checked={split} onChange={e=>change({data:{split:e.target.checked}})}/>{t('split')}</label>}
  {f.data.teams.length>1&&<select className="text" aria-label={t('jump_team')} value="" onChange={e=>document.getElementById('team-'+e.target.value)?.focus()}><option value="">{t('jump_team')}</option>{f.data.teams.map((x,n)=><option key={x.id} value={n}>{n+1} · {x.names.join(' & ')}</option>)}</select>}
  {!f.data.teams.length&&<div className="blank"><UsersRound size={34}/><p>{t('no_team')}</p></div>}
  {f.data.teams.map((x:any,n:number)=><section className="team" id={'team-'+n} tabIndex={-1} key={x.id}><header><b>{t('team')} {n+1}</b><span><b>{teamPlates(x)}</b> {t('plates')}</span>{edit&&<button className="round small" aria-label={t('remove')+' '+t('team')+' '+(n+1)} onClick={()=>{if(!teamPlates(x)||confirm(t('remove')+'?'))change({data:{teams:f.data.teams.filter((v:any)=>v.id!==x.id)}})}}><X size={18}/></button>}</header>
   {x.names.map((name:string,i:number)=><div className="namerow" key={i}><input id={i?undefined:'n-'+x.id} className="text" placeholder={t('worker_ph')} aria-label={t('worker')+' '+(i+1)} readOnly={!edit} maxLength={80} value={name} onChange={e=>set(x.id,(o:any)=>({...o,names:o.names.map((v:string,j:number)=>i===j?e.target.value:v)}))}/>
    {edit&&(i?<button className="round small" aria-label={t('remove')} onClick={()=>set(x.id,(o:any)=>({...o,names:o.names.filter((_:any,j:number)=>j!==i)}))}><X size={17}/></button>:x.names.length<10&&<button className="round small" aria-label={t('add_worker')} onClick={()=>set(x.id,(o:any)=>({...o,names:[...o.names,'']}))}><Plus size={18}/></button>)}</div>)}
   <div className="scroll"><div className="grid" style={{gridTemplateColumns:split?`44px repeat(${days.length},minmax(31px,1fr))`:`repeat(${days.length},minmax(38px,1fr))`}}>
    {split&&<i/>}{days.map(d=><span key={d} className={d>today?'dim':''}>{week(d).slice(0,3)}<b>{Number(d.slice(8))}</b></span>)}
    {(split?TYPES:['t']).map(k=><React.Fragment key={k}>{split&&<em>{t(k)}</em>}{days.map(d=>cell(x,d,k))}</React.Fragment>)}</div></div>
  </section>)}
  {f.data.teams.length>0&&(edit||f.data.rate)&&<details className="past-bills"><summary>{t('rate')}</summary><label className="f mt">{t('rate')}<input className="text short" inputMode="decimal" readOnly={!edit} value={f.data.rate||''} onChange={e=>change({data:{rate:money(e.target.value)}})}/></label></details>}</>;
}

/* ---------------- Bills, QR, paper ---------------- */
function Bills({h}:any){
 const [list,L]=useState<any[]>([]);
 const put=(id:string,p:any)=>L(o=>o.map(x=>x.id===id?{...x,...p}:x));
 const send=async(x:any)=>{put(x.id,{state:'up_wait',text:''});try{const d=new FormData();d.set('file',await shrink(x.file));const r=await api('bills',d);put(x.id,{state:r.duplicate?'up_dup':'up_ok',text:r.added?`${label(h,r.added.category)} ${rs(r.added.amount)} · ${dm(r.added.date)}`:''})}catch(e){put(x.id,{state:'bad',text:say(e)})}};
 const add=async(files:File[])=>{const more=files.map(file=>({id:uid(),file,url:file.type.startsWith('image/')?URL.createObjectURL(file):'',state:'up_wait',text:''}));L(o=>[...more,...o]);for(const x of more)await send(x)};
 return <Screen title={t('bills')} foot={<div className="two gap"><Pick label={t('camera')} camera onFiles={add} kind="main"/><Pick label={t('gallery')} icon={ImagePlus} multiple accept="image/jpeg,image/png,image/webp,.pdf" onFiles={add}/></div>}>
  <p className="lead">{t('bills_help')}</p><p className="hint">{t('bills_not')}</p>
  <div className="list mt">{list.map(x=><div key={x.id} className="item">{x.url?<img className="shot" src={x.url} alt=""/>:<span className="tile expense"><FileText size={20}/></span>}<span className="grow"><b className="file">{x.file.name}</b>{x.state==='bad'?<><Warn>{x.text}</Warn><button className="btn line small" onClick={()=>send(x)}>{t('retry')}</button></>:<><span className={'pill '+(x.state==='up_ok'?'green':x.state==='up_dup'?'amber':'blue')}>{t(x.state)}</span>{x.text&&<small>{x.text}</small>}</>}</span></div>)}</div>
 </Screen>;
}
function Shot({file,clear}:any){const [url,U]=useState('');useEffect(()=>{if(!file.type.startsWith('image/'))return;const u=URL.createObjectURL(file);U(u);return()=>URL.revokeObjectURL(u)},[file]);return <div className="picked">{url?<img src={url} alt=""/>:<span className="tile wage"><FileText size={22}/></span>}<b className="file">{file.name}</b><button className="round small" aria-label={t('remove')} onClick={clear}><X size={18}/></button></div>}
function Qr({h}:any){
 const blank={file:null as File|null,amount:'',note:'',date:h.today,key:uid()};
 const [x,X]=useState(blank),[busy,B]=useState(false),[err,E]=useState(''),[ok,O]=useState(false);
 const send=async()=>{if(!x.file)return E(t('need_photo'));B(true);E('');try{const d=new FormData();d.set('file',await shrink(x.file));for(const k of ['amount','note','date','key'] as const)d.set(k,x[k]);await api('qr',d);O(true)}catch(e){E(say(e))}finally{B(false)}};
 if(ok)return <div className="screen success"><span className="tick"><Check size={44}/></span><h1>{t('qr_ok')}</h1><button className="btn main" onClick={()=>replace('/')}>{t('home')}</button><button className="btn line" onClick={()=>{X({...blank,key:uid()});O(false)}}>{t('another')}</button></div>;
 return <Screen title={t('qr')} foot={<><Warn>{err}</Warn><button className="btn main" disabled={busy} onClick={send}>{busy?t('sending'):t('qr_send')}</button></>}>
  <p className="lead">{t('qr_help')}</p><h2>{t('qr_photo')}</h2>{x.file?<Shot file={x.file} clear={()=>X({...x,file:null})}/>:<div className="two gap"><Pick label={t('camera')} camera onFiles={(f:File[])=>{X({...x,file:f[0]});E('')}}/><Pick label={t('gallery')} icon={ImagePlus} onFiles={(f:File[])=>{X({...x,file:f[0]});E('')}}/></div>}
  <label className="f mt">{t('amount')}<span className="rupee"><i>₹</i><input inputMode="decimal" placeholder="0" value={x.amount} onChange={e=>X({...x,amount:money(e.target.value)})}/></span></label>
  <label className="f mt">{t('qr_for')}<input className="text" maxLength={200} placeholder={t('qr_ph')} value={x.note} onChange={e=>X({...x,note:e.target.value})}/></label>
  <label className="f mt">{t('qr_day')}<input type="date" max={h.today} value={x.date} onChange={e=>X({...x,date:e.target.value})}/></label>
 </Screen>;
}
function Paper({h}:any){
 const [kind,K]=useState('wage'),[dates,D]=useState<string[]>(h.weeks[0]),[ulb,U]=useState(h.ulb||h.my_ulbs[0]||''),[file,F]=useState<File|null>(null),[busy,B]=useState(false),[err,E]=useState(''),[ok,O]=useState(false);
 const send=async()=>{if(!file)return E(t('need_photo'));B(true);E('');try{const d=new FormData();d.set('kind',kind);d.set('period_start',dates[0]);d.set('period_end',dates[1]);d.set('ulb',ulb);d.set('file',await shrink(file));await api('paper',d);O(true)}catch(e){E(say(e))}finally{B(false)}};
 if(ok)return <div className="screen success"><span className="tick"><Check size={44}/></span><h1>{t('sent_ok')}</h1><p className="hint">{t('sent_sub')}</p><button className="btn main" onClick={()=>replace('/')}>{t('home')}</button><button className="btn line" onClick={()=>{F(null);O(false)}}>{t('another')}</button></div>;
 return <Screen title={t('paper')} foot={<><Warn>{err}</Warn><button className="btn main" disabled={busy||!dates[0]||!dates[1]} onClick={send}>{busy?t('sending'):t('send')}</button></>}>
  <p className="lead">{t('paper_help')}</p><p className="hint">{t('paper_tip')}</p><h2>{t('paper_kind')}</h2><Seg label={t('paper_kind')} value={kind} set={(k:string)=>{K(k);D(k==='wage'?h.weeks[0]:h.periods[0])}} options={[['wage',t('wage')],['expense',t('expense')]]}/>
  <h2>{t('paper_file')}</h2>{file?<Shot file={file} clear={()=>F(null)}/>:<div className="two gap"><Pick label={t('camera')} camera onFiles={(f:File[])=>{F(f[0]);E('')}}/><Pick label={t('gallery')} icon={ImagePlus} accept="image/jpeg,image/png,image/webp,.pdf,.xlsx" onFiles={(f:File[])=>{F(f[0]);E('')}}/></div>}
  <h2>{t(kind==='wage'?'which_week':'which_period')}</h2><Dates kind={kind} h={h} value={dates} set={D}/>
  {kind==='wage'&&<><h2>{t('which_ulb')}</h2><Town h={h} value={ulb} set={U}/></>}
 </Screen>;
}

let asked=false;
function App(){
 const [route,R]=useState(location.hash.slice(1)||'/'),[h,H]=useState<any>(null),[err,E]=useState<any>(null),[,again]=useState(0);
 const load=async()=>{try{H(await api('home'));E(null)}catch(e){E(e)}};
 useEffect(()=>{void load();const f=()=>{R(location.hash.slice(1)||'/');scrollTo(0,0)};addEventListener('hashchange',f);return()=>removeEventListener('hashchange',f)},[]);
 useEffect(()=>{document.documentElement.lang=lang?'hi':'en'});
 useEffect(()=>{
  if(h&&route==='/')void load();
 },[route]);
 const [offline,Offline]=useState(!navigator.onLine);
 useEffect(()=>{
  const update=()=>Offline(!navigator.onLine);
  window.addEventListener('online',update);window.addEventListener('offline',update);
  return ()=>{window.removeEventListener('online',update);window.removeEventListener('offline',update)};
 },[]);
 const choose=(v:number)=>{lang=v;store.set('fl-lang',v?'hi':'en');again(n=>n+1)};
 const flip=(keep?:any)=>{if(keep===true){again(n=>n+1);scrollTo(0,0)}else choose(lang?0:1)};
 if(err&&(!h||err instanceof LinkOff))return <div className="screen success"><span className="tick off"><CloudOff size={38}/></span><h1>FieldLedger</h1><p>{say(err)}</p>{!(err instanceof LinkOff)&&<button className="btn main" onClick={load}>{t('retry')}</button>}</div>;
 if(!h)return <div className="screen success"><p className="hint">{t('loading')}</p></div>;
 if(route==='/'&&!store.get('fl-lang')&&!asked)return <Language choose={(v:number)=>{asked=true;choose(v)}}/>;
 const [,page,id,sub,arg]=route.split('/');
 if(page==='snap')return <CheckPhoto key={id} h={h}/>;
 if(page==='new')return <NewForm key={id} kind={id==='wage'?'wage':'expense'} h={h}/>;
 if(page==='fill')return <NewForm key={'fill'+id} kind={id==='wage'?'wage':'expense'} h={h} fill/>;
 if(page==='form')return <Sheet key={id} id={Number(id)} sub={sub} arg={arg} h={h}/>;
 if(page==='bills')return <Bills h={h}/>;
 if(page==='qr')return <Qr h={h}/>;
 if(page==='paper')return <Paper h={h}/>;
 return <>{(err||offline)&&<Warn>{offline?t('offline'):say(err)}</Warn>}{easy()?<Easy h={h} reload={load} flip={flip}/>:<Home h={h} reload={load} flip={flip}/>}</>;
}
createRoot(document.getElementById('root')!).render(<App/>);
