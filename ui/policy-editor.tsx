import React from 'react';
import {Plus,X} from 'lucide-react';
import {inr} from './workbench';

/* Expense rules shown as plain tables and boxes an accountant can read and edit. No JSON. */
export const BLANK:any={petrol_per_km:{rate:''},car_per_km:{rate:''},water_bottle:{rate:'',per_day:1},water_can:{min_rate:'',max_rate:''},
 fooding_daily_rate:{rates:['']},weekly_meal_rates:{breakfast:'',lunch:'',dinner:''},room_accessory:{items:[{item:'',max_rate:'',max_units:1}],unlisted:[]},
 auto_band_chart:{bands:[{min:'0.00',max:'1.50',amount:''}],max_decimals:2}};

const num=(v:any)=>Number(v||0);
function Money({value,onChange,edit,placeholder}:any){return edit?<input className="pe-num" inputMode="decimal" value={value??''} placeholder={placeholder} onChange={e=>onChange(e.target.value.trim())}/>:<b>{value===''||value==null?'—':inr(value)}</b>}
function Num({value,onChange,edit,suffix=''}:any){return edit?<input className="pe-num" inputMode="decimal" value={value??''} onChange={e=>onChange(e.target.value.trim())}/>:<b>{value===''||value==null?'—':value+suffix}</b>}
function Box({label,children,help}:any){return <label className="pe-box"><span>{label}</span>{children}{help&&<small>{help}</small>}</label>}

