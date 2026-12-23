import React,{useState} from 'react';
import {Modal,sum} from './lib';
import {PayPanel} from './supervisor-pay';
import {ChevronRight} from 'lucide-react';
import {DataTable,useLoad,Section,Note,inr,Signed,ddmmyyyy} from './workbench';
import {AdvancesSection} from './supervisor-settlement';

// Wage sheets and field supervisor expense sheets are approved and paid on their own pages.
// These panels bring them onto Approvals and Payments so a first-time user finds them there too.
const period=(a:string,b:string)=>`${ddmmyyyy(a)} – ${ddmmyyyy(b)}`;
const people=(n:number)=>`${n} staff`;
const WAITING:any={Submitted:'Sent, waiting for approval','Coordinator confirmed':'PC confirmed, waiting for Signatory'};
const READS_FOODING=['Accounts','Signatory','PCS','Auditor'];
export function useWork(on=true,deps:any[]=[],finance=true,role='Accounts'){
 const [wc]=useLoad<any[]>(on&&finance?'wage-comparisons?status=':null,deps);
 const [wp,paymentError]=useLoad<any>(on&&finance?'wage-payments/status':null,deps);
 const [fs,,reloadSupervisors]=useLoad<any>(on?'supervisor-expenses?summary=true':null,deps);
 const [fw]=useLoad<any[]>(READS_FOODING.includes(role)?'fooding-weeks/summary':null,[...deps,role]);
 return {fw:fw||[],reloadSupervisors,wc:on&&finance?wc||[]:[],wp:on&&finance?wp||{}:{},paymentError,hasPayments:on&&finance&&!!wp,fs:on?fs?.items||[]:[],ready:!!(wc&&fs)};
}

/** Counts for the menu: sheets waiting for approval, and approved sheets not fully paid. */
export function workCounts(w:any,role=''){
 // A coordinator's fooding is counted on Fooding; Approvals and Payments are for Accounts and the Signatory.
 const fooding=role==='PCS'?(w.fw||[]).reduce((a:number,x:any)=>a+x.coordinator,0):0;
 if(role==='PCS')return {approvals:0,payments:0,fooding};
 const approvals=w.wc.filter((c:any)=>WAITING[c.status]).length+w.fs.filter((x:any)=>x.state==='Waiting for approval').length+(w.fw||[]).filter((x:any)=>x.sign).length;
 const payments=(w.hasPayments?w.wc:[]).filter((c:any)=>c.status==='Approved'&&(w.wp[c.id]?.state||'Unpaid')!=='Paid'&&w.wp[c.id]?.state!=='Via claims').length+w.fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).length+(w.fw||[]).filter((x:any)=>x.to_pay).length;
 return {approvals,payments,fooding};
}

export function ApprovalHub({openWage,openExpense,openFooding}:any){
 const {wc,fs,fw,ready}=useWork();
 if(!ready)return null;
 const rows=[
  ...wc.filter(c=>WAITING[c.status]).map(c=>({id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type+' sheet',who:c.ulb,period:period(c.period_from,c.period_to),amount:c.total,state:WAITING[c.status],sort:c.period_from})),
  ...fs.filter((x:any)=>x.state==='Waiting for approval').map((x:any)=>({id:'f'+x.id,recordId:x.id,type:'expense',what:'Supervisor expense sheet',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),amount:x.net_payable,state:'Sent, waiting for approval',sort:x.period_start})),
  ...fw.filter((x:any)=>x.sign).map((x:any)=>({id:'d'+x.week_start,recordId:x.week_start,type:'fooding',what:'Weekly fooding list',who:people(x.sign),period:period(x.week_start,x.week_end),amount:x.sign_amount,state:'Coordinator approved, waiting for Signatory',sort:x.week_start})),
 ];
 const drafts=wc.filter(c=>c.status==='Draft').length+fs.filter((x:any)=>x.state==='Draft').length;
 return <Section title="Sheets awaiting approval" sub="Open a wage sheet, supervisor expense sheet or fooding list to review it and take action.">
  <DataTable search={rows.length>0} rows={rows} onRow={(r:any)=>r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):openExpense(r.recordId)} initialSort="sort" cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor / staff'},{key:'period',label:'Period',sortBy:'sort'},{key:'amount',label:'Amount',num:true,render:(r:any)=><Signed v={r.amount} note="supervisor owes"/>},{key:'state',label:'Status'},{key:'go',label:'',render:(r:any)=><span className="linklike">Open <ChevronRight size={13}/></span>}]}
   empty="Nothing is waiting for approval right now."/>
  {drafts>0&&<Note>{drafts} draft sheet{drafts===1?' is':'s are'} not yet sent for approval. Drafts are finished on the Wages and Expenses pages.</Note>}
 </Section>;
}

