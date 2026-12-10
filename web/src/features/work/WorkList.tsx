import { useQuery, keepPreviousData } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router';
import { AlertTriangle, Search } from 'lucide-react';
import { api, qs } from '../../lib/api';
import { inr, period } from '../../lib/format';
import type { Page, WorkItem } from '../../lib/types';
import { recordPath } from '../../lib/records';
import { DataTable, type Column } from '../../components/DataTable';
import { Input, StatusBadge, Tabs } from '../../components/ui';

export const SIZE = 50;

/** Server-paged list of records. Search, tab and page live in the URL so a view can be bookmarked or shared. */
export function WorkList({ type, tabs, emptyText, defaultTab = '' }: {
  type?: string; tabs: { key: string; label: string }[]; showType?: boolean; emptyText: string; defaultTab?: string;
}) {
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const tab = params.get('tab') ?? defaultTab;
  const q = params.get('q') ?? '';
  const pageNo = Number(params.get('page') || 1);
  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) (v ? next.set(k, v) : next.delete(k));
    if (!('page' in patch)) next.delete('page');
    setParams(next, { replace: true });
  };
  const list = useQuery({
    queryKey: ['work', type, tab, q, pageNo],
    queryFn: () => api<Page<WorkItem>>('v1/work' + qs({ type, tab: tab === 'mine' ? '' : tab, mine: tab === 'mine', q, page: pageNo, size: SIZE })),
    placeholderData: keepPreviousData,
  });
  const cols: Column<WorkItem>[] = [
    {
      key: 'title', label: 'Record', primary: true,
      render: (r) => (
        <div className="primary-cell"><b>{r.who || r.title}</b><small>{r.title}{r.ulb && r.ulb !== r.who ? ' · ' + r.ulb : ''}</small></div>
      ),
    },
    { key: 'period', label: 'Period', render: (r) => period(r.period_from, r.period_to) },
    { key: 'amount', label: 'Amount', num: true, render: (r) => inr(r.amount) },
    { key: 'status', label: 'Status', render: (r) => <StatusBadge status={r.status} title={r.raw_status} /> },
    {
      key: 'next', label: 'Next step',
      render: (r) => (
        <span className="row" style={{ gap: 6 }}>
          {r.problems > 0 && <span className="flag" title="Problems to fix or check"><AlertTriangle size={13} />{r.problems}</span>}
          <span className="muted">{r.waiting_on ? (r.waiting_on === 'Payment' ? 'To pay' : 'With ' + r.waiting_on) : '—'}</span>
        </span>
      ),
    },
  ];
  return (
    <section className="panel">
      <div style={{ padding: '0 16px' }}>
        <Tabs items={tabs} active={tab} onChange={(k) => set({ tab: k })} />
      </div>
      <div className="toolbar">
        <div className="input-group">
          <Search size={16} />
          <Input aria-label="Search this list" placeholder="Search name, ULB, number…" defaultValue={q}
            onChange={(e) => { const v = e.target.value; window.clearTimeout((window as unknown as { _wl?: number })._wl); (window as unknown as { _wl?: number })._wl = window.setTimeout(() => set({ q: v }), 250); }} />
        </div>
        <span className="muted small">{list.data ? `${list.data.total} record${list.data.total === 1 ? '' : 's'}` : ''}</span>
      </div>
      <DataTable label="Records" rows={list.data?.items} loading={list.isLoading} cols={cols} rowKey={(r) => r.key}
        onRow={(r) => nav(recordPath(r.type, r.id))} empty={q ? `Nothing matches “${q}”` : emptyText}
        emptySub={q ? 'Try a shorter search, or another tab.' : undefined}
        page={list.data?.page} size={list.data?.size} total={list.data?.total} onPage={(p) => set({ page: String(p) })} />
    </section>
  );
}
