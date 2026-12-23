import React,{useEffect,useState} from 'react';
import {CalendarDays,Download,FileText,Plus,Utensils} from 'lucide-react';
import {api,badge,Empty,Field,Form,Modal,money,shortDate} from './lib';

const meals=[['breakfast','Breakfast'],['lunch','Lunch'],['dinner','Dinner']] as const;
const dateValue=(value:string)=>new Date(value+'T12:00:00');
const iso=(value:Date)=>[value.getFullYear(),String(value.getMonth()+1).padStart(2,'0'),String(value.getDate()).padStart(2,'0')].join('-');
const mondayOf=(value=new Date())=>{const date=new Date(value);date.setDate(date.getDate()-((date.getDay()+6)%7));return iso(date)};
const weekDates=(start:string)=>{if(!start)return [];const first=dateValue(start);return Array.from({length:7},(_,i)=>{const d=new Date(first);d.setDate(d.getDate()+i);return iso(d)})};
const rosterStatus=(r:any)=>r.status==='Pending coordinator review'?'Waiting for coordinator':r.status;

export function FoodingRoster({s,user,onCreate}:any){
 const [records,R]=useState<any[]>([]),[selected,S]=useState<any>(null),[action,A]=useState(''),[error,E]=useState(''),[loading,L]=useState(true),[edit,Ed]=useState<any[]|null>(null),[reviewed,Rv]=useState(false),[saving,Sv]=useState(false);
 async function refresh(){try{R(await api('fooding-rosters'));E('')}catch(x:any){E(x.message||'Could not load weekly rosters.')}finally{L(false)}}
 useEffect(()=>{refresh()},[]);
 async function open(id:number){try{S(await api('fooding-rosters/'+id));A('');Ed(null);Rv(false)}catch(x:any){E(x.message||'Could not open this roster.')}}
 async function download(id:number){try{const res=await fetch('/api/fooding-rosters/'+id+'/xlsx');if(!res.ok){const x=await res.json();throw Error(x.detail||'Could not download the roster.')}const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Weekly-fooding.xlsx';a.click();URL.revokeObjectURL(url)}catch(x:any){E(x.message||'Could not download the roster.')}}
 async function saveAction(d:any){await api('fooding-rosters/'+selected.id+'/action',{action,version:selected.version,note:d.note||'',...(action==='Submit'&&detail?.review_required?{eligibility_reviewed:reviewed}:{})});await refresh();await open(selected.id);A('')}
 const detail=selected?.payload;
 async function saveDays(){Sv(true);E('');try{const before=detail.days;const changed=edit!.filter((d:any,i:number)=>meals.some(([k])=>Boolean(d[k])!==Boolean(before[i][k]))||(d.reason||'')!==(before[i].reason||'')).map((d:any)=>d.date);
  await api('fooding-rosters/'+selected.id+'/edit',{version:selected.version,days:edit,rates:detail.rates,previous_adjustment:selected.adjustment,previous_week:detail.previous_week,adjustment_reason:detail.adjustment_reason,note:detail.account_note,source:selected.source||null,changed_days:Array.from(new Set([...(detail.changed_days||[]),...changed]))});await refresh();await open(selected.id)}catch(x:any){E(x.message||'Could not save the changes.')}finally{Sv(false)}}
 async function nextWeek(){Sv(true);E('');try{const r=await api('fooding-rosters/'+selected.id+'/next-week',{});await refresh();await open(r.id)}catch(x:any){E(x.message||'Could not prepare next week.')}finally{Sv(false)}}
 const confirmable=user?.role==='PCS'&&selected?.pcs===user?.id;
 const signable=user?.role==='Signatory';
 const finance=['Accounts','Signatory'].includes(user?.role);
 return <>
  <section className="rosterIntro"><div className="rosterIntroIcon"><Utensils size={20}/></div><div><h2>Weekly fooding advance</h2><p>One roster covers Monday to Sunday. Meal claims inside regular expenses stay in the separate Meal claims tab.</p></div></section>
  <section className="panel rosterPanel"><div className="panelhead"><div><h2>Roster register</h2><p className="muted">Prepare the meal plan, get the coordinator’s confirmation, then request signatory approval. To work on the whole week at once and to record payments, use the Weekly list tab.</p></div></div>
   {error&&<p className="error" role="alert">{error}</p>}
   {loading?<p className="pad muted">Loading weekly rosters…</p>:records.length?<div className="tablewrap"><table><thead><tr><th>Worker</th><th>ULB · coordinator</th><th>Week</th><th>Meal total</th><th>Adjustment</th><th>Net to request</th><th>Status</th><th></th></tr></thead><tbody>{records.map(r=><tr key={r.id}><td><button className="recordBtn" onClick={()=>open(r.id)}>{r.worker_name}</button></td><td>{r.ulb}<small>{r.coordinator_name||'Coordinator not assigned'}</small></td><td>{shortDate(r.week_start)} – {shortDate(r.week_end)}</td><td>{money(r.gross)}</td><td>{Number(r.adjustment)?money(r.adjustment):'—'}</td><td><b>{money(r.payable)}</b></td><td>{badge(rosterStatus(r))}</td><td><button className="soft" onClick={()=>open(r.id)}>Review</button></td></tr>)}</tbody></table></div>:<Empty icon={CalendarDays} title="No weekly rosters yet" sub={finance?'Prepare a roster for one worker and one Monday–Sunday week. Use the approved meal rates and source.':'A weekly roster for your team will appear here after Accounts prepares it.'} action={finance?<button className="primary" onClick={onCreate}><Plus size={15}/>Prepare first roster</button>:null}/>}
  </section>
  {selected&&<Modal wide title={`${selected.worker_name} · ${selected.ulb}`} sub={`Weekly fooding · ${shortDate(selected.week_start)} to ${shortDate(selected.week_end)} · ${rosterStatus(selected)}`} onClose={()=>S(null)}>
   <div className="pad rosterDetail"><div className="rosterTotals"><div><small>Meal allowance</small><b>{money(selected.gross)}</b></div><div><small>Previous-week adjustment</small><b>{money(selected.adjustment)}</b></div><div><small>Net amount to request</small><b>{money(selected.payable)}</b></div></div>
    <div className="rosterMeta"><div><small>Project coordinator</small><b>{selected.coordinator_name||'Not assigned'}</b></div><div><small>Rate source</small><b>{selected.source_name||'Accounts note'}</b></div><div><small>Decision</small><b>{rosterStatus(selected)}</b></div></div>
    <div className="tablewrap rosterGrid"><table><caption>Meal eligibility by day</caption><thead><tr><th>Date</th>{meals.map(([key,label])=><th key={key}>{label} · {money(detail?.rates?.[key]||'0')}</th>)}<th>Day total</th><th>Day note / change</th></tr></thead><tbody>{(edit||detail?.days||[]).map((d:any,i:number)=><tr key={d.date} className={(detail?.changed_days||[]).includes(d.date)?'changed':''}><td>{shortDate(d.date)}</td>{meals.map(([key])=><td key={key}>{edit?<input type="checkbox" aria-label={key+' '+d.date} checked={Boolean(d[key])} onChange={()=>Ed(edit.map((x,j)=>j===i?{...x,[key]:x[key]?0:1}:x))}/>:d[key]?'Included':'—'}</td>)}<td>{money(meals.reduce((t,[key])=>t+(d[key]?Number(detail.rates[key]||0):0),0))}</td><td>{edit?<input value={d.reason||''} placeholder="Leave, addition, exit…" onChange={e=>Ed(edit.map((x,j)=>j===i?{...x,reason:e.target.value}:x))}/>:d.reason||'—'}</td></tr>)}</tbody></table></div>
    {detail?.review_required&&selected.status==='Draft'&&<p className="rosterNotice">Copied from the previous week's roster. Review leave, additions, exits and meal changes before sending.{detail.rate_change?` Rates changed for: ${detail.rate_change.join(', ')} (confirmed policy).`:''}{(detail.changed_days||[]).length?` Changed days: ${detail.changed_days.map(shortDate).join(', ')}.`:''}</p>}
    {Number(selected.adjustment)>0&&<div className="rec"><b>Previous-week adjustment</b><p>{detail?.previous_week} · {detail?.adjustment_reason}</p><small>Coordinator confirmation: {['Coordinator confirmed','Approved','Paid'].includes(selected.status)?detail?.coordinator_confirmation||'Recorded':'Not confirmed yet'}</small></div>}
    {detail?.account_note&&<p className="muted">Accounts note: {detail.account_note}</p>}
    <div className="rosterActions"><button className="soft" onClick={()=>download(selected.id)}><Download size={15}/>Download approval sheet</button>
     {selected.status==='Draft'&&finance&&(edit?<><button className="primary" disabled={saving} onClick={saveDays}>{saving?'Saving…':'Save day changes'}</button><button className="soft" onClick={()=>Ed(null)}>Cancel edit</button></>:<button className="soft" onClick={()=>Ed(detail.days.map((d:any)=>({...d})))}>Edit days</button>)}
     {finance&&!['Rejected','Cancelled'].includes(selected.status)&&!edit&&<button className="soft" disabled={saving} onClick={nextWeek}><CalendarDays size={15}/>Prepare next week</button>}
     {selected.status==='Draft'&&finance&&<button className="primary" onClick={()=>A('Submit')}>Send to coordinator</button>}
     {selected.status==='Pending coordinator review'&&confirmable&&<button className="primary" onClick={()=>A('Confirm')}>Confirm meal plan</button>}
     {selected.status==='Coordinator confirmed'&&signable&&<button className="primary" onClick={()=>A('Approve')}>Approve weekly roster</button>}
     {['Draft','Pending coordinator review','Coordinator confirmed'].includes(selected.status)&&finance&&<button className="soft" onClick={()=>A('Hold')}>Put on hold</button>}
     {selected.status==='On hold'&&finance&&<button className="soft" onClick={()=>A('Resume')}>Return to draft</button>}
     {['Draft','Pending coordinator review','Coordinator confirmed','On hold'].includes(selected.status)&&finance&&<button className="soft" onClick={()=>A('Reject')}>Reject</button>}
    </div>
    {selected.status==='Approved'&&<p className="rosterNotice">Approved for the weekly fooding advance. No payment has been recorded. After paying, record it on the Weekly list tab.</p>}
    {selected.status==='Coordinator confirmed'&&<p className="muted">The coordinator has checked this roster. A Signatory must approve it before Accounts proceeds to payment.</p>}
    {error&&<p className="error" role="alert">{error}</p>}
   </div>
  </Modal>}
  {selected&&action&&<Modal title={{Submit:'Send roster for review',Confirm:'Confirm this meal plan',Approve:'Approve this weekly roster',Hold:'Put this roster on hold',Resume:'Return roster to draft',Reject:'Reject this roster'}[action]} sub="This records a decision only. It does not send money." onClose={()=>A('')}><Form label={action==='Submit'?'Send to coordinator':action==='Confirm'?'Confirm roster':action==='Approve'?'Approve roster':action} cancel={()=>A('')} onSave={saveAction}>{action==='Confirm'&&Number(selected.adjustment)>0?<Field full name="note" label="Confirm the previous-week attendance or issue" type="textarea"/>:<>{action==='Submit'&&detail?.review_required&&<label className="full check"><input type="checkbox" checked={reviewed} onChange={e=>Rv(e.target.checked)}/> I reviewed leave, additions, exits and meal changes for this week</label>}<Field full name="note" label={action==='Submit'&&detail?.review_required?'What changed from last week (required)':'Decision note'} type="textarea" required={['Hold','Reject'].includes(action)||(action==='Submit'&&Boolean(detail?.review_required))}/></>}</Form></Modal>}
 </>;
}

export function FoodingRosterForm({s,close,finish}:any){
 const people=s.people||[],documents=s.documents||[];
 const [worker,W]=useState(''),[ulb,U]=useState(''),[week,Week]=useState(mondayOf()),[rates,Rate]=useState<any>({breakfast:'',lunch:'',dinner:''}),[days,Days]=useState<any[]>(weekDates(mondayOf()).map(date=>({date,breakfast:false,lunch:false,dinner:false}))),[busy,B]=useState(false),[error,E]=useState('');
 const person=people.find((p:any)=>String(p.id)===worker);
 useEffect(()=>{Days(weekDates(week).map(date=>({date,breakfast:false,lunch:false,dinner:false})))},[week]);
 function toggle(index:number,key:string){Days(days.map((d,i)=>i===index?{...d,[key]:!d[key]}:d))}
 return <Modal wide title="Prepare weekly fooding roster" sub="Create one worker’s Monday–Sunday meal plan. Use the approved rates and record any previous-week adjustment for coordinator confirmation." onClose={close}>
  <Form label={busy?'Saving…':'Save draft roster'} cancel={close} onSave={async d=>{B(true);E('');try{const result=await api('fooding-rosters',{person:d.person,ulb:d.ulb,week_start:d.week_start,days,rates,previous_adjustment:d.previous_adjustment||'0',previous_week:d.previous_week||'',adjustment_reason:d.adjustment_reason||'',source:d.source||'',note:d.account_note||''});await finish(result.id)}catch(x:any){E(x.message||'Could not save the weekly roster.')}finally{B(false)}}}>
   <div className="rosterFormIntro full"><b>Before you start</b><span>Prepare one worker at a time. Additions, leave and meal exclusions are captured day by day. The worker’s regular expense meal claim remains separate.</span></div>
   <Field name="person" label="Worker" options={people.map((p:any)=>[p.id,`${p.name} · ${p.role} · ${p.ulb||'ULB missing'}`])} value={worker} onChange={e=>{W(e.target.value);const p=people.find((x:any)=>String(x.id)===e.target.value);U(p?.ulb||'')}}/>
   <Field name="ulb" label="ULB" value={ulb} onChange={e=>U(e.target.value)} placeholder="Worker’s assigned ULB"/>
   <Field name="week_start" label="Monday · week starting" type="date" value={week} onChange={e=>Week(e.target.value)}/>
   <div className="rosterCoordinator field"><span>Project coordinator</span><b>{person?.pcs?people.find((p:any)=>p.id===person.pcs)?.name||'Assigned coordinator':'No coordinator assigned'}</b></div>
   <div className="rosterRateBox full"><div><h3>Approved daily rates</h3><p>Use the rate for this worker and week. The SOP and sample workbook have different example amounts, so verify the active approved source.</p></div><div className="rosterRates">{meals.map(([key,label])=><Field key={key} label={`${label} rate (₹)`} name={'rate_'+key} type="decimal" required={false} value={rates[key]} onChange={e=>Rate({...rates,[key]:e.target.value})}/>)}</div></div>
   <div className="full"><h3 className="rosterSectionTitle">Eligible meals by day</h3><p className="muted">Check only meals approved for this worker. Leave, absence, native-place exclusions or meal-specific exclusions stay unchecked. Use the note for leave, additions or another exception.</p><div className="tablewrap rosterEditGrid"><table><thead><tr><th>Date</th>{meals.map(([key,label])=><th key={key}>{label}</th>)}<th>Day note / change</th></tr></thead><tbody>{days.map((d,i)=><tr key={d.date}><td>{new Intl.DateTimeFormat('en-IN',{weekday:'short',day:'numeric',month:'short'}).format(dateValue(d.date))}</td>{meals.map(([key,label])=><td key={key}><label className="mealCheck"><input aria-label={`${label} ${d.date}`} type="checkbox" checked={d[key]} onChange={()=>toggle(i,key)}/><span>{d[key]?'Included':'No'}</span></label></td>)}<td><input aria-label={`Note for ${d.date}`} value={d.reason||''} maxLength={250} placeholder="Optional" onChange={e=>Days(days.map((row,j)=>i===j?{...row,reason:e.target.value}:row))}/></td></tr>)}</tbody></table></div></div>
   <div className="linebox full"><h3>Prior-week adjustment · optional</h3><p className="muted">Only enter a reduction after the coordinator confirms last week’s attendance or issue. This never deducts wages or salary.</p><div className="fields"><Field name="previous_week" label="Previous week reference" placeholder="e.g. 16 Nov to 22 Nov" required={false}/><Field name="previous_adjustment" label="Adjustment amount (₹)" type="decimal" initial="0" required={false}/><Field full name="adjustment_reason" label="Reason" type="textarea" required={false}/></div></div>
   <Field full name="source" label="Approved meal-rate source" options={documents.map((d:any)=>[d.id,d.name])} required={false}/>
   <Field full name="account_note" label="Accounts note (required if no rate source selected)" type="textarea" required={false}/>
   {error&&<p className="error full" role="alert">{error}</p>}
  </Form>
 </Modal>;
}
