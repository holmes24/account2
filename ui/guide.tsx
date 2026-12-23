import React from 'react';
import {ChevronRight} from 'lucide-react';

// Getting-started guide shown on the Help page: the weekly flow, who does what, and the words used.
type Step={title:string,text:string,go:[string,string?],label:string};
const FLOW:{h:string,when:string,steps:Step[]}[]=[
 {h:'1. Set up once',when:'First day',steps:[
  {title:'Add your team',text:'Add the people who sign in. Supervisor and PC names for expenses are added as you type them on a bill.',go:['Workspace setup'],label:'Team and settings'},
  {title:'Check the expense limits',text:'Auto chart, petrol per km, room items and water. The Signatory approves each limit.',go:['Rate master'],label:'Expense limits'},
  {title:'Save bank accounts',text:'One entry per account. The account holder may be a relative of the worker.',go:['Wages','Bank details'],label:'Wages → Bank details'},
 ]},
 {h:'2. Field supervisor expenses',when:'As bills arrive',steps:[
  {title:'Type in the paper bill',text:'Press “Enter bill”. Type the supervisor and PC names; new names are added for you.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Compare with the supervisor’s Excel',text:'Upload their sheet; each line is matched by date, category and amount.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Settle and send for checking',text:'Open the sheet, enter cuts and advances, then press “Send for checking”.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Check, review and approve',text:'Each sheet sent for checking gets a first check and a second check by Accounts, the coordinator’s review, then Signatory approval. Remarks (hold, pending, rate change, deduction) show as notices until closed; each stage should be done within 3 working days.',go:['Checking','Waiting'],label:'Sheets being checked'},
 ]},
 {h:'3. Weekly fooding',when:'Every Monday, paid as an advance',steps:[
  {title:'Keep the fooding staff list',text:'Only people on this list get fooding. Enter their meal rates, coordinator and bank account once.',go:['Fooding','Fooding staff'],label:'Fooding → Fooding staff'},
  {title:'Prepare and send the week’s list',text:'Press “Add staff to this week”, or upload your Excel fooding list. Check the days, then send it to the coordinators.',go:['Fooding','Weekly list'],label:'Fooding → Weekly list'},
  {title:'Approve, print and pay',text:'After the coordinators and the Signatory approve, download the list for signing, pay, and record the UTR.',go:['Fooding','Weekly list'],label:'Fooding → Weekly list'},
  {title:'Record last week’s leave',text:'Open the person in the paid week and tick the meals not taken. The amount comes off the next list by itself.',go:['Fooding','Weekly list'],label:'Fooding → Weekly list'}]},
 {h:'4. Wages',when:'Weekly, usually Wednesday',steps:[
  {title:'Fetch counts from Scanify',text:'Choose the ULB and dates. Fetching never creates wages or payments.',go:['Scanify Data'],label:'Scanify counts'},
  {title:'Make the wage sheet',text:'Press “New regular wage sheet” (or FE wages), check the counts and rates, then send it.',go:['Wages','Scanify wages'],label:'Wages'},
 ]},
 {h:'5. Approve',when:'Signatory',steps:[
  {title:'See everything waiting',text:'Wage sheets, supervisor expense sheets and claims waiting for approval are listed together.',go:['Approvals'],label:'Approvals'},
 ]},
 {h:'6. Pay',when:'After approval',steps:[
  {title:'Download the bank payment sheet',text:'Wages: open the approved sheet. Supervisors: download the weekly sheet.',go:['Expenses','Pay supervisors'],label:'Expenses → Pay supervisors'},
  {title:'Mark payments paid',text:'Select the paid rows on screen, or upload the sheet with the payment dates filled in.',go:['Wages','Paid wages'],label:'Wages → Paid wages'},
  {title:'Check what is still to pay',text:'Approved, paid and still-to-pay amounts in one table.',go:['Payments'],label:'Payments'},
 ]},
 {h:'7. Report and check',when:'Any time',steps:[
  {title:'Download reports',text:'Excel and PDF reports for wages, expenses, advances and payments.',go:['Report centre'],label:'Reports'},
  {title:'See who did what',text:'Every change is recorded with the person and time.',go:['Audit log'],label:'Who did what'},
 ]},
];
const ROLES=[
 ['Project manager / PC','Sends field sheets and bills, confirms wage sheets when asked, and follows what is approved and paid on the Overview and Payments pages.'],
 ['Accountant','Types in supervisor bills, compares uploaded sheets, makes wage sheets, saves bank details and records payments.'],
 ['Finance / Signatory','Approves wage sheets, supervisor expense sheets and expense limits on the Approvals and Expense limits pages, and decides what is paid.'],
 ['Analyser / auditor','Reads reports on the Reports page and checks “Who did what”. Can download Excel and PDF but cannot change records.'],
];
const WORDS=[
 ['ULB','The town or city body the work is for, for example Panvel Mahanagar Palika.'],
 ['PC','Project Coordinator: the person responsible for a group of field supervisors.'],
 ['Field supervisor (FS)','Works in the field and claims expenses. Each gets a fixed code such as FS-0001.'],
 ['Signatory','The person who approves sheets and payments.'],
 ['Settlement','The final payable on an expense sheet after cuts, advances and company-paid amounts.'],
 ['Expense limits','The expense limits used to flag lines. Flags never change an amount by themselves.'],
 ['Scanify','The scanning app the plate counts and FE work come from.'],
];
// How to record each way a supervisor's expense gets paid. Shown on the Help page.
const CASES=[
 ['Advance before the work','Advances → “Record advance” (how paid and its reference). When the sheet comes: Settlement → “Less advance”. Money not spent and given back: “Money returned”. Over 7 days unsettled shows as overdue.'],
 ['Paid straight away, sheet later','“Pay now, bill later” in the same box. It waits like an advance and is taken off the sheet when it comes.'],
 ['Bill comes days after payment','Tick “Bill to come” on the line (or press “Bill to come?” on a sent, approved or paid sheet). When it arrives, upload the photo and choose the expense under “Bill for an expense already entered”. Amounts and payments do not change. “Bills still awaited” lists what is missing.'],
 ['Cash','Who paid on the line: “Cash”. Paying the supervisor in cash: “How paid: Cash” when you mark paid; the voucher number is optional.'],
 ['QR / UPI','Company paid the shop by QR: line “Company QR” or Settlement → “Less company QR payment”. Supervisor used their own UPI: “Own QR / UPI”, reimbursed as normal. Paying the supervisor by UPI: “How paid: UPI” with the UPI transaction ID; no bank account needed.'],
 ['Part payment','Mark paid with a smaller amount. The sheet shows “Part paid” and what is still due; record the rest later.'],
 ['Deductions','Type the cut in the “Less” box under the amount, with the reason. To keep money back until something is checked, use “Hold an amount” and release it on a later sheet.'],
];
export function GettingStarted({go,role}:any){
 return <>
  <section className="panel wb-section"><header className="wb-head"><div><h2>Your week in FieldLedger</h2><p className="muted">Follow the steps in order. Each button opens the page where that step is done.</p></div></header>
   <div className="guideFlow">{FLOW.map(g=><div className="guideCol" key={g.h}><div className="guideHead"><b>{g.h}</b><small>{g.when}</small></div>
    {g.steps.map(st=><button key={st.title} className="guideStep" onClick={()=>go(...st.go)}><b>{st.title}</b><small>{st.text}</small><span className="linklike">{st.label} <ChevronRight size={13}/></span></button>)}</div>)}</div>
  </section>
  <section className="panel wb-section"><header className="wb-head"><div><h2>How each supervisor payment is recorded</h2><p className="muted">All of these are on Expenses → Supervisor expenses. The “Statement” button shows one supervisor’s advances, sheets and payments together.</p></div></header>
   <div className="wb-body"><dl className="guideList">{CASES.map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl><button className="soft small" onClick={()=>go('Expenses','Supervisor expenses')}>Open Supervisor expenses <ChevronRight size={13}/></button></div>
  </section>
  <div className="guideTwo">
   <section className="panel wb-section"><header className="wb-head"><div><h2>Who does what</h2>{role&&<p className="muted">You are signed in as {role}.</p>}</div></header><div className="wb-body"><dl className="guideList">{ROLES.map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div></section>
   <section className="panel wb-section"><header className="wb-head"><div><h2>Words used in FieldLedger</h2></div></header><div className="wb-body"><dl className="guideList">{WORDS.map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl></div></section>
  </div>
 </>;
}
