import{c as l,q as i,j as e,a1 as b,Y as h,E as p}from"./index--beGpkYp.js";import{D as y}from"./download-Dh_4knaT.js";/**
 * @license lucide-react v0.468.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const v=l("FileText",[["path",{d:"M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z",key:"1rqfz7"}],["path",{d:"M14 2v4a2 2 0 0 0 2 2h4",key:"tnqrlb"}],["path",{d:"M10 9H8",key:"b1mrlr"}],["path",{d:"M16 13H8",key:"t4e002"}],["path",{d:"M16 17H8",key:"z1uh3a"}]]);/**
 * @license lucide-react v0.468.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const k=l("RotateCw",[["path",{d:"M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8",key:"1p45f6"}],["path",{d:"M21 3v5h-5",key:"1q7to0"}]]);/**
 * @license lucide-react v0.468.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const w=l("ZoomIn",[["circle",{cx:"11",cy:"11",r:"8",key:"4ej97u"}],["line",{x1:"21",x2:"16.65",y1:"21",y2:"16.65",key:"13gj7c"}],["line",{x1:"11",x2:"11",y1:"8",y2:"14",key:"1vmskp"}],["line",{x1:"8",x2:"14",y1:"11",y2:"11",key:"durymu"}]]);/**
 * @license lucide-react v0.468.0 - ISC
 *
 * This source code is licensed under the ISC license.
 * See the LICENSE file in the root directory of this source tree.
 */const z=l("ZoomOut",[["circle",{cx:"11",cy:"11",r:"8",key:"4ej97u"}],["line",{x1:"21",x2:"16.65",y1:"21",y2:"16.65",key:"13gj7c"}],["line",{x1:"8",x2:"14",y1:"11",y2:"11",key:"durymu"}]]),r=n=>{const s=n.toLowerCase();return/\.(png|jpe?g|webp|gif)$/.test(s)?"image":s.endsWith(".pdf")?"pdf":/\.(txt|csv)$/.test(s)?"text":"other"};function N({files:n,title:s="Original document"}){const[m,g]=i.useState(0),[x,o]=i.useState(1),[d,u]=i.useState(0),[j,c]=i.useState(null),t=n[m];return i.useEffect(()=>{o(1),u(0),c(null),t&&r(t.name)==="text"&&fetch(t.url,{credentials:"same-origin"}).then(a=>a.text()).then(c).catch(()=>c("Could not open this file."))},[t]),e.jsxs("section",{className:"panel viewer","aria-label":s,children:[e.jsxs("div",{className:"panel-head",children:[n.length>1?e.jsx(b,{"aria-label":"Choose document",value:m,onChange:a=>g(Number(a.target.value)),children:n.map((a,f)=>e.jsxs("option",{value:f,children:[a.label?`${a.label}: `:"",a.name]},a.id))}):e.jsxs("b",{className:"row",style:{gap:6,minWidth:0},children:[e.jsx(v,{size:15}),e.jsx("span",{style:{overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap"},children:t?(t.label?`${t.label}: `:"")+t.name:s})]}),t&&e.jsxs("div",{className:"row",style:{gap:2},children:[r(t.name)==="image"&&e.jsxs(e.Fragment,{children:[e.jsx(h,{variant:"ghost",size:"sm","aria-label":"Zoom out",onClick:()=>o(a=>Math.max(.25,a-.25)),icon:e.jsx(z,{size:15})}),e.jsx(h,{variant:"ghost",size:"sm","aria-label":"Zoom in",onClick:()=>o(a=>Math.min(4,a+.25)),icon:e.jsx(w,{size:15})}),e.jsx(h,{variant:"ghost",size:"sm","aria-label":"Rotate",onClick:()=>u(a=>(a+90)%360),icon:e.jsx(k,{size:15})})]}),e.jsx("a",{className:"btn ghost sm",href:t.url,target:"_blank",rel:"noopener","aria-label":"Open or download the original",children:e.jsx(y,{size:15})})]})]}),e.jsx("div",{className:"viewer-stage",children:t?r(t.name)==="image"?e.jsx("img",{src:t.url,alt:"Original: "+t.name,style:{transform:`scale(${x}) rotate(${d}deg)`,maxWidth:x===1&&d%180===0?"100%":void 0}}):r(t.name)==="pdf"?e.jsx("iframe",{title:"Original: "+t.name,src:t.url}):r(t.name)==="text"?e.jsx("pre",{children:j??"Opening…"}):e.jsx(p,{title:"Preview not available",sub:"Spreadsheets and other files open in their own program.",action:e.jsxs("a",{className:"btn",href:t.url,target:"_blank",rel:"noopener",children:[e.jsx(y,{size:15}),"Open the original"]})}):e.jsx(p,{title:"No original file",sub:"This record was typed in. Attach the source file in the classic view if one exists."})})]})}export{N as F};
