import React,{useState} from 'react';
import {Modal,sum} from './lib';
import {PayPanel} from './supervisor-pay';
import {ChevronRight} from 'lucide-react';
import {DataTable,useLoad,Section,Note,inr,Signed,ddmmyyyy} from './workbench';
import {AdvancesSection} from './supervisor-settlement';
import {weekLabel} from './weekly-fooding';

// Wage sheets and field supervisor expense sheets are approved and paid on their own pages.
// These panels bring them onto Approvals and Payments so a first-time user finds them there too.
const period=(a:string,b:string)=>`${ddmmyyyy(a)} – ${ddmmyyyy(b)}`;
const WAITING:any={Submitted:'Sent, waiting for approval','Coordinator confirmed':'PC confirmed, waiting for Signatory'};
export function useWork(on=true,deps:any[]=[],finance=true){
 const [wc]=useLoad<any[]>(on&&finance?'wage-comparisons?status=':null,deps);
 const [wp,paymentError]=useLoad<any>(on&&finance?'wage-payments/status':null,deps);
 const [fs,,reloadSupervisors]=useLoad<any>(on?'supervisor-expenses?summary=true':null,deps);
 const [food]=useLoad<any>(on?'weekly-fooding/summary':null,deps);
 return {reloadSupervisors,food:on?food?.weeks||[]:[],wc:on&&finance?wc||[]:[],wp:on&&finance?wp||{}:{},paymentError,hasPayments:on&&finance&&!!wp,fs:on?fs?.items||[]:[],ready:!!(wc&&fs&&food)};
}

/** Counts for the menu: sheets waiting for approval, and approved sheets not fully paid. */
export function workCounts(w:any){
 const approvals=w.wc.filter((c:any)=>WAITING[c.status]).length+w.fs.filter((x:any)=>x.state==='Waiting for approval').length+w.food.filter((x:any)=>x.sign).length;
 const payments=(w.hasPayments?w.wc:[]).filter((c:any)=>c.status==='Approved'&&(w.wp[c.id]?.state||'Unpaid')!=='Paid'&&w.wp[c.id]?.state!=='Via claims').length+w.fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).length+w.food.filter((x:any)=>x.pay).length;
 return {approvals,payments};
}

const DONE:any={'Awaiting review':{title:'Sheets awaiting approval',sub:'Open a sheet or a weekly fooding list to review it and take action.',empty:'Nothing is waiting for approval right now.'},
 Approved:{title:'Approved sheets, not fully paid yet',sub:'Wage sheets, supervisor expense sheets and fooding lists the Signatory has approved.',empty:'No approved sheet is waiting for payment.'},
 Paid:{title:'Paid sheets',sub:'Approved and fully paid.',empty:'No sheet is fully paid yet.'},Rejected:{title:'Rejected sheets',sub:'Sheets the Signatory did not approve.',empty:'No sheet is rejected.'}};
