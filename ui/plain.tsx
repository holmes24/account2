import React from 'react';
// Plain-language helpers: turn internal record names, ISO dates, "Rs." amounts and
// stored JSON details into wording an accountant can read.
export const ENTITY:any={claim:'Claim',payment:'Payment',document:'Document',person:'Team member',rate:'Rate card',policy:'Rate master rule',batch:'Payment batch',
 beneficiary:'Bank details',mapping:'Employee bank link',wage_comparison:'Wage sheet',wage_approval_sheet:'Wage approval sheet',fooding_roster:'One-person fooding roster',fooding_item:'Weekly fooding',fooding_staff:'Fooding staff',fooding_week:'Weekly fooding list',fs_bill:'Bill photo',fs_qr_upload:'Payment QR',
 scanify_job:'Scanify fetch',scanify_snapshot:'Scanify snapshot',scanify_identity:'Scanify employee link',scanify_mapping:'Scanify employee link',scanify_ulb:'ULB list',
 integration:'Connection setting',fs_supervisor:'Field supervisor',fs_pc:'Project coordinator',fs_expense_sheet:'Supervisor expense sheet',fs_upload:'Supervisor uploaded sheet',fs_form:'Sheet from supervisor link',fs_link:'Supervisor link address',
 fs_payment:'Supervisor payment',fs_advance:'Supervisor advance',wage_payment:'Wage payment',expense_submission:'Expense submission'};
const DONE:any={Submit:'Sent',Confirm:'Confirmed',Approve:'Approved',Return:'Sent back',Reject:'Rejected',Revise:'Started a revision of',Saved:'Saved'};
/** The action in words an accountant uses ("Approve wage comparison" is stored; "Approved wage sheet" is shown). */
export const eventText=(e:any)=>plainText(e).replace(/^(\w+) wage comparison$/,(_m,a)=>`${DONE[a]||a} wage sheet`).replace(/wage comparison/g,'wage sheet').replace(/comparison replaced/i,'Wage sheet replaced');
export const AUDIT_TYPES=['claim','payment','document','person','beneficiary','rate','policy','batch','wage_comparison','wage_approval_sheet','wage_payment','fs_expense_sheet','fs_upload','fs_form','fs_payment','fs_advance','fs_supervisor','fooding_item','fooding_staff','fooding_week','fooding_roster','scanify_job','scanify_snapshot','scanify_mapping','integration'];
export const recordLabel=(e:any,id?:any)=>(ENTITY[e]||String(e||'Record').replace(/_/g,' '))+(id!=null&&id!==''?' no. '+id:'');
const FIELD:any={submitted_on:'submitted on',period_start:'period from',period_end:'period to',pc_name:'PC',ulb:'ULB',phone:'contact number',name:'name',note:'note',bill:'bill',
 merged_from:'merged from',paid_on:'paid on',paid_from:'paid from',utr:'UTR',approved_amount:'approved amount',total_before:'total before',total_after:'total after'};
