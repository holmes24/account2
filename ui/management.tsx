import React,{useState} from 'react';
import {ArrowLeftRight,Download,RefreshCw,LayoutDashboard,ReceiptText,UsersRound,Wallet,ChartColumn} from 'lucide-react';
import {dateStr,money,shortDate} from './lib';
import {ErrorText,useLoad} from './workbench';

const destinations=[
 ['Overview','Home',LayoutDashboard],['Expenses','Expenses',ReceiptText],['Wages','Wages',UsersRound],
 ['Payments','Payments',Wallet],['Reports','Reports',ChartColumn]
] as const;

export function MobileNavigation({page,go}:any){
 return <nav className="quickNav" aria-label="Frequent pages">{destinations.map(([key,label,Icon])=>
  <button key={key} aria-current={page===key?'page':undefined} onClick={()=>go(key)}><Icon size={19}/>{label}</button>)}</nav>;
}

type Row={label:string,previous:string,current:string,change:string};
function ComparisonRows({rows,title}:{rows:Row[],title:string}){
 const ceiling=Math.max(1,...rows.map(r=>Math.max(Number(r.current),Number(r.previous))));
 return <section className="compareGroup">
  <h3>{title}</h3>
  <div className="compareLabels"><span>Previous</span><span>Selected</span><span>Change</span></div>
  {rows.map(r=><article className="compareLine" key={r.label}>
    <strong>{r.label}</strong>
    <div className="compareBars" aria-hidden="true">
     <i style={{width:(Number(r.previous)*100/ceiling)+'%'}}/>
     <i style={{width:(Number(r.current)*100/ceiling)+'%'}}/>
    </div>
    <div className="compareValues"><span>{money(r.previous)}</span><b>{money(r.current)}</b>
     <span>{Number(r.change)>0?'+':''}{money(r.change)}</span></div>
  </article>)}
 </section>;
}

function Results({qs}:{qs:string}){
 const [data,error,reload]=useLoad<any>('management/payments?'+qs,[qs]);
 if(error)return <><ErrorText e={error}/><button className="soft" onClick={reload}>Retry</button></>;
 if(!data)return <p role="status">Comparing payments…</p>;
 const {total,counts}=data;
 return <>
  <div className="compareStats">
   <div><small>Previous · {shortDate(data.previous_start)} – {shortDate(data.previous_end)}</small>
    <strong>{money(total.previous)}</strong><span>{counts[0]} payment rows</span></div>
   <div><small>Selected · {shortDate(data.start)} – {shortDate(data.end)}</small>
    <strong>{money(total.current)}</strong><span>{counts[1]} payment rows</span></div>
   <div><small>Change in payments</small><strong>{Number(total.change)>0?'+':''}{money(total.change)}</strong>
    <span>{Number(total.previous)?(Number(total.change)*100/Number(total.previous)).toFixed(1)+'% vs previous':'No previous payments'}</span></div>
  </div>
  <div className="compareTools">
   <span className="compareLegend">Previous period</span><span className="compareLegend now">Selected period</span>
   <button className="soft small" onClick={reload}><RefreshCw size={15}/>Refresh</button>
   <a className="soft small" href={'/api/reports/payment-comparison?format=xlsx&'+qs}><Download size={15}/>ULB comparison</a>
   <a className="soft small" href={'/api/reports/recorded-payments?format=xlsx&'+qs}><Download size={15}/>Selected payments</a>
  </div>
  {data.locations.length?<div className="compareGroups"><ComparisonRows title="By payment source" rows={data.sources}/><ComparisonRows title="By ULB" rows={data.locations}/></div>:
   <p className="callout">Neither period has recorded payments. Change the dates or clear the ULB filter.</p>}
 </>;
}

export function Management(){
 const [days,D]=useState(30),[end,E]=useState(dateStr()),[ulb,U]=useState(''),[search,S]=useState('');
 const first=new Date(end+'T12:00:00');
 first.setDate(first.getDate()-days+1);
 const qs=new URLSearchParams({start:dateStr(first),end,ulb}).toString();
 return <section className="panel management">
  <h2><ArrowLeftRight size={19}/>Payment comparison</h2>
  <p>Compare equal periods by payment date. Includes the payment register, direct wages, supervisor expenses, weekly fooding and back-dated plates. Excludes reversals and employee-paid evidence.</p>
  <form className="compareTools" onSubmit={e=>{e.preventDefault();U(search.trim())}}>
   <label>Period<select value={days} onChange={e=>D(Number(e.target.value))}>{[7,30,90].map(n=><option key={n} value={n}>{n} days</option>)}</select></label>
   <label>Ending on<input type="date" value={end} onChange={e=>E(e.target.value)}/></label>
   <label>ULB<input placeholder="All locations" value={search} onChange={e=>S(e.target.value)}/></label>
   <button className="primary">Apply ULB</button>
   {ulb&&<button type="button" className="soft" onClick={()=>{S('');U('')}}>Clear {ulb}</button>}
  </form>
  {end?<Results key={qs} qs={qs}/>:<p role="status">Choose the last day of the period.</p>}
 </section>;
}