export function ApprovalHub({openWage,openExpense,openFooding,stage='Awaiting review'}:any){
 const {wc,wp,fs,food,ready}=useWork();
 if(!ready)return null;
 const text=DONE[stage]||DONE['Awaiting review'];
 const wageRow=(c:any,state:string)=>({id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type+' sheet',who:c.ulb,period:period(c.period_from,c.period_to),amount:c.total,state,sort:c.period_from});
 const sheetRow=(x:any,state:string)=>({id:'f'+x.id,recordId:x.id,type:'expense',what:'Supervisor expense sheet',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),amount:x.net_payable,state,sort:x.period_start});
 const foodRow=(w:any,n:number,amount:string,state:string)=>({id:'m'+w.week_start,recordId:w.week_start,type:'fooding',what:'Weekly fooding list',who:`${n} ${n===1?'person':'people'}`,period:weekLabel(w.week_start),amount,state,sort:w.week_start});
 const wagePaid=(c:any)=>['Paid','Via claims'].includes(wp[c.id]?.state);
 const rows=stage==='Approved'?[...wc.filter(c=>c.status==='Approved'&&!wagePaid(c)).map(c=>wageRow(c,wp[c.id]?.state==='Part paid'?'Approved, part paid':'Approved, not paid')),...fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).map((x:any)=>sheetRow(x,x.state==='Part paid'?'Approved, part paid':'Approved, not paid')),...food.filter((w:any)=>w.pay).map((w:any)=>foodRow(w,w.pay,w.pay_amount,'Approved, not paid'))]
  :stage==='Paid'?[...wc.filter(c=>c.status==='Approved'&&wagePaid(c)).map(c=>wageRow(c,wp[c.id]?.state==='Via claims'?'Paid through claims':'Paid')),...fs.filter((x:any)=>x.state==='Paid').map((x:any)=>sheetRow(x,'Paid')),...food.filter((w:any)=>w.paid).map((w:any)=>foodRow(w,w.paid,w.paid_amount,'Paid'))]
  :stage==='Rejected'?[...wc.filter(c=>c.status==='Rejected').map(c=>wageRow(c,'Rejected')),...fs.filter((x:any)=>x.state==='Rejected').map((x:any)=>sheetRow(x,'Rejected'))]:[
  ...wc.filter(c=>WAITING[c.status]).map(c=>wageRow(c,WAITING[c.status])),
  ...fs.filter((x:any)=>x.state==='Waiting for approval').map((x:any)=>sheetRow(x,'Sent, waiting for approval')),
  ...food.filter((w:any)=>w.sign).map((w:any)=>foodRow(w,w.sign,w.sign_amount,'Coordinator approved, waiting for Signatory')),
 ];
 const drafts=wc.filter(c=>c.status==='Draft').length+fs.filter((x:any)=>x.state==='Draft').length;
 return <Section title={text.title} sub={text.sub}>
  <DataTable search={rows.length>0} rows={rows} onRow={(r:any)=>r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):openExpense(r.recordId)} initialSort="sort" cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor'},{key:'period',label:'Period',sortBy:'sort'},{key:'amount',label:'Amount',num:true,render:(r:any)=><Signed v={r.amount} note="supervisor owes"/>},{key:'state',label:'Status'},{key:'go',label:'',render:(r:any)=><span className="linklike">{r.type==='fooding'?'Open list':'Open sheet'} <ChevronRight size={13}/></span>}]}
   empty={text.empty}/>
  {stage==='Awaiting review'&&drafts>0&&<Note>{drafts} draft sheet{drafts===1?' is':'s are'} not yet sent for approval. Drafts are finished on the Wages and Expenses pages.</Note>}
 </Section>;
}

function SupervisorPaymentDialog({id,user,close,onChanged}:any){
 const [sheet,error,reload]=useLoad<any>('supervisor-expenses/'+id,[id]);
 return <Modal title={sheet?'Supervisor payment · '+sheet.name:'Supervisor payment'} onClose={close} wide>
  {sheet?<PayPanel s={sheet} id={id} user={user} canWrite={['Accounts','Signatory'].includes(user?.role)} changed={async()=>{await Promise.all([reload(),onChanged()])}}/>:<p className="pad">{error||'Loading expense sheet…'}</p>}
 </Modal>;
}

