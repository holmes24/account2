import React,{useEffect,useRef,useState} from 'react';
import {Search,ChevronRight,X} from 'lucide-react';

type Destination={page:string,title:string,tab?:string,group:string};
export function PageFinder({pages,go}:{pages:Destination[],go:(page:string,tab?:string)=>void}){
 const dialog=useRef<HTMLDialogElement>(null);
 const [query,search]=useState(''),[index,select]=useState(0);
 const words=query.trim().toLowerCase().split(/\s+/);
 const results=pages.filter(p=>words.every(word=>(p.title+' '+p.group+' '+p.page).toLowerCase().includes(word)));
 function open(){
  if(!dialog.current||document.querySelector('dialog[open],.veil,[role="dialog"]'))return;
  search('');select(0);dialog.current.showModal();dialog.current.querySelector('input')?.focus();
 }
 useEffect(()=>{
  function shortcut(e:KeyboardEvent){
   if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!e.altKey&&!e.shiftKey){
    if(document.querySelector('.veil,[role="dialog"]'))return;
    e.preventDefault();open();
   }
  }
  window.addEventListener('keydown',shortcut);
  return ()=>window.removeEventListener('keydown',shortcut);
 },[]);
 useEffect(()=>{dialog.current?.querySelector('[aria-selected=true]')?.scrollIntoView({block:'nearest'})},[query,index]);
 function jump(p:Destination){dialog.current?.close();go(p.page,p.tab)}
 return <>
  <button className="find-page" title="Find a page" aria-keyshortcuts="Control+k Meta+k" aria-haspopup="dialog" onClick={open}><Search size={16}/><span>Find a page</span><kbd aria-hidden="true"/></button>
  <dialog className="page-finder" ref={dialog} aria-label="Find a page" onClick={e=>{if(e.target===dialog.current)dialog.current.close()}}>
   <div className="finder-head"><Search size={18}/><input role="combobox" aria-label="Search pages" aria-expanded="true" aria-controls="page-results" aria-activedescendant={results[index]?'dest-'+index:undefined}
    placeholder="Search pages and tabs" value={query} onChange={e=>{search(e.target.value);select(0)}}
    onKeyDown={e=>{
     if(!results.length)return;
     if(e.key==='Enter'){e.preventDefault();jump(results[index]||results[0])}
     if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();select((index+(e.key==='ArrowDown'?1:-1)+results.length)%results.length)}
    }}/><button className="iconbtn" aria-label="Close page finder" onClick={()=>dialog.current?.close()}><X size={18}/></button></div>
   <div id="page-results" role="listbox" aria-label="Pages">
    {results.map((p,i)=><button type="button" role="option" key={p.page+'-'+p.tab} id={'dest-'+i} aria-selected={index===i} tabIndex={-1} onClick={()=>jump(p)}>
     <strong>{p.title}</strong><small>{p.group}</small><ChevronRight size={16}/></button>)}
    {!results.length&&<p role="status" className="pad">No matching pages. Try a shorter name.</p>}
   </div>
  </dialog>
 </>
}
