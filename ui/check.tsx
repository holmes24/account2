import {money,sum} from './lib';

const diff=(a,b)=>a==null||b==null?'—':sum([a,'-'+b]);
export function Checked({line}:any){
 if(!line.checks?.length)return null;
 return <div>{line.checks.map(c=><div className="rec" key={c.id}><strong>Wage source reconciliation</strong><div className="sheetFacts">{[['Supervisor count',c.field_count],['Accounts register count',c.system_count],['Supervisor − Accounts',diff(c.field_count,c.system_count)],['Approved baseline',c.approved_count],['Supervisor rate',c.field_rate],['Accounts rate',c.system_rate],['Applied rate',c.approved_rate],['Accounts gross',money(line.gross)],['Supervisor gross difference',c.field_gross_difference==null?'—':money(c.field_gross_difference)]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v??'—'}</dd></div>)}</div><p>{c.field_key||'Unmatched'} / {c.system_key||'Unmatched'} · {c.confirmation} · {c.reviewer_name}</p></div>)}</div>
}