function SupervisorPaymentDialog({id,user,close,onChanged}:any){
 const [sheet,error,reload]=useLoad<any>('supervisor-expenses/'+id,[id]);
 return <Modal title={sheet?'Supervisor payment · '+sheet.name:'Supervisor payment'} onClose={close} wide>
  {sheet?<PayPanel s={sheet} id={id} user={user} canWrite={['Accounts','Signatory'].includes(user?.role)} changed={async()=>{await Promise.all([reload(),onChanged()])}}/>:<p className="pad">{error||'Loading expense sheet…'}</p>}
 </Modal>;
}

export function PaymentHub({go,user,openWage,openFooding,show='All sheets'}:any){
 const [selected,select]=useState<number|null>(null);
 const [status,setStatus]=useState(show);
 const {wc,wp,fs,fw,ready,reloadSupervisors,paymentError,hasPayments}=useWork();
 if(paymentError)return <p role="alert" className="error">{paymentError}</p>;
 if(!hasPayments)return <p role="status">Checking wage payments…</p>;
 if(!ready)return null;
 const wages=wc.filter(c=>c.status==='Approved'&&wp[c.id]?.state!=='Via claims').map(c=>{const p=wp[c.id]||{};const paid=String(p.paid_amount||0),approved=String(p.direct_amount??c.total);return {id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type,who:c.ulb,period:period(c.period_from,c.period_to),approved,paid,left:sum([approved,"-"+paid]),state:p.state||'Unpaid',sort:c.period_from}});
 const sups=fs.filter((x:any)=>['Unpaid','Part paid','Paid'].includes(x.state)).map((x:any)=>({sheet:x.id,id:'f'+x.id,recordId:x.id,type:'expense',what:'Supervisor expenses',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),approved:x.approved_amount||x.payable,paid:x.paid||'0',left:x.balance||'0',owes:x.status==='Approved'&&!Number(x.approved_amount)?x.owes:'0',sort:x.period_start,
  // Approved with nothing to pay (the advance covered it, or more): settled, not "paid".
  state:x.state==='Paid'&&!Number(x.approved_amount)&&!Number(x.paid)?(Number(x.owes)>0?`Nothing to pay · supervisor owes ${inr(x.owes)}`:'Nothing to pay (advance covered it)'):x.state}));
 const food=fw.filter((x:any)=>Number(x.approved)>0).map((x:any)=>({id:'d'+x.week_start,recordId:x.week_start,type:'fooding',what:'Weekly fooding',who:x.to_pay?people(x.to_pay)+' to pay':'All paid',period:period(x.week_start,x.week_end),approved:x.approved,paid:x.paid,left:sum([x.approved,'-'+x.paid]),state:!x.to_pay?'Paid':Number(x.paid)?'Part paid':'Unpaid',sort:x.week_start}));
 const rows=[...wages,...sups,...food];
 const tot=(k:string)=>sum(rows.map(r=>r[k]||'0'));
 const visible=rows.filter(r=>status==='All sheets'||(status==='Balance due'?Number(r.left)>0:r.state===status));
 return <Section title="Wages, supervisor expenses and fooding" sub="Every approved wage sheet, supervisor expense sheet and weekly fooding list. Wages linked to a claim appear under claims. Filter the list to find what is still to pay.">
  <div className="kpis three"><div className="kpi"><small>Approved</small><b>{inr(tot('approved'))}</b></div><div className="kpi"><small>Paid</small><b>{inr(tot('paid'))}</b></div><div className="kpi"><small>Still to pay</small><b>{inr(tot('left'))}</b></div></div>
  <DataTable search={rows.length>0} rows={visible} toolbar={rows.length>0&&<select aria-label="Sheet payment status" value={status} onChange={e=>setStatus(e.target.value)}>
    {['All sheets','Balance due','Unpaid','Part paid','Paid'].map(s=><option key={s}>{s}</option>)}
   </select>} onRow={(r:any)=>r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):select(r.sheet)} initialSort="sort" cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor / staff'},{key:'period',label:'Period',sortBy:'sort'},{key:'approved',label:'Approved',money:true},{key:'paid',label:'Paid',money:true},{key:'left',label:'Still to pay',num:true,render:(r:any)=>Number(r.owes)>0?<b style={{color:'#b42318'}} title="The supervisor owes this. It stays on Advances and is not counted in the totals above.">− {inr(r.owes)}</b>:inr(r.left)},{key:'state',label:'Payment'},{key:'go',label:'',render:(r:any)=><span className="linklike">{r.type==='wage'?'Open wage sheet':r.type==='fooding'?'Open fooding list':'Open payment'} <ChevronRight size={13}/></span>}]}
   empty={rows.length?'No sheets match this payment status.':'Nothing is approved for payment yet.'}/>
  {selected&&<SupervisorPaymentDialog key={selected} id={selected} user={user} close={()=>select(null)} onChanged={reloadSupervisors}/>}
 </Section>;
}

