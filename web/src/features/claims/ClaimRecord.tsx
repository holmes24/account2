import { useState } from 'react';
import { useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, classic } from '../../lib/api';
import { date, inr, period } from '../../lib/format';
import type { Status } from '../../lib/types';
import { useSession } from '../../app/session';
import { Fact, RecordLayout } from '../../components/RecordLayout';
import { ConfirmDialog, useToast } from '../../components/overlay';
import { Button, Notice, Panel, Skeleton, StatusBadge } from '../../components/ui';

interface Claim {
  id: number; kind: string; title: string; stage: string; ulb: string; start: string; end: string; version: number; employee_name?: string;
  gross: string; deductions: string; approved_net: string; balance: string; payable: string; hold_amount: string;
  lines: { id: number; date: string; category: string; description: string; qty: string; unit_rate: string; gross: string; allowed: string | null; basis: string; source: string; locator: string }[];
  evidence: { id: number; name: string }[];
  flags: string[];
  payments: { type: string; date: string; ref: string; amount: string }[];
  history: { event: string; detail: string; time: string; name: string | null }[];
}

type Act = { action: 'Verify' | 'Approve' | 'Hold' | 'Resume' | 'Reject'; label: string; tone?: 'danger'; required: boolean; sub: string };
const STAGE: Record<string, Status> = { Submitted: 'Submitted', Verified: 'Verified', Approved: 'Approved', 'On hold': 'Held', Paid: 'Paid', Rejected: 'Rejected', 'Recovery due': 'Approved' };

export default function ClaimRecord() {
  const id = Number(useParams().id);
  const { finance, signatory } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ['claim', id], queryFn: () => api<Claim>('claims/' + id) });
  const [act, setAct] = useState<Act | null>(null);
  if (q.isLoading) return <div className="panel"><Skeleton rows={8} /></div>;
  if (q.isError || !q.data) return <Notice tone="danger" title="This claim could not open">{(q.error as Error)?.message}</Notice>;
  const c = q.data;
  const status = STAGE[c.stage] ?? 'Draft';
  const acts: Act[] = [];
  if (finance && c.stage === 'Submitted') acts.push({ action: 'Verify', label: 'Mark verified', required: c.flags.length > 0, sub: c.flags.length ? 'Explain how the flagged items were resolved.' : 'A Signatory approves it next.' });
  if (signatory && c.stage === 'Verified') acts.push({ action: 'Approve', label: 'Approve', required: c.flags.length > 0, sub: 'Approval does not pay anyone.' });
  if (finance && ['Submitted', 'Verified'].includes(c.stage)) acts.push({ action: 'Hold', label: 'Hold', required: true, sub: 'The claim waits until someone resumes it.' });
  if (finance && c.stage === 'On hold') acts.push({ action: 'Resume', label: 'Resume', required: false, sub: 'Back to Submitted.' });
  if (finance && ['Submitted', 'Verified', 'On hold'].includes(c.stage)) acts.push({ action: 'Reject', label: 'Reject', tone: 'danger', required: true, sub: 'Rejected claims are kept in the records.' });
  const primary = acts.find((a) => ['Verify', 'Approve', 'Resume'].includes(a.action));
  const files = c.evidence.map((d) => ({ id: d.id, name: d.name, label: 'Evidence', url: `/api/documents/${d.id}/original` }));
  return (
    <>
      <RecordLayout
        crumbs={[{ label: 'Work', to: '/work/wages' }, { label: c.kind, to: c.kind === 'Wages' ? '/work/wages' : '/work/expenses' }]}
        title={c.title} sub={<>FL-{String(c.id).padStart(5, '0')} · {c.employee_name || ''} · {c.ulb} · {period(c.start, c.end)} · <StatusBadge status={status} title={c.stage} /></>}
        status={status} files={files} history={c.history.map((h) => ({ event: h.event, detail: h.detail, time: h.time, who: h.name }))}
        facts={<>
          <Fact label="Claimed"><b className="num" style={{ fontSize: 20 }}>{inr(c.gross)}</b></Fact>
          <Fact label="Approved deductions">{inr(c.deductions)}</Fact>
          <Fact label="On hold">{inr(c.hold_amount)}</Fact>
          <Fact label="Still payable">{inr(c.payable ?? c.balance)}</Fact>
        </>}
        why={c.flags[0]}
        actions={<>
          {acts.filter((a) => a !== primary).map((a) => <Button key={a.action} variant={a.tone === 'danger' ? 'danger' : 'default'} onClick={() => setAct(a)}>{a.label}</Button>)}
          {primary && <Button variant="primary" onClick={() => setAct(primary)}>{primary.label}</Button>}
        </>}>
        {c.flags.length > 0 && <Notice tone="warn" title="Check these"><ul>{c.flags.map((f) => <li key={f}>{f}</li>)}</ul></Notice>}
        <Panel flush title="Lines">
          <div className="table-wrap" style={{ maxHeight: 'none' }} tabIndex={0}>
            <table className="dt cards" aria-label="Claim lines">
              <thead><tr><th>Date</th><th>Category</th><th>Details</th><th className="num">Qty × rate</th><th className="num">Amount</th><th className="num">Rate card allows</th></tr></thead>
              <tbody>{c.lines.map((l) => (
                <tr key={l.id}>
                  <td data-label="Date">{date(l.date)}</td><td data-label="Category">{l.category}</td>
                  <td className="primary-cell" data-label="Details"><b>{l.description || '—'}</b>{l.locator && <small>Source: {l.locator}</small>}</td>
                  <td className="num" data-label="Qty × rate">{l.qty} × {inr(l.unit_rate)}</td>
                  <td className="num" data-label="Amount">{inr(l.gross)}</td>
                  <td className="num" data-label="Rate card allows">{l.allowed === null ? '—' : <span className={Number(l.allowed) < Number(l.gross) ? 'flag' : ''}>{inr(l.allowed)}</span>}</td>
                </tr>))}</tbody>
              <tfoot><tr><td>Total</td><td /><td /><td /><td className="num">{inr(c.gross)}</td><td /></tr></tfoot>
            </table>
          </div>
        </Panel>
        {c.payments.length > 0 && <Panel title="Payments allocated">{c.payments.map((p, i) => <p key={i}>{p.type} · {date(p.date)} · {p.ref} · {inr(p.amount)}</p>)}</Panel>}
        <p className="muted small">Line reviews, deductions and evidence are edited in the <a href={classic(c.kind === 'Wages' ? 'Wages' : 'Expenses')}>classic view</a>.</p>
      </RecordLayout>
      {act && (
        <ConfirmDialog title={act.label} sub={act.sub} confirmLabel={act.label} tone={act.tone === 'danger' ? 'danger' : 'primary'} note noteRequired={act.required}
          noteLabel={act.required ? 'Reason' : 'Note'} onClose={() => setAct(null)}
          onConfirm={async (note) => { await api(`claims/${c.id}/action`, { action: act.action, version: c.version, note }); await qc.invalidateQueries(); toast(`${act.label}: done.`); }} />
      )}
    </>
  );
}
