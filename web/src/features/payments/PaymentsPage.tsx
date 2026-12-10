import { useQuery, keepPreviousData } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router';
import { Search } from 'lucide-react';
import { api, qs } from '../../lib/api';
import { date, inr, period } from '../../lib/format';
import type { LedgerEntry, Page, Payable } from '../../lib/types';
import { recordPath } from '../../lib/records';
import { useSession } from '../../app/session';
import { DataTable } from '../../components/DataTable';
import { Button, Input, Kpi, Notice, PageHeader, Select, StatusBadge, Tabs } from '../../components/ui';

/** One payment ledger for every record type, and one list of everything approved and not yet paid. */
export default function PaymentsPage() {
  const { finance } = useSession();
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'topay';
  const set = (patch: Record<string, string>) => { const n = new URLSearchParams(params); for (const [k, v] of Object.entries(patch)) (v ? n.set(k, v) : n.delete(k)); if (!('page' in patch)) n.delete('page'); setParams(n, { replace: true }); };
  if (!finance) return <Notice>Payments are visible to Accounts and Signatory logins.</Notice>;
  return (
    <>
      <PageHeader title="Payments" sub="Approval never pays anyone. A payment is recorded here only after the money has actually moved, with its bank reference (UTR)." />
      <Tabs items={[{ key: 'topay', label: 'Still to pay' }, { key: 'ledger', label: 'Ledger: everything paid' }]} active={tab} onChange={(k) => set({ tab: k })} />
      {tab === 'ledger' ? <Ledger params={params} set={set} /> : <ToPay />}
    </>
  );
}

function ToPay() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['payables'], queryFn: () => api<Payable[]>('v1/payables') });
  const open = (q.data || []).filter((p) => p.state !== 'Paid');
  const totals = useQuery({ queryKey: ['home'], queryFn: () => api<{ metrics: { key: string; value: string }[] }>('v1/home') });
  const payable = totals.data?.metrics.find((m) => m.key === 'approved_payable')?.value;
  return (
    <>
      <div className="kpis">
        <Kpi label="Approved, still to pay" value={inr(payable ?? null)} tone="accent" />
        <Kpi label="Records to pay" value={String(open.length)} />
        <Kpi label="Part paid" value={String(open.filter((p) => p.state === 'Part paid').length)} tone={open.some((p) => p.state === 'Part paid') ? 'warn' : undefined} />
      </div>
      <section className="panel">
        <DataTable label="Approved records still to pay" rows={open} loading={q.isLoading} rowKey={(p) => p.key} empty="Nothing approved is waiting for payment"
          onRow={(p) => nav(recordPath(p.type, p.id))}
          cols={[
            { key: 'who', label: 'Pay to / for', primary: true, render: (p) => <div className="primary-cell"><b>{p.who}</b><small>{p.title}</small></div> },
            { key: 'period', label: 'Period', render: (p) => period(p.period_from, p.period_to) },
            { key: 'approved', label: 'Approved', num: true, render: (p) => inr(p.approved) },
            { key: 'paid', label: 'Paid', num: true, render: (p) => inr(p.paid) },
            { key: 'left', label: 'Still to pay', num: true, render: (p) => <b>{inr(p.left)}</b> },
            { key: 'state', label: 'Status', render: (p) => <StatusBadge status={p.state} /> },
            { key: 'go', label: '', render: (p) => (p.type === 'wage' || p.type === 'expense') ? <Button size="sm" variant="primary" onClick={(e) => { e.stopPropagation(); nav(`/payments/pay/${p.type}/${p.id}`); }}>Record payment</Button> : <span className="muted small">Allocate in classic view</span> },
          ]} />
      </section>
    </>
  );
}

function Ledger({ params, set }: { params: URLSearchParams; set: (p: Record<string, string>) => void }) {
  const nav = useNavigate();
  const q = params.get('q') || '';
  const kind = params.get('kind') || '';
  const page = Number(params.get('page') || 1);
  const list = useQuery({ queryKey: ['ledger', q, kind, page], queryFn: () => api<Page<LedgerEntry>>('v1/ledger' + qs({ q, kind, page, size: 50 })), placeholderData: keepPreviousData });
  const total = useQuery({ queryKey: ['ledger-total', q, kind], queryFn: () => api<{ total: string; count: number; kinds: string[] }>('v1/ledger/total' + qs({ q, kind })) });
  return (
    <section className="panel">
      <div className="toolbar">
        <div className="input-group">
          <Search size={16} />
          <Input aria-label="Search payments" placeholder="Name, UTR, ULB…" defaultValue={q} onChange={(e) => { const v = e.target.value; clearTimeout((window as unknown as { _lg?: number })._lg); (window as unknown as { _lg?: number })._lg = window.setTimeout(() => set({ q: v }), 250); }} />
        </div>
        <Select aria-label="Payment type" value={kind} onChange={(e) => set({ kind: e.target.value })} style={{ width: 'auto' }}>
          <option value="">All payment types</option>
          {['Wage payment', 'Supervisor expense payment', 'Advance issued', 'Bank payment', 'Company QR', 'Employee paid'].map((k) => <option key={k}>{k}</option>)}
        </Select>
        <span className="muted small" style={{ marginLeft: 'auto' }}>{total.data ? `${total.data.count} live payments · ${inr(total.data.total)}` : ''}</span>
      </div>
      <DataTable label="Payment ledger" rows={list.data?.items} loading={list.isLoading} rowKey={(e) => e.key} empty="No payments recorded yet"
        onRow={(e) => e.record_type && e.record_id ? nav(recordPath(e.record_type, e.record_id)) : undefined}
        footer page={list.data?.page} size={list.data?.size} total={list.data?.total} onPage={(p) => set({ page: String(p) })}
        cols={[
          { key: 'date', label: 'Paid on', render: (e) => date(e.date), footer: 'Total (live payments)' },
          { key: 'to', label: 'Paid to', primary: true, render: (e) => <div className="primary-cell"><b>{e.paid_to}</b><small>{e.kind}{e.record_title ? ' · ' + e.record_title : ''}</small></div> },
          { key: 'ref', label: 'Reference (UTR)', render: (e) => <code>{e.reference}</code> },
          { key: 'from', label: 'Paid from', render: (e) => e.paid_from || '—' },
          { key: 'amount', label: 'Amount', num: true, render: (e) => e.reversed ? <s title={e.reverse_reason}>{inr(e.amount)}</s> : inr(e.amount), footer: inr(total.data?.total ?? null) },
          { key: 'state', label: 'Status', render: (e) => e.reversed ? <StatusBadge status="Rejected" title={e.reverse_reason} /> : <StatusBadge status="Paid" /> },
        ]} />
    </section>
  );
}