/** Advances page, first tab: the field supervisor advance list (same list as on Expenses) with totals by PC. */
export function SupervisorAdvances({canWrite}:any){
 const [opts]=useLoad<any>('supervisor-expenses/options',[]);
 const [rep]=useLoad<any>('reports/supervisor-advances-by-pc?format=json',[]);
 return <>
  <Section title="Still to adjust, by PC" sub="Advances given to field supervisors and not yet taken off an expense sheet or returned." actions={<><a className="soft small" href="/api/reports/supervisor-advances-by-pc?format=xlsx">Excel</a><a className="soft small" href="/api/reports/supervisor-advances?format=xlsx">Excel, one row per advance</a></>}>
   <DataTable search={false} rows={(rep?.rows||[]).map((r:any,i:number)=>({id:i,pc:r[0],sups:r[1],n:r[2],given:r[3],left:r[4],oldest:r[5]}))} cols={[{key:'pc',label:'PC',render:(r:any)=>r.pc==='Total'?<b>Total</b>:r.pc},{key:'sups',label:'Supervisors',num:true},{key:'n',label:'Advances',num:true},{key:'given',label:'Amount given',money:true},{key:'left',label:'Still to adjust',money:true},{key:'oldest',label:'Oldest given on',render:(r:any)=>r.oldest?ddmmyyyy(r.oldest):''}]}
    empty="No supervisor advances are waiting to be adjusted."/>
  </Section>
  {opts&&<AdvancesSection canWrite={canWrite} supervisors={opts.supervisors}/>}
 </>;
}

