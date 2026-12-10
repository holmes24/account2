import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Download, FileSpreadsheet } from 'lucide-react';
import { api, qs } from '../../lib/api';
import { Button, EmptyState, Field, Input, Notice, PageHeader, Panel, Skeleton } from '../../components/ui';

const NAMES: Record<string, [string, string, string]> = {
  'ulb-wage-summary': ['Wages', 'Wage summary by ULB', 'Total wages and plates per ULB and period.'],
  'employee-wage-report': ['Wages', 'Wages by employee', 'What each person earned in the period.'],
  'field-vs-scanify': ['Wages', 'Field counts vs Scanify', 'Where the supervisor and Scanify counts differ.'],
  'fe-work-summary': ['Wages', 'FE work summary', 'FE work records from Scanify.'],
  'fe-wage-register': ['Wages', 'FE wage register', 'FE wages by person and day.'],
  'expense-register': ['Expenses', 'Expense register', 'Every expense line with its status.'],
  'category-expense-summary': ['Expenses', 'Expenses by category', 'Totals per expense category.'],
  'deduction-report': ['Expenses', 'Deductions', 'Proposed and approved deductions with reasons.'],
  'fooding-roster-report': ['Fooding', 'Weekly fooding rosters', 'Meals and amounts per roster.'],
  'advance-register': ['Advances', 'Advance register', 'Advances issued and settled.'],
  'outstanding-advances': ['Advances', 'Outstanding advances', 'Advances not yet settled with bills.'],
  'supervisor-advances-by-pc': ['Advances', 'Supervisor advances by PC', 'Field supervisor advances grouped by coordinator.'],
  'supervisor-advances': ['Advances', 'Supervisor advances', 'Every field supervisor advance.'],
  'payment-register': ['Payments', 'Payment register', 'Company payments recorded.'],
  'allocation-report': ['Payments', 'Payment allocations', 'How each payment was matched to claims.'],
  'outstanding-payables': ['Payments', 'Still to pay', 'Approved amounts not yet paid.'],
  'audit-exceptions': ['Control', 'Audit exceptions', 'Unusual events worth a second look.'],
};

export default function ReportsPage() {
  const { name } = useParams();
  const list = useQuery({ queryKey: ['reports'], queryFn: () => api<string[]>('reports') });
  if (name) return <Report name={name} />;
  const groups = new Map<string, string[]>();
  for (const r of list.data || []) { const g = NAMES[r]?.[0] || 'Other'; groups.set(g, [...(groups.get(g) || []), r]); }
  return (
    <>
      <PageHeader title="Reports" sub="Ready-made reports. Open one to filter it, see it on screen, and download Excel or PDF." />
      {list.isLoading ? <Skeleton /> : list.isError ? <Notice tone="danger">{(list.error as Error).message}</Notice> : (
        <div className="grid-2">
          {[...groups.entries()].map(([g, rs]) => (
            <Panel key={g} flush title={g}>
              {rs.map((r) => (
                <Link key={r} to={'/reports/' + r} className="queue-item" style={{ gridTemplateColumns: 'auto 1fr auto' }}>
                  <span className="type-icon"><FileSpreadsheet size={16} /></span>
                  <span><b>{NAMES[r]?.[1] || r}</b><small>{NAMES[r]?.[2] || ''}</small></span>
                  <ChevronRight size={16} className="faint" />
                </Link>
              ))}
            </Panel>
          ))}
        </div>
      )}
    </>
  );
}

function Report({ name }: { name: string }) {
  const [f, setF] = useState({ start: '', end: '', ulb: '', status: '' });
  const [applied, setApplied] = useState(f);
  const q = useQuery({ queryKey: ['report', name, applied], queryFn: () => api<{ title: string; headers: string[]; rows: (string | number | null)[][] }>(`reports/${name}` + qs({ ...applied, format: 'json' })) });
  const link = (format: string) => `/api/reports/${name}` + qs({ ...applied, format });
  const title = NAMES[name]?.[1] || q.data?.title || name;
  return (
    <>
      <PageHeader crumbs={<Link to="/reports">Reports</Link>} title={title} sub={NAMES[name]?.[2]}
        actions={<><a className="btn" href={link('xlsx')}><FileSpreadsheet size={16} />Excel</a><a className="btn" href={link('pdf')} target="_blank" rel="noopener"><Download size={16} />PDF</a></>} />
      <Panel>
        <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); setApplied(f); }}>
          <Field label="From">{(i) => <Input id={i} type="date" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} />}</Field>
          <Field label="To">{(i) => <Input id={i} type="date" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} />}</Field>
          <Field label="ULB">{(i) => <Input id={i} value={f.ulb} onChange={(e) => setF({ ...f, ulb: e.target.value })} placeholder="All ULBs" />}</Field>
          <Button type="submit" variant="primary">Apply</Button>
        </form>
      </Panel>
      <section className="panel">
        {q.isLoading ? <Skeleton rows={6} /> : q.isError ? <div className="panel-body"><Notice tone="danger">{(q.error as Error).message}</Notice></div> : !q.data?.rows.length ? <EmptyState title="No rows for these filters" /> : (
          <div className="table-wrap">
            <table className="dt" aria-label={title}>
              <thead><tr>{q.data.headers.map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>{q.data.rows.slice(0, 500).map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={/^-?\d+(\.\d+)?$/.test(String(c ?? '')) ? 'num' : ''}>{c ?? ''}</td>)}</tr>)}</tbody>
            </table>
            {q.data.rows.length > 500 && <p className="pager">Showing the first 500 of {q.data.rows.length} rows. Download Excel for all of them.</p>}
          </div>
        )}
      </section>
    </>
  );
}
