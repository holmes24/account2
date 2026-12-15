import { useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, FileSpreadsheet, Printer, Wallet } from 'lucide-react';
import { api, classic } from '../../lib/api';
import { date, dateTime, inr, period } from '../../lib/format';
import type { Status } from '../../lib/types';
import { useSession } from '../../app/session';
import { Fact, RecordLayout } from '../../components/RecordLayout';
import { ConfirmDialog, useToast } from '../../components/overlay';
import { Button, Notice, Panel, Skeleton, StatusBadge } from '../../components/ui';
import type { ViewerFile } from '../../components/FileViewer';

interface Check { category: string; rule: string; claimed: string; eligible: string | null; over: string; explanation: string[]; issues: string[] }
interface Line { id: number; date: string; description: string; amounts: Record<string, string>; payment_mode: string; note: string; total: string; details: Record<string, unknown>; bills: { id: number; name: string }[] }
interface Sheet {
  id: number; name: string; supervisor_code: string; ulb: string; pc_name: string; period_start: string; period_end: string; status: string; version: number;
  approved_amount: string | null; approve_note: string; status_note: string; total: string; lines: Line[]; note: string;
  history: { version: number; event: string; detail: unknown; time: string; actor: string }[];
  checks: { lines: Record<string, Check[]>; over_limit: string; flagged: number; provisional: boolean; payable_total: string };
  settlement: { claimed: string; deductions: string; passed: string; advance: string; company_qr: string; hold: string; release: string; net: string; payable: string; excess: string };
  pay: { state: string; paid: string; balance: string | null; blockers: string[]; bank: { name: string; bank: string; account_no: string; relation?: string } | null; submitted_by: string; approved_by: string; approved_at: string | null; payments: { paid_on: string; amount: string; utr: string; reversed?: string | null }[] };
  bills_awaited?: number;
}

type Act = { action: 'Submit' | 'Approve' | 'Return' | 'Reject'; label: string; tone?: 'danger'; note: 'required' | 'optional' | 'none'; sub: string };

function normal(s: Sheet): Status {
  if (s.status === 'Approved') return s.pay.state === 'Paid' ? 'Paid' : s.pay.state === 'Part paid' ? 'Part paid' : 'Approved';
  return ({ Draft: 'Draft', Submitted: 'Submitted', Rejected: 'Rejected' } as Record<string, Status>)[s.status || 'Draft'] ?? 'Draft';
}