export function PaymentHub({go,user,openWage,openFooding}:any){
 const [selected,select]=useState<number|null>(null);
 const [status,setStatus]=useState('All sheets');
 const {wc,wp,fs,food,ready,reloadSupervisors,paymentError,hasPayments}=useWork();
 if(paymentError)return <p role="alert" className="error">{paymentError}</p>;
 if(!hasPayments)return <p role="status">Checking wage payments…</p>;
 if(!ready)return null;
 const wages=wc.filter(c=>c.status==='Approved'&&wp[c.id]?.state!=='Via claims').map(c=>{const p=wp[c.id]||{};const paid=String(p.paid_amount||0),approved=String(p.direct_amount??c.total);return {id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type,who:c.ulb,period:period(c.period_from,c.period_to),approved,paid,left:sum([approved,"-"+paid]),state:p.state||'Unpaid',sort:c.period_from}});
 const sups=fs.filter((x:any)=>['Unpaid','Part paid','Paid'].includes(x.state)).map((x:any)=>({sheet:x.id,id:'f'+x.id,recordId:x.id,type:'expense',what:'Supervisor expenses',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),approved:x.approved_amount||x.payable,paid:x.paid||'0',left:x.balance||'0',owes:x.status==='Approved'&&!Number(x.approved_amount)?x.owes:'0',sort:x.period_start,
  // Approved with nothing to pay (the advance covered it, or more): settled, not "paid".
  state:x.state==='Paid'&&!Number(x.approved_amount)&&!Number(x.paid)?(Number(x.owes)>0?`Nothing to pay · supervisor owes ${inr(x.owes)}`:'Nothing to pay (advance covered it)'):x.state}));
 const meals=food.filter((w:any)=>w.pay||w.paid).map((w:any)=>({id:'m'+w.week_start,recordId:w.week_start,type:'fooding',what:'Weekly fooding',who:`${w.pay+w.paid} ${w.pay+w.paid===1?'person':'people'}`,period:weekLabel(w.week_start),approved:w.approved_amount,paid:w.paid_amount,left:w.pay_amount,state:!w.pay?'Paid':w.paid?'Part paid':'Unpaid',sort:w.week_start}));
 const rows=[...wages,...sups,...meals].sort((a:any,b:any)=>Number(Number(b.left)>0)-Number(Number(a.left)>0)||String(b.sort).localeCompare(String(a.sort)));
 const tot=(k:string)=>sum(rows.map(r=>r[k]||'0'));
 const visible=rows.filter(r=>status==='All sheets'||(status==='Balance due'?Number(r.left)>0:r.state===status));
 return <Section title="Wages, supervisor expenses and fooding" sub="Includes direct wages, approved supervisor expenses and weekly fooding. Claim-linked wages appear under claims. Filter the list to find outstanding payments.">
  <div className="kpis three"><div className="kpi"><small>Approved</small><b>{inr(tot('approved'))}</b></div><div className="kpi"><small>Paid</small><b>{inr(tot('paid'))}</b></div><div className="kpi"><small>Still to pay</small><b>{inr(tot('left'))}</b></div></div>
  <DataTable search={rows.length>0} rows={visible} toolbar={rows.length>0&&<select aria-label="Sheet payment status" value={status} onChange={e=>setStatus(e.target.value)}>
    {['All sheets','Balance due','Unpaid','Part paid','Paid'].map(s=><option key={s}>{s}</option>)}
   </select>} onRow={(r:any)=>r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):select(r.sheet)} cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor'},{key:'period',label:'Period',sortBy:'sort'},{key:'approved',label:'Approved',money:true},{key:'paid',label:'Paid',money:true},{key:'left',label:'Still to pay',num:true,render:(r:any)=>Number(r.owes)>0?<b style={{color:'#b42318'}} title="The supervisor owes this. It stays on Advances and is not counted in the totals above.">− {inr(r.owes)}</b>:inr(r.left)},{key:'state',label:'Payment'},{key:'go',label:'',render:(r:any)=><span className="linklike">{r.type==='fooding'?'Open fooding list':r.type==='wage'?'Open wage sheet':'Open payment'} <ChevronRight size={13}/></span>}]}
   empty={rows.length?'No sheets match this payment status.':'Nothing is approved for payment yet.'}/>
  {selected&&<SupervisorPaymentDialog key={selected} id={selected} user={user} close={()=>select(null)} onChanged={reloadSupervisors}/>}
 </Section>;
}

/** Advances page, first tab: the field supervisor advance list (same list as on Expenses) with totals by PC. */
export function SupervisorAdvances({canWrite,open}:any){
 const [opts]=useLoad<any>('supervisor-expenses/options',[]);
 const [rep]=useLoad<any>('reports/supervisor-advances-by-pc?format=json',[]);
 return <>
  {opts&&<AdvancesSection canWrite={canWrite} supervisors={opts.supervisors} open={open}/>}
  {rep?.rows?.length>0&&<Section title="Still to adjust, by PC" sub="Advances given to field supervisors and not yet taken off an expense sheet or returned." actions={<><a className="soft small" href="/api/reports/supervisor-advances-by-pc?format=xlsx">Excel</a><a className="soft small" href="/api/reports/supervisor-advances?format=xlsx">Excel, one row per advance</a></>}>
   <DataTable search={false} rows={(rep?.rows||[]).map((r:any,i:number)=>({id:i,pc:r[0],sups:r[1],n:r[2],given:r[3],left:r[4],oldest:r[5]}))} cols={[{key:'pc',label:'PC',render:(r:any)=>r.pc==='Total'?<b>Total</b>:r.pc},{key:'sups',label:'Supervisors',num:true},{key:'n',label:'Advances',num:true},{key:'given',label:'Amount given',money:true},{key:'left',label:'Still to adjust',money:true},{key:'oldest',label:'Oldest given on',render:(r:any)=>r.oldest?ddmmyyyy(r.oldest):''}]}
    empty="No supervisor advances are waiting to be adjusted."/>
  </Section>}
 </>;
}

