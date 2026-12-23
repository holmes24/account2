import { useState } from 'react';
import { useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileSpreadsheet } from 'lucide-react';
import { api, classic } from '../../lib/api';
import { inr, period } from '../../lib/format';
import type { Status } from '../../lib/types';
import { useSession } from '../../app/session';
import { Fact, RecordLayout, docFile } from '../../components/RecordLayout';
import { ConfirmDialog, useToast } from '../../components/overlay';
import { Button, Notice, Panel, Skeleton, StatusBadge } from '../../components/ui';

interface Roster {
  id: number; person: number; pcs: number | null; week_start: string; week_end: string; status: string; gross: string; adjustment: string; payable: string; version: number;
  worker_name: string; coordinator_name?: string; reviewer_name?: string; source: number | null; source_name?: string; note: string; created: string;
  payload: { days?: { date: string; breakfast?: boolean; lunch?: boolean; dinner?: boolean; note?: string }[]; rate_source?: string; review_required?: boolean; [k: string]: unknown };
}
const STATUS: Record<string, Status> = { Draft: 'Draft', 'Pending coordinator review': 'Submitted', 'Coordinator confirmed': 'Verified', Approved: 'Approved', 'On hold': 'Held', Rejected: 'Rejected', Paid: 'Paid', Cancelled: 'Closed' };
type Act = { action: 'Submit' | 'Confirm' | 'Approve' | 'Hold' | 'Resume' | 'Reject'; label: string; required: boolean; tone?: 'danger' };

export default function FoodingRecord() {
  const id = Number(useParams().id);
  const { user, finance, signatory } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ['fooding', id], queryFn: () => api<Roster>('fooding-rosters/' + id) });
  const [act, setAct] = useState<Act | null>(null);
  if (q.isLoading) return <div className="panel"><Skeleton rows={8} /></div>;
  if (q.isError || !q.data) return <Notice tone="danger" title="This roster could not open">{(q.error as Error)?.message}</Notice>;
  const r = q.data;
  const status = STATUS[r.status] ?? 'Draft';
  const acts: Act[] = [];
  if (finance && r.status === 'Draft' && !r.payload.review_required) acts.push({ action: 'Submit', label: 'Send to coordinator', required: false });
  if (user.role === 'PCS' && r.pcs === user.id && r.status === 'Pending coordinator review') acts.push({ action: 'Confirm', label: 'Confirm attendance', required: Number(r.adjustment) > 0 });
  if (signatory && r.status === 'Coordinator confirmed') acts.push({ action: 'Approve', label: 'Approve', required: false });
  if (finance && ['Draft', 'Pending coordinator review', 'Coordinator confirmed'].includes(r.status)) acts.push({ action: 'Hold', label: 'Hold', required: true });
  if (finance && r.status === 'On hold') acts.push({ action: 'Resume', label: 'Resume', required: false });
  if (finance && ['Draft', 'Pending coordinator review', 'Coordinator confirmed', 'On hold'].includes(r.status)) acts.push({ action: 'Reject', label: 'Reject', required: true, tone: 'danger' });
  const primary = acts.find((a) => ['Submit', 'Confirm', 'Approve', 'Resume'].includes(a.action));
  const days = r.payload.days || [];
  return (
    <>
      <RecordLayout crumbs={[{ label: 'Work', to: '/work/fooding' }, { label: 'Fooding', to: '/work/fooding' }]}
        title={`Weekly fooding · ${r.worker_name}`} sub={<>FR-{String(r.id).padStart(5, '0')} · {period(r.week_start, r.week_end)} · <StatusBadge status={status} title={r.status} /></>}
        status={status} files={docFile(r.source, r.source_name || 'Rate source', 'Rate source')} history={[{ event: 'Created', time: r.created }]}
        headerActions={<a className="btn" href={`/api/fooding-rosters/${r.id}/xlsx`}><FileSpreadsheet size={16} />Excel</a>}
        facts={<>
          <Fact label="Payable"><b className="num" style={{ fontSize: 20 }}>{inr(r.payable)}</b></Fact>
          <Fact label="Meals value">{inr(r.gross)}</Fact>
          <Fact label="Previous-week adjustment">{inr(r.adjustment)}</Fact>
          <Fact label="Coordinator">{r.coordinator_name || '—'}</Fact>
        </>}
        why={r.payload.review_required ? 'Copied from last week: review it in the classic view before sending.' : undefined}
        actions={<>
          {acts.filter((a) => a !== primary).map((a) => <Button key={a.action} variant={a.tone === 'danger' ? 'danger' : 'default'} onClick={() => setAct(a)}>{a.label}</Button>)}
          {primary && <Button variant="primary" onClick={() => setAct(primary)}>{primary.label}</Button>}
        </>}>
        {days.length > 0 && (
          <Panel flush title="Meals by day">
            <table className="dt cards" aria-label="Meals by day">
              <thead><tr><th>Day</th><th>Breakfast</th><th>Lunch</th><th>Dinner</th><th>Note</th></tr></thead>
              <tbody>{days.map((d) => <tr key={d.date}><td data-label="Day">{d.date}</td><td data-label="Breakfast">{d.breakfast ? 'Yes' : '—'}</td><td data-label="Lunch">{d.lunch ? 'Yes' : '—'}</td><td data-label="Dinner">{d.dinner ? 'Yes' : '—'}</td><td data-label="Note">{d.note || ''}</td></tr>)}</tbody>
            </table>
          </Panel>
        )}
        <p className="muted small">Meals and rates are edited in the <a href={classic('Fooding')}>classic view</a>.</p>
      </RecordLayout>
      {act && <ConfirmDialog title={act.label} confirmLabel={act.label} tone={act.tone === 'danger' ? 'danger' : 'primary'} note noteRequired={act.required} noteLabel={act.required ? 'Reason' : 'Note'}
        onClose={() => setAct(null)} onConfirm={async (note) => { await api(`fooding-rosters/${r.id}/action`, { action: act.action, version: r.version, note }); await qc.invalidateQueries(); toast(`${act.label}: done.`); }} />}
    </>
  );
}