export default function ExpenseRecord() {
  const id = Number(useParams().id);
  const { finance, signatory } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['expense', id], queryFn: () => api<Sheet>('supervisor-expenses/' + id) });
  const [act, setAct] = useState<Act | null>(null);
  if (q.isLoading) return <div className="panel"><Skeleton rows={8} /></div>;
  if (q.isError || !q.data) return <Notice tone="danger" title="This expense sheet could not open">{(q.error as Error)?.message}</Notice>;
  const s = q.data;
  const status = normal(s);
  const raw = s.status || 'Draft';
  const files: ViewerFile[] = s.lines.flatMap((l) => l.bills.map((b) => ({ id: 'b' + b.id, name: b.name, label: `${date(l.date)} ${l.description || ''}`.trim(), url: `/api/supervisor-expenses/bills/${b.id}/file` })));
  const flagged = s.lines.filter((l) => (s.checks.lines[String(l.id)] || []).some((c) => c.issues.length || Number(c.over) > 0));
  const run = async (a: Act, note: string) => {
    await api(`supervisor-expenses/${s.id}/action`, { action: a.action, version: s.version, note });
    await qc.invalidateQueries();
    toast(`${a.label}: done. Saved in the history.`);
  };
  const acts: Act[] = [];
  if (raw === 'Draft' && finance) acts.push({ action: 'Submit', label: 'Send for approval', note: 'optional', sub: 'A Signatory approves it next. The sheet is locked while it waits.' });
  if (raw === 'Submitted' && signatory) acts.push({ action: 'Approve', label: 'Approve', note: 'optional', sub: `Approves ${inr(s.checks.payable_total)} for payment. Approval does not pay anyone.` });
  if (finance && ['Submitted', 'Approved', 'Rejected'].includes(raw) && Number(s.pay.paid || 0) === 0) acts.push({ action: 'Return', label: 'Return to draft', note: 'required', sub: 'Accounts can then correct it and send it again.' });
  if (finance && ['Draft', 'Submitted'].includes(raw)) acts.push({ action: 'Reject', label: 'Reject', tone: 'danger', note: 'required', sub: 'The sheet stays in the records as rejected.' });
  const primary = acts.find((a) => a.action === 'Submit' || a.action === 'Approve');
  const blocked = raw === 'Draft' && s.pay.blockers.length > 0;
  const why = blocked ? s.pay.blockers[0] : raw === 'Submitted' ? `Sent by ${s.pay.submitted_by || 'Accounts'}. Waiting for a Signatory.`
    : raw === 'Approved' ? `Approved ${inr(s.approved_amount)} by ${s.pay.approved_by || 'a Signatory'}. Paid ${inr(s.pay.paid)}, ${inr(s.pay.balance)} left.`
    : raw === 'Rejected' ? `Rejected: ${s.status_note}` : `${s.lines.length} lines. Check flagged lines, then send for approval.`;
  const st = s.settlement;
  return (
    <>
      <RecordLayout
        crumbs={[{ label: 'Work', to: '/work/expenses' }, { label: 'Expenses', to: '/work/expenses' }]}
        title={`${s.name} · ${s.supervisor_code}`}
        sub={<>{s.ulb} · PC {s.pc_name} · {period(s.period_start, s.period_end)} · <StatusBadge status={status} title={raw} /></>}
        status={status} skipVerified files={files}
        history={s.history.map((h) => ({ event: h.event, detail: h.detail, time: h.time, who: h.actor }))}
        headerActions={<>
          <a className="btn" href={`/api/supervisor-expenses/${s.id}/xlsx`}><FileSpreadsheet size={16} />Excel</a>
          <a className="btn" href={`/api/supervisor-expenses/${s.id}/print`} target="_blank" rel="noopener"><Printer size={16} />Print</a>
        </>}
        facts={<>
          <Fact label={raw === 'Approved' ? 'Approved amount' : 'Payable now'}><b className="num" style={{ fontSize: 20 }}>{inr(raw === 'Approved' ? s.approved_amount : st.payable)}</b></Fact>
          <Fact label="Claimed">{inr(st.claimed)}</Fact>
          <Fact label="Over the limits">{Number(s.checks.over_limit) ? <span className="flag">{inr(s.checks.over_limit)}</span> : inr('0')}</Fact>
          <Fact label="Advance adjusted">{inr(st.advance)}</Fact>
          <Fact label="Paid by company QR">{inr(st.company_qr)}</Fact>
          <Fact label="Pay to">{s.pay.bank ? `${s.pay.bank.name} ····${(s.pay.bank.account_no || '').slice(-4)}` : <span className="flag">No bank chosen</span>}</Fact>
          {raw === 'Approved' && <Fact label="Paid so far">{inr(s.pay.paid)}</Fact>}
          {s.pay.approved_at && <Fact label="Approved">{dateTime(s.pay.approved_at)}</Fact>}
        </>}
        why={why}
        actions={<>
          {acts.filter((a) => a !== primary).map((a) => <Button key={a.action} variant={a.tone === 'danger' ? 'danger' : 'default'} onClick={() => setAct(a)}>{a.label}</Button>)}
          {finance && raw === 'Approved' && status !== 'Paid' && <Button variant="primary" icon={<Wallet size={16} />} onClick={() => nav(`/payments/pay/expense/${s.id}`)}>Record payment</Button>}
          {primary && <Button variant="primary" disabled={blocked && primary.action === 'Submit'} onClick={() => setAct(primary)}>{primary.label}</Button>}
        </>}
      >
        {s.checks.provisional && <Notice tone="warn">Some expense limits used here are not yet confirmed by a Signatory. Results are provisional.</Notice>}
        {flagged.length > 0 && (
          <Notice tone="warn" title={`${flagged.length} line${flagged.length === 1 ? '' : 's'} to check first`}>
            Flagged lines are listed first below. Flags never change an amount; the reviewer decides.
          </Notice>
        )}
        <Panel flush title="Lines" sub="Exceptions first. Each line shows the rule it was checked against.">
          <div className="table-wrap" style={{ maxHeight: 'none' }} tabIndex={0}>
            <table className="dt cards" aria-label="Expense lines">
              <thead><tr><th>Date</th><th>What</th><th>Category</th><th className="num">Claimed</th><th className="num">Within limit</th><th>Check</th></tr></thead>
              <tbody>
                {[...flagged, ...s.lines.filter((l) => !flagged.includes(l))].map((l) => {
                  const checks = s.checks.lines[String(l.id)] || [];
                  const issue = checks.flatMap((c) => c.issues)[0];
                  const over = checks.reduce((a, c) => a || Number(c.over) > 0, false);
                  const eligible = checks.find((c) => c.eligible !== null)?.eligible;
                  return (
                    <tr key={l.id}>
                      <td data-label="Date">{date(l.date)}</td>
                      <td className="primary-cell" data-label="What"><b>{l.description || '—'}</b>{l.note && <small>{l.note}</small>}{!!(l.details as { bill_pending?: boolean }).bill_pending && <small className="flag">Bill awaited</small>}</td>
                      <td data-label="Category">{Object.keys(l.amounts).join(', ')}</td>
                      <td className="num" data-label="Claimed">{inr(l.total)}</td>
                      <td className="num" data-label="Within limit">{eligible ? inr(eligible) : '—'}</td>
                      <td data-label="Check">{over ? <span className="flag"><AlertTriangle size={13} />Over limit</span> : issue ? <span className="flag" title={issue}><AlertTriangle size={13} />{issue.length > 48 ? issue.slice(0, 46) + '…' : issue}</span> : <span className="muted">OK</span>}</td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot><tr><td>Total</td><td /><td /><td className="num">{inr(s.total)}</td><td /><td /></tr></tfoot>
            </table>
          </div>
        </Panel>
        <Panel title="Settlement" sub="How the payable amount is reached.">
          <div className="formula">
            <div>Claimed {inr(st.claimed)}</div>
            <div>− Deductions {inr(st.deductions)}</div>
            <div>− Advance adjusted {inr(st.advance)}</div>
            <div>− Paid by company QR {inr(st.company_qr)}</div>
            {Number(st.hold) > 0 && <div>− Held {inr(st.hold)}</div>}
            {Number(st.release) > 0 && <div>+ Released from hold {inr(st.release)}</div>}
            <div><b>= Payable {inr(st.payable)}</b></div>
          </div>
        </Panel>
        {s.pay.payments.length > 0 && (
          <Panel title="Payments recorded">
            {s.pay.payments.map((p, i) => <p key={i}>{date(p.paid_on)} · {inr(p.amount)} · {p.utr}{p.reversed ? ' (cancelled)' : ''}</p>)}
          </Panel>
        )}
        {raw === 'Submitted' && <p className="muted small"><a href={classic('Expenses')}>Open Expenses in Classic for checker edits and coordinator review</a></p>}
        {raw === 'Draft' && <p className="muted small">To add bills, edit lines or adjust advances, <a href={classic('Expenses')}>open this sheet in the classic view</a>.</p>}
      </RecordLayout>
      {act && (
        <ConfirmDialog title={act.label} sub={act.sub} confirmLabel={act.label} tone={act.tone === 'danger' ? 'danger' : 'primary'}
          note={act.note !== 'none'} noteRequired={act.note === 'required'} noteLabel={act.note === 'required' ? 'Reason' : 'Note'}
          onConfirm={(n) => run(act, n)} onClose={() => setAct(null)}>
          <p><b>{s.name} · {s.supervisor_code}</b><br /><span className="muted">{period(s.period_start, s.period_end)} · payable {inr(st.payable)}</span></p>
        </ConfirmDialog>
      )}
    </>
  );
}