/** Home page: a short "what to do next" list for the signed-in person, each with a button to the right page. */
export function NextSteps({go,role,claimsToReview=0,work,dash,openFooding}:any){
 const {wc,wp,fs,hasPayments}=work;
 const [meals]=useLoad<any>(['Accounts','Signatory','PCS'].includes(role)?'weekly-fooding/summary':null,[role,work.food?.length]);
 const food:any[]=meals?.weeks||[];
 const docsToCheck=Number(dash?.metrics?.find((m:any)=>m.key==='documents')?.value||0);
 const n=(x:number,one:string,many:string)=>`${x} ${x===1?one:many}`;
 const accounts=role==='Accounts'||role==='Signatory';
 const [exceptions,issue]=useLoad<any>(accounts?'expense-exceptions':null,[role]);
 const tasks:{area:string,text:string,where?:[string,string?],week?:string,button:string}[]=[];
 const pp=(x:number)=>n(x,'person','people');
 const count=(key:string)=>Number(exceptions?.[key]||0);
 const metric=(key:string)=>Number(dash?.metrics?.find((m:any)=>m.key===key)?.value||0);
 const fsDraft=fs.filter((x:any)=>x.state==='Draft').length;
 const wcDraft=wc.filter((c:any)=>c.status==='Draft').length;
 const fsToPay=fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).length;
 const wcToPay=hasPayments?wc.filter((c:any)=>c.status==='Approved'&&!['Paid','Via claims'].includes(wp[c.id]?.state)).length:0;
 const waitPC=wc.filter((c:any)=>c.status==='Submitted'&&c.pcs).length;
 const waitSign=wc.filter((c:any)=>c.status===(c.pcs?'Coordinator confirmed':'Submitted')).length+fs.filter((x:any)=>x.state==='Waiting for approval').length;
 if(role==='Signatory'&&(waitSign||claimsToReview))tasks.push({area:'Approvals',text:`Approve ${n(waitSign+claimsToReview,'sheet or claim','sheets and claims')} waiting for you`,where:['Approvals'],button:'Open approvals'});
 if(role==='Signatory')for(const w of food)if(w.sign)tasks.push({area:'Fooding',text:`Approve weekly fooding for ${pp(w.sign)}, ${inr(w.sign_amount)} (${weekLabel(w.week_start)})`,week:w.week_start,button:'Open fooding list'});
 if(accounts){
  if(count('bills'))tasks.push({area:'Expenses',text:`Check ${n(count('bills'),'bill photo','bill photos')}`,where:['Expenses','Bill photos'],button:'Open bill photos'});
  if(count('pending'))tasks.push({area:'Expenses',text:`Confirm ${n(count('pending'),'QR payment','QR payments')}`,where:['Expenses','QR payments'],button:'Open QR payments'});
  if(count('unmatched'))tasks.push({area:'Expenses',text:`Link ${n(count('unmatched'),'confirmed QR payment','confirmed QR payments')} to an expense`,where:['Expenses','QR payments'],button:'Open QR payments'});
  if(count('comparisons'))tasks.push({area:'Expenses',text:`Compare ${n(count('comparisons'),'sheet','sheets')} a supervisor sent with our record`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(count('holds'))tasks.push({area:'Expenses',text:`Decide ${n(count('holds'),'amount on hold','amounts on hold')}`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(fsDraft)tasks.push({area:'Expenses',text:`Finish ${n(fsDraft,'supervisor expense sheet','supervisor expense sheets')} and press “Send for checking”`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(count('wages'))tasks.push({area:'Wages',text:`Check ${n(count('wages'),'new wage sheet','new wage sheets')} from supervisors`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  if(wcDraft)tasks.push({area:'Wages',text:`Finish ${n(wcDraft,'wage sheet','wage sheets')} and send ${wcDraft===1?'it':'them'}`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  for(const w of food)if(w.draft)tasks.push({area:'Fooding',text:`Check weekly fooding for ${pp(w.draft)} (${weekLabel(w.week_start)}) and send it to the coordinator`,week:w.week_start,button:'Open fooding list'});
  if(fsToPay)tasks.push({area:'Pay',text:`Pay ${n(fsToPay,'approved supervisor sheet','approved supervisor sheets')}, then mark paid`,where:['Expenses','Pay supervisors'],button:'Open pay supervisors'});
  if(wcToPay)tasks.push({area:'Pay',text:`Pay ${n(wcToPay,'approved wage sheet','approved wage sheets')}, then mark paid`,where:['Wages','Paid wages'],button:'Open paid wages'});
  for(const w of food)if(w.pay)tasks.push({area:'Pay',text:`Pay weekly fooding for ${pp(w.pay)}, ${inr(w.pay_amount)} (${weekLabel(w.week_start)}), then record the payment`,week:w.week_start,button:'Open fooding list'});
  if(docsToCheck)tasks.push({area:'Files',text:`Check ${n(docsToCheck,'uploaded file','uploaded files')}`,where:['Document inbox'],button:'Open uploaded files'});
  if(metric('overdue'))tasks.push({area:'Advances',text:`Follow up ${n(metric('overdue'),'advance','advances')} with late bills`,where:['Advances'],button:'Open advances'});
  if(metric('unallocated'))tasks.push({area:'Payments',text:`Match ${n(metric('unallocated'),'company payment','company payments')} to a claim`,where:['Reconciliation'],button:'Open match payments'});
  if(metric('sync_failures'))tasks.push({area:'Scanify',text:`Retry ${n(metric('sync_failures'),'Scanify fetch','Scanify fetches')} that failed`,where:['Scanify Data'],button:'Open Scanify counts'});
 }
 if(role==='PCS')for(const w of food)if(w.coordinator)tasks.push({area:'Fooding',text:`Approve or hold weekly fooding for ${pp(w.coordinator)} (${weekLabel(w.week_start)})`,week:w.week_start,button:'Open fooding list'});
 if(role==='PCS'&&waitPC)tasks.push({area:'Wages',text:`Confirm ${n(waitPC,'wage sheet','wage sheets')} sent to you`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
 if(role==='Auditor')tasks.push({area:'Reports',text:'Download the reports you need, or see who changed what',where:['Reports'],button:'Open reports'});
 const quick:[string,[string,string?]][]=accounts?[['Enter a supervisor bill',['Expenses','Supervisor expenses']],['Make a wage sheet',['Wages','Scanify wages']],['Prepare weekly fooding',['Fooding','Weekly list']],['Record an advance',['Advances','Field supervisors']]]:[];
 return <section className="panel wb-section nextsteps"><header className="wb-head"><div><h2>What to do next</h2></div>{role&&<strong className="task-count">{tasks.length} {tasks.length===1?'task':'tasks'}</strong>}</header>
  <div className="wb-body">{role&&(tasks.length?<ul className="todo">{tasks.map(x=><li key={x.text}><span className={'area area-'+x.area.toLowerCase()}>{x.area}</span><span className="grow">{x.text}</span><button className="soft small" onClick={()=>x.week?openFooding(x.week):go(...x.where!)}>{x.button} <ChevronRight size={14}/></button></li>)}</ul>:<p className="alldone">Nothing is waiting for you right now.</p>)}
   {accounts&&issue&&<p role="alert">Could not load expense exceptions. {issue}</p>}
   {quick.length>0&&<div className="quick"><small className="muted">Start something new:</small>{quick.map(([t,w])=><button key={t} className="textbtn small" onClick={()=>go(...w)}>{t}</button>)}</div>}</div>
 </section>;
}

type Cell={n:number,unit:string,amount?:string,mine?:boolean,to:[string,string?]};
/** Home: every rupee by the kind of work it belongs to and how far it has come. A turmeric cell is waiting for the person signed in. */
export function MoneyBoard({work,role,go}:any){
 const [turns]=useLoad<any>('review/waiting',[work.wc,work.fs]);
 if(!work.ready)return <div className="board loading" role="status">Loading the board…</div>;
 const {fs,wc,wp,food}=work;
 const accounts=role==='Accounts'||role==='Signatory',sign=role==='Signatory';
 const turn=(kind:string,xs:any[])=>xs.some(x=>(turns?.items||[]).some((t:any)=>t.mine&&t.entity===kind&&t.id===x.id));
 const add=(xs:any[],f:(x:any)=>any)=>sum(xs.map(x=>String(f(x)||'0')));
 const cell=(xs:any[],unit:string,f:(x:any)=>any,to:[string,string?],mine=false):Cell=>({n:xs.length,unit,amount:add(xs,f),to,mine});
 const people=(key:string)=>food.reduce((n:number,w:any)=>n+Number(w[key]||0),0);
 const wageLeft=(c:any)=>sum([String(wp[c.id]?.direct_amount??c.total??0),'-'+String(wp[c.id]?.paid_amount||0)]);
 const done=(c:any)=>['Paid','Via claims'].includes(wp[c.id]?.state);
 const S='sheet';
 const rows:{name:string,cells:Cell[]}[]=[
  {name:'Supervisor expenses',cells:[
   cell(fs.filter((x:any)=>x.state==='Draft'),S,x=>x.net_payable,['Expenses','Supervisor expenses'],accounts),
   cell(fs.filter((x:any)=>x.state==='Waiting for approval'),S,x=>x.net_payable,['Checking'],turn('fs_expense_sheet',fs)),
   cell(fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)),S,x=>x.balance,['Expenses','Pay supervisors'],accounts),
   cell(fs.filter((x:any)=>Number(x.paid)>0),S,x=>x.paid,['Payments'])]},
  {name:'Wages',cells:[
   cell(wc.filter((c:any)=>c.status==='Draft'),S,c=>c.total,['Wages','Scanify wages'],accounts),
   cell(wc.filter((c:any)=>WAITING[c.status]),S,c=>c.total,['Checking'],turn('wage_comparison',wc)),
   cell(wc.filter((c:any)=>c.status==='Approved'&&!done(c)),S,wageLeft,['Wages','Paid wages'],accounts),
   cell(wc.filter((c:any)=>Number(wp[c.id]?.paid_amount)>0),S,c=>wp[c.id].paid_amount,['Payments'])]},
  {name:'Weekly fooding',cells:[
   {n:people('draft'),unit:'person',to:['Fooding','Weekly list'],mine:accounts},
   {n:people('coordinator')+people('sign'),unit:'person',amount:people('coordinator')?undefined:add(food,(w:any)=>w.sign_amount),to:['Approvals'],mine:sign&&people('sign')>0},
   {n:people('pay'),unit:'person',amount:add(food,(w:any)=>w.pay_amount),to:['Fooding','Weekly list'],mine:accounts},
   {n:people('paid'),unit:'person',amount:add(food,(w:any)=>w.paid_amount),to:['Payments']}]}];
 const heads=['To finish','Being checked','To pay','Paid'];
 const words=(c:Cell)=>c.unit==='person'?`${c.n} ${c.n===1?'person':'people'}`:`${c.n} ${c.n===1?c.unit:c.unit+'s'}`;
 return <section className="board" aria-label="Where the money is"><table><thead><tr><td/>{heads.map((h,i)=><th key={h} scope="col" className={'step step'+(i+1)}>{h}</th>)}</tr></thead>
  <tbody>{rows.map(r=><tr key={r.name}><th scope="row">{r.name}</th>{r.cells.map((c,i)=><td key={i} data-label={heads[i]}>{c.n?<button className={c.mine?'mine':i===3?'paid':''} onClick={()=>go(...c.to)}><b>{c.amount&&Number(c.amount)?inr(c.amount):words(c)}</b><small>{c.amount&&Number(c.amount)?words(c):'amount not final'}{c.mine&&<span className="sr"> waiting for you</span>}</small></button>:<span className="none" aria-label="None">–</span>}</td>)}</tr>)}</tbody></table>
  {accounts&&<p className="boardkey"><i/>Waiting for you</p>}</section>;
}