const inr=(n:string)=>{const [a,b]=n.split('.');return '₹'+Number(a).toLocaleString('en-IN')+(b&&Number(b)?'.'+b.padEnd(2,'0').slice(0,2):'')};
export function plainText(v:any):string{
 if(v===null||v===undefined)return '';
 let t=String(v);
 t=t.replace(/\b([a-z]+(?:_[a-z]+)+)\b/g,(m)=>FIELD[m]||m);
 t=t.replace(/(\d{4})-(\d{2})-(\d{2})T?(\d{2}:\d{2})?(:\d{2}(\.\d+)?)?/g,(_m,y,mo,d,hm)=>`${d}/${mo}/${y}`+(hm?' '+hm:''));
 t=t.replace(/(\d{2}\/\d{2}\/\d{4})\.\.(\d{2}\/\d{2}\/\d{4})/g,'$1 to $2');
 t=t.replace(/Rs\.?\s?(\d+(?:\.\d+)?)/g,(_m,n)=>inr(n));
 t=t.replace(/\bBD-\d{3,}\s*/g,'');
 t=t.replace(/\s*->\s*-(?=\s|$|,|;)/g,' → (blank)').replace(/\s*->\s*/g,' → ');
 return t;
}
const SKIP=new Set(['upload','version','id','settled','final','sheet','supervisor','beneficiary','batch','person','comparison','payee','document','source_id']);
const label=(k:string)=>{const s=FIELD[k]||k.replace(/_/g,' ');return s.charAt(0).toUpperCase()+s.slice(1)};
function val(v:any):string{
 if(v===null||v===undefined||v==='')return '—';
 if(Array.isArray(v))return v.map(val).join(', ');
 if(typeof v==='object')return Object.entries(v).filter(([,x])=>x!==0&&x!=='0'&&x!==null).map(([k,x])=>`${label(k)} ${val(x)}`).join(', ');
 return plainText(v);
}
/** Long details are stored cut off, so they are no longer whole. Keep the words, drop the brackets and quotes. */
function cutShort(s:string):string{
 const words=s.replace(/\\u([0-9a-f]{4})/gi,(_m,h)=>String.fromCharCode(parseInt(h,16))).replace(/\\"/g,'').replace(/"([a-z_]+)":\s*/gi,(_m,k)=>SKIP.has(k)?'':label(k)+': ').replace(/[{}\[\]"]/g,'').replace(/\bnull\b/g,'—').replace(/\s*,\s*/g,', ').replace(/(, )+/g,', ').trim();
 return plainText(words)+'…';
}
/** Readable one-line version of an audit detail (plain text or stored JSON). */
export function plainDetail(d:any):string{
 if(d===null||d===undefined||d==='')return '';
 let o=d;
 if(typeof d==='string'){const s=d.trim();if(!(s.startsWith('{')||s.startsWith('[')))return plainText(s);try{o=JSON.parse(s)}catch{return cutShort(s)}}
 if(typeof o!=='object')return plainText(o);
 if(Array.isArray(o))return val(o);
 const parts:string[]=[];
 if(o.reason)parts.push('Reason: '+plainText(o.reason));
 if(o.file)parts.push('File '+o.file);
 if(o.amount!==undefined&&o.lines!==undefined)parts.push(`${o.lines} line${Number(o.lines)===1?'':'s'}, ${inr(String(o.amount))}`);
 else if(o.lines!==undefined)parts.push(`${o.lines} line${Number(o.lines)===1?'':'s'}`);
 else if(o.amount!==undefined)parts.push(inr(String(o.amount)));
 if(o.total_before!==undefined)parts.push(`Total ${inr(String(o.total_before))} → ${inr(String(o.total_after))}`);
 if(Array.isArray(o.period))parts.push('Period '+o.period.map(plainText).join(' to '));
 if(Array.isArray(o.settled))parts.push(`${o.settled.length} row${o.settled.length===1?'':'s'} settled`);
 for(const k of ['header','added','changed','removed'])if(Array.isArray(o[k])&&o[k].length)parts.push(({header:'Changed',added:'Added',changed:'Edited',removed:'Removed'} as any)[k]+': '+o[k].map((x:any)=>typeof x==='object'&&x.before!==undefined?plainText(x.before)+' → '+plainText(x.after):plainText(x)).join('; '));
 const done=new Set(['reason','file','lines','amount','total_before','total_after','period','settled','header','added','changed','removed']);
 for(const [k,v] of Object.entries(o)){if(done.has(k)||SKIP.has(k)||v===''||v===null||(Array.isArray(v)&&!v.length))continue;parts.push(`${label(k)}: ${/total|amount|payable|paid/i.test(k)&&/^-?\d+(\.\d+)?$/.test(String(v))?inr(String(v)):val(v)}`)}
 return parts.join(' · ');
}

/** Spreadsheet text ("Sheet - row 3 | a | b") shown as small tables instead of raw text. */
export function CellPreview({text}:{text:string}){
 const lines=String(text||'').split('\n').filter(x=>x.trim());
 const parsed=lines.map(x=>x.match(/^(.+?) [-·] row (\d+) \| (.*)$/));
 if(!lines.length||parsed.filter(Boolean).length<lines.length*0.8)return <pre>{text||'Extraction text will appear after processing. You can also open the original.'}</pre>;
 const sheets=new Map<string,{row:string,cells:string[]}[]>();
 parsed.forEach(m=>{if(!m)return;const list=sheets.get(m[1])||[];list.push({row:m[2],cells:m[3].split(' | ')});sheets.set(m[1],list)});
 return <div className="cellpreview">{Array.from(sheets,([name,rows])=>{const width=Math.min(14,Math.max(...rows.map(r=>r.cells.length)));return <div key={name}><b>Sheet: {name}</b>
  <div className="tablewrap"><table><thead><tr><th>Row</th>{Array.from({length:width},(_,i)=><th key={i}>{String.fromCharCode(65+i)}</th>)}</tr></thead>
  <tbody>{rows.slice(0,60).map(r=><tr key={r.row}><td className="muted">{r.row}</td>{Array.from({length:width},(_,i)=><td key={i}>{r.cells[i]??''}</td>)}</tr>)}</tbody></table></div>
  {rows.length>60&&<small className="muted">First 60 rows shown. Open the original for the rest.</small>}</div>})}</div>;
}
