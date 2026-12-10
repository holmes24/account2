import React,{useState} from 'react';
import {Plus,Pencil} from 'lucide-react';
import {api,Modal} from './lib';
import {DataTable,useLoad,ErrorText,Busy,L} from './workbench';

/* PCs and field supervisors are typed in by hand until an app is connected. Each gets a fixed ID
   (PC-0001, FS-0001) so they can be matched with the other app later. */

export function PersonDialog({kind,x,close,saved}:any){
 const pc=kind==='pc';
 const [opts]=useLoad<any>('supervisor-expenses/options',[]);
 const [f,F]=useState<any>({name:'',phone:'',ulb:'',pc_name:'',...(x||{})});
 const [err,E]=useState(''),[busy,B]=useState(false);
 const save=async()=>{
  E('');
  if(!f.name.trim()){E(pc?"Enter the PC's name.":"Enter the field supervisor's name.");return}
  if(!pc&&!f.pc_name.trim()){E('Choose or type the PC this field supervisor works under.');return}
  B(true);
  try{
   const body=pc?{name:f.name,phone:f.phone,ulb:f.ulb}:{name:f.name,phone:f.phone,ulb:f.ulb,pc_name:f.pc_name};
   const r=await api('supervisor-expenses/'+(pc?'pcs':'supervisors')+(x?.id?'/'+x.id:''),body);
   saved({...r,ulb:f.ulb});
  }catch(e:any){E(e.message)}finally{B(false)}
 };
 const title=x?.id?`Edit ${x.name} (${x.code})`:pc?'Add a Project Coordinator (PC)':'Add a field supervisor';
 return <Modal title={title} sub={x?.id?'Changes apply everywhere this person is shown. Their ID stays the same.':'An ID is given automatically and never changes.'} onClose={close}>
  <div className="pad" onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();save()}}}>
   <div className="fields">
    <L label="Name"><input autoFocus value={f.name} onChange={e=>F({...f,name:e.target.value})}/></L>
    <L label="Contact number (optional)"><input value={f.phone} inputMode="tel" onChange={e=>F({...f,phone:e.target.value})}/></L>
    <L label="ULB (optional)"><input list="team-ulbs" value={f.ulb} onChange={e=>F({...f,ulb:e.target.value})} placeholder="Select or type"/></L>
    {!pc&&<L label="Project Coordinator (PC)"><input list="team-pcs" value={f.pc_name} onChange={e=>F({...f,pc_name:e.target.value})} placeholder="Select or type a new PC"/></L>}
   </div>
   <datalist id="team-ulbs">{(opts?.ulbs||[]).map((v:string)=><option key={v}>{v}</option>)}</datalist>
   <datalist id="team-pcs">{(opts?.pcs||[]).map((v:string)=><option key={v}>{v}</option>)}</datalist>
   {!pc&&<p className="muted small">Typing a PC who is not in the list adds them as a new PC.</p>}
   <ErrorText e={err}/>
  </div>
  <footer><button type="button" className="soft" onClick={close}>Cancel</button><button type="button" className="primary" disabled={busy} onClick={save}>{busy?'Saving…':'Save'}</button></footer>
 </Modal>;
}

export function FieldTeam({close,changed,canWrite}:any){
 const [arch,Ar]=useState(false);
 const [pcs,e1,loadPcs]=useLoad<any>('supervisor-expenses/pcs'+(arch?'?archived=true':''),[arch]);
 const [sups,e2,loadSups]=useLoad<any>('supervisor-expenses/supervisors'+(arch?'?archived=true':''),[arch]);
 const [d,D]=useState<any>(null);
 const done=async()=>{D(null);await Promise.all([loadPcs(),loadSups()]);changed&&changed()};
 const actions=(kind:string)=>(r:any)=>canWrite?<span className="row gap"><button className="textbtn small" onClick={()=>D({kind,x:r})}><Pencil size={12}/>Edit</button><Busy cls="textbtn small" label={r.archived?'Bring back':'Remove from lists'} run={async()=>{await api(`supervisor-expenses/${kind==='pc'?'pcs':'supervisors'}/${r.id}`,{archived:!r.archived});await done()}}/></span>:null;
 return <Modal title="PCs and field supervisors" sub="Typed in by hand for now. Each person gets an ID that never changes, so they can be matched with another app later." onClose={close} wide>
  <div className="pad">
   <ErrorText e={e1||e2}/>
   <div className="row gap">{canWrite&&<><button className="primary" onClick={()=>D({kind:'fs'})}><Plus size={14}/>Add field supervisor</button><button className="soft" onClick={()=>D({kind:'pc'})}><Plus size={14}/>Add PC</button></>}<label className="small"><input type="checkbox" checked={arch} onChange={e=>Ar(e.target.checked)}/> Also show people removed from the lists</label></div>
   <h3 className="mt">Field supervisors</h3>
   <DataTable rows={sups?.items||[]} cols={[{key:'code',label:'ID'},{key:'name',label:'Name',render:(r:any)=><>{r.name}{r.archived&&<small>Removed from lists</small>}</>},{key:'phone',label:'Contact',render:(r:any)=>r.phone||'—'},{key:'ulb',label:'ULB',render:(r:any)=>r.ulb||'—'},{key:'pc_name',label:'PC',render:(r:any)=>r.pc_name||'—'},{key:'sheets',label:'Expense sheets',num:true},
    {key:'actions',label:'',render:actions('fs')}]} empty="No field supervisors yet. Press “Add field supervisor”."/>
   <h3 className="mt">Project Coordinators (PCs)</h3>
   <DataTable rows={pcs?.items||[]} cols={[{key:'code',label:'ID'},{key:'name',label:'Name',render:(r:any)=><>{r.name}{r.archived&&<small>Removed from lists</small>}</>},{key:'phone',label:'Contact',render:(r:any)=>r.phone||'—'},{key:'ulb',label:'ULB',render:(r:any)=>r.ulb||'—'},{key:'supervisors',label:'Field supervisors',num:true},
    {key:'actions',label:'',render:actions('pc')}]} empty="No PCs yet. Press “Add PC”."/>
  </div>
  {d&&<PersonDialog kind={d.kind} x={d.x?{...d.x}:null} close={()=>D(null)} saved={done}/>}
 </Modal>;
}