/** Shows (and, with edit, changes) one rule's values. */
export function PolicyEditor({code,value,onChange,edit=false}:any){
 const v=value||BLANK[code]||{};const set=(patch:any)=>onChange({...v,...patch});
 if(code==='petrol_per_km'||code==='car_per_km')return <div className="pe-row"><Box label="Amount per km (₹)" help={code==='petrol_per_km'?'Petrol allowed = km travelled × this rate. The lower of this and the bill is paid.':'Car allowed = km × this rate, only with special approval.'}><Money edit={edit} value={v.rate} onChange={(x:any)=>set({rate:x})}/></Box></div>;
 if(code==='water_bottle')return <div className="pe-row"><Box label="Rate per bottle (₹)"><Money edit={edit} value={v.rate} onChange={(x:any)=>set({rate:x})}/></Box><Box label="Bottles allowed per day"><Num edit={edit} value={v.per_day} onChange={(x:any)=>set({per_day:x===''?'':Number(x)||x})}/></Box></div>;
 if(code==='water_can')return <div className="pe-row"><Box label="Lowest rate per can (₹)"><Money edit={edit} value={v.min_rate} onChange={(x:any)=>set({min_rate:x})}/></Box><Box label="Highest rate per can (₹)"><Money edit={edit} value={v.max_rate} onChange={(x:any)=>set({max_rate:x})}/></Box></div>;
 if(code==='weekly_meal_rates')return <div className="pe-row">{['breakfast','lunch','dinner'].map(m=><Box key={m} label={m[0].toUpperCase()+m.slice(1)+' (₹)'}><Money edit={edit} value={v[m]} onChange={(x:any)=>set({[m]:x})}/></Box>)}</div>;
 if(code==='fooding_daily_rate'){const rates=v.rates||[];return <div><p className="muted small">Approved daily fooding rates. A claim must use one of these.</p><div className="pe-row">{rates.map((r:any,i:number)=><Box key={i} label={`Rate ${i+1} (₹ per day)`}><span className="row gap"><Money edit={edit} value={r} onChange={(x:any)=>set({rates:rates.map((y:any,j:number)=>j===i?x:y)})}/>{edit&&rates.length>1&&<button type="button" className="textbtn danger" title="Remove" onClick={()=>set({rates:rates.filter((_:any,j:number)=>j!==i)})}><X size={14}/></button>}</span></Box>)}</div>{edit&&<button type="button" className="soft small" onClick={()=>set({rates:[...rates,'']})}><Plus size={14}/>Add rate</button>}</div>}
 if(code==='auto_band_chart'){const bands=v.bands||[];const upd=(i:number,k:string,x:string)=>set({bands:bands.map((b:any,j:number)=>j===i?{...b,[k]:x}:b)});
  const addBand=()=>{const last=bands[bands.length-1];const from=last?(num(last.max)+0.01).toFixed(2):'0.00';const to=last?(num(last.max)+1).toFixed(2):'1.50';set({bands:[...bands,{min:from,max:to,amount:last?String(num(last.amount)+10):''}]})};
  return <div><p className="muted small">Find the band for the distance travelled. The supervisor gets the lower of the band amount and the amount claimed. Distances above the last band are checked by hand.</p>
   <div className="dt-wrap pe-table"><table className="dt"><thead><tr><th>#</th><th className="num">From (km)</th><th className="num">To (km)</th><th className="num">Amount allowed (₹)</th>{edit&&<th></th>}</tr></thead>
   <tbody>{bands.map((b:any,i:number)=><tr key={i}><td>{i+1}</td><td className="num"><Num edit={edit} value={b.min} onChange={(x:any)=>upd(i,'min',x)}/></td><td className="num"><Num edit={edit} value={b.max} onChange={(x:any)=>upd(i,'max',x)}/></td><td className="num"><Money edit={edit} value={b.amount} onChange={(x:any)=>upd(i,'amount',x)}/></td>{edit&&<td><button type="button" className="textbtn danger" title="Remove band" onClick={()=>set({bands:bands.filter((_:any,j:number)=>j!==i)})}><X size={14}/></button></td>}</tr>)}</tbody></table></div>
   {edit&&<button type="button" className="soft small mt" onClick={addBand}><Plus size={14}/>Add next band</button>}</div>}
 if(code==='room_accessory'){const items=v.items||[];const upd=(i:number,k:string,x:any)=>set({items:items.map((b:any,j:number)=>j===i?{...b,[k]:x}:b)});
  const total=items.reduce((a:number,x:any)=>a+num(x.max_rate)*num(x.max_units),0);
  return <div><p className="muted small">Items a supervisor may buy for the room. Each item is allowed up to its rate per unit, for up to the maximum units. The expense line's description must name the item (for example “Fan”).</p>
   <div className="dt-wrap pe-table"><table className="dt"><thead><tr><th>#</th><th>Item</th><th className="num">Max rate per unit (₹)</th><th className="num">Max units</th><th className="num">Max total (₹)</th>{edit&&<th></th>}</tr></thead>
   <tbody>{items.map((x:any,i:number)=><tr key={i}><td>{i+1}</td><td>{edit?<input value={x.item} onChange={e=>upd(i,'item',e.target.value)}/>:x.item}</td><td className="num"><Money edit={edit} value={x.max_rate} onChange={(y:any)=>upd(i,'max_rate',y)}/></td><td className="num"><Num edit={edit} value={x.max_units} onChange={(y:any)=>upd(i,'max_units',y===''?'':Number(y)||y)}/></td><td className="num">{inr(String(num(x.max_rate)*num(x.max_units)))}</td>{edit&&<td><button type="button" className="textbtn danger" title="Remove item" onClick={()=>set({items:items.filter((_:any,j:number)=>j!==i)})}><X size={14}/></button></td>}</tr>)}</tbody>
   <tfoot><tr><td></td><td><b>All items</b></td><td></td><td></td><td className="num"><b>{inr(String(total))}</b></td>{edit&&<td></td>}</tr></tfoot></table></div>
   {edit&&<button type="button" className="soft small mt" onClick={()=>set({items:[...items,{item:'',max_rate:'',max_units:1}]})}><Plus size={14}/>Add item</button>}
   <Box label="Other items (no chart rate, always checked by hand)">{edit?<input value={(v.unlisted||[]).join(', ')} onChange={e=>set({unlisted:e.target.value.split(',').map(s=>s.trim()).filter(Boolean)})} placeholder="e.g. Mattress, Key lock, Cooler"/>:<b>{(v.unlisted||[]).join(', ')||'—'}</b>}</Box></div>}
 return <p className="muted">This rule type has no editor yet.</p>;
}

/** One line in plain words for the rules list. */
export function describePolicy(p:any){const x=p.params||{};switch(p.code){
 case 'petrol_per_km':return `₹${x.rate} per km travelled`;case 'car_per_km':return `₹${x.rate} per km, with special approval`;
 case 'auto_band_chart':{const b=x.bands||[];return b.length?`${b.length} distance bands: ₹${b[0].amount} up to ${b[0].max} km … ₹${b[b.length-1].amount} up to ${b[b.length-1].max} km`:'No bands'}
 case 'water_bottle':return `₹${x.rate} a bottle, ${x.per_day} a day`;case 'water_can':return `₹${x.min_rate} to ₹${x.max_rate} a can`;
 case 'room_accessory':return `${(x.items||[]).length} items, e.g. ${(x.items||[]).slice(0,3).map((i:any)=>`${i.item} ₹${i.max_rate}×${i.max_units}`).join(', ')}`;
 case 'fooding_daily_rate':return 'Daily rates: ₹'+(x.rates||[]).join(', ₹');case 'weekly_meal_rates':return `Breakfast ₹${x.breakfast} · Lunch ₹${x.lunch} · Dinner ₹${x.dinner}`;
 default:return ''}}