/** Home page: a short "what to do next" list for the signed-in person, each with a button to the right page. */
export function NextSteps({go,role,claimsToReview=0,work,dash}:any){
 const {wc,wp,fs,hasPayments}=work;
 const fw:any[]=work.fw||[],staff=(k:string)=>fw.reduce((a,x)=>a+x[k],0),firstWeek=(k:string)=>fw.find(x=>x[k])?.week_start;
 const docsToCheck=Number(dash?.metrics?.find((m:any)=>m.key==='documents')?.value||0);
 const n=(x:number,one:string,many:string)=>`${x} ${x===1?one:many}`;
 const accounts=role==='Accounts'||role==='Signatory';
 const [exceptions,issue]=useLoad<any>(accounts?'expense-exceptions':null,[role]);
 const tasks:{who:string,text:string,where:[string,string?,string?],button:string}[]=[];
 const fsDraft=fs.filter((x:any)=>x.state==='Draft').length;
 const wcDraft=wc.filter((c:any)=>c.status==='Draft').length;
 const fsToPay=fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).length;
 const wcToPay=hasPayments?wc.filter((c:any)=>c.status==='Approved'&&!['Paid','Via claims'].includes(wp[c.id]?.state)).length:0;
 const waitPC=wc.filter((c:any)=>c.status==='Submitted'&&c.pcs).length;
 const waitSign=wc.filter((c:any)=>c.status===(c.pcs?'Coordinator confirmed':'Submitted')).length+fs.filter((x:any)=>x.state==='Waiting for approval').length+fw.filter(x=>x.sign).length;
 if(accounts){
  if(docsToCheck)tasks.push({who:'Accounts',text:`Check ${n(docsToCheck,'uploaded file','uploaded files')}`,where:['Document inbox'],button:'Open uploaded files'});
  if(Number(exceptions?.wages))tasks.push({who:'Accounts',text:`Check ${n(Number(exceptions.wages),'new wage sheet','new wage sheets')} from supervisors`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  if(fsDraft)tasks.push({who:'Accounts',text:`Finish ${n(fsDraft,'supervisor expense sheet','supervisor expense sheets')} and press “Send for checking”`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(wcDraft)tasks.push({who:'Accounts',text:`Finish ${n(wcDraft,'wage sheet','wage sheets')} and send ${wcDraft===1?'it':'them'}`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  if(fsToPay)tasks.push({who:'Accounts',text:`Pay ${n(fsToPay,'approved supervisor sheet','approved supervisor sheets')}, then mark paid`,where:['Expenses','Pay supervisors'],button:'Open pay supervisors'});
  if(wcToPay)tasks.push({who:'Accounts',text:`Pay ${n(wcToPay,'approved wage sheet','approved wage sheets')}, then mark paid`,where:['Wages','Paid wages'],button:'Open paid wages'});
  if(staff('draft'))tasks.push({who:'Accounts',text:`Send ${n(staff('draft'),'fooding staff member','fooding staff members')} to the coordinator`,where:['Fooding','Weekly list',firstWeek('draft')],button:'Open weekly fooding'});
  if(staff('to_pay'))tasks.push({who:'Accounts',text:`Pay weekly fooding for ${staff('to_pay')} staff, then record the UTR`,where:['Fooding','Weekly list',firstWeek('to_pay')],button:'Open weekly fooding'});
 }
 if(role==='Signatory'&&(waitSign||claimsToReview))tasks.unshift({who:'Signatory',text:`Approve ${n(waitSign+claimsToReview,'sheet or claim','sheets and claims')} waiting for you`,where:['Approvals'],button:'Open approvals'});
 if(role==='PCS'&&waitPC)tasks.push({who:'PC',text:`Confirm ${n(waitPC,'wage sheet','wage sheets')} sent to you`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
 if(role==='PCS'&&staff('coordinator'))tasks.push({who:'PC',text:`Approve or hold weekly fooding for ${staff('coordinator')} staff`,where:['Fooding','Weekly list',firstWeek('coordinator')],button:'Open weekly fooding'});
 if(role==='Auditor')tasks.push({who:'Auditor',text:'Download the reports you need, or see who changed what',where:['Reports'],button:'Open reports'});
 const quick:[string,[string,string?]][]=accounts?[['Enter a supervisor bill',['Expenses','Supervisor expenses']],['Make a wage sheet',['Wages','Scanify wages']],['Record an advance',['Advances','Field supervisors']],['Download a report',['Reports']],['How FieldLedger works',['Help']]]:[['Download a report',['Reports']],['How FieldLedger works',['Help']]];
 return <section className="panel wb-section nextsteps"><header className="wb-head"><div><h2>What to do next</h2><p className="muted">{role?`Signed in as ${role==='PCS'?'Project Coordinator':role}. Review your pending work.`:'Sign in to see your list.'}</p></div>{role&&<strong className="task-count">{tasks.length} {tasks.length===1?'task':'tasks'}</strong>}</header>
  <div className="wb-body">{role&&(tasks.length?<ol className="todo">{tasks.map(x=><li key={x.text}><span>{x.text}</span><button className="primary small" onClick={()=>go(...x.where)}>{x.button} <ChevronRight size={14}/></button></li>)}</ol>:<p className="alldone">Nothing is waiting for you right now.</p>)}
   {accounts&&issue&&<p role="alert">Could not load expense exceptions. {issue}</p>}
   {accounts&&exceptions&&<div className="reviewQueue" role="group" aria-label="Expense exceptions across all dates">
    {Object.entries({bills:'Bills to check',comparisons:'Sheets to compare',pending:'Unconfirmed QRs',unmatched:'QRs to allocate',holds:'Open holds'}).map(([key,label])=>
     <button key={key} title="Across all dates" onClick={()=>go('Expenses',['pending','unmatched'].includes(key)?'QR payments':'Supervisor expenses')}><span>{label}</span><strong>{exceptions[key]}</strong></button>)}
   </div>}
   <div className="quick"><small className="muted">Start something new:</small>{quick.map(([t,w])=><button key={t} className="soft small" onClick={()=>go(...w)}>{t}</button>)}</div></div>
 </section>;
}
