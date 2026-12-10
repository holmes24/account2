import React,{useState} from 'react';
import {money,sum} from './lib';
import {L} from './workbench';

const paperColumns=['Petrol','Xerox','Travel','Water bottle','Water can','Training','Courier','Auto',
 'Mattress','Stationery','Room accessories','Hotel / room rent','Food expenses','Other'];

export function ExpenseRow({start,end,append}:any){
 const [date,setDate]=useState(start||''),[description,describe]=useState('');
 const [values,change]=useState<Record<string,string>>({}),[error,setError]=useState('');
 const entries=Object.entries(values).filter(([,v])=>v.trim()!=='');
 function add(){
  if(!date||date<start||date>end){setError('Choose a date within the expense period.');return}
  if(!description.trim()){setError('Describe the journey or expense.');return}
  if(!entries.length||entries.some(([,v])=>!/^\d{1,14}(\.\d{1,2})?$/.test(v)||Number(v)<=0)){
   setError('Enter a positive amount in each applicable column.');return
  }
  append(entries.map(([category,gross])=>({category,gross,date,description,qty:'1',basis:'Claimed amount'})));
  change({});describe('');setError('')
 }
 return <details className="full linebox"><summary>Enter a row from the paper expense sheet</summary>
  <div className="fields"><L label="Date on sheet"><input type="date" min={start} max={end} value={date} onChange={e=>setDate(e.target.value)}/></L>
  <L label="Description or journey"><input value={description} onChange={e=>describe(e.target.value)}/></L>
  {paperColumns.map(category=><L key={category} label={category+' (₹)'}><input inputMode="decimal" value={values[category]||''}
   onChange={e=>change({...values,[category]:e.target.value})}/></L>)}</div>
  <button type="button" className="soft" onClick={add}>Add amounts to sheet</button>
  {error&&<p role="alert" className="error">{error}</p>}</details>
}

export function ExpenseTotal({lines}:any){
 const totals=lines.map(l=>l.basis==='Claimed amount'?l.gross:'');
 if(lines.some(l=>l.basis!=='Claimed amount')||!totals.every(v=>!v||/^\d+(\.\d+)?$/.test(v)))return null;
 return <p className="full">Entered line total <b>{money(sum(totals.filter(Boolean)))}</b></p>
}
