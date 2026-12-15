import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Download, FileSpreadsheet, Wallet } from 'lucide-react';
import { api, classic } from '../../lib/api';
import { count, dateTime, inr, period } from '../../lib/format';
import { CATS, CAT_LABEL, type Status, type WagePayee, type WageLine, type WageSheet } from '../../lib/types';
import { useDocs } from '../../lib/useDocs';
import { useSession } from '../../app/session';
import { Fact, RecordLayout } from '../../components/RecordLayout';
import { ConfirmDialog, Drawer, useToast } from '../../components/overlay';
import { Button, Notice, Panel, Skeleton, StatusBadge } from '../../components/ui';

type PayState = { payees: number; paid: number; paid_amount: number | string; state: string };

function normal(raw: string, pay?: PayState): Status {
  if (raw === 'Approved') return pay?.state === 'Paid' ? 'Paid' : pay?.state === 'Part paid' ? 'Part paid' : 'Approved';
  return ({ Draft: 'Draft', Submitted: 'Submitted', 'Coordinator confirmed': 'Verified', Rejected: 'Rejected', Revised: 'Closed' } as Record<string, Status>)[raw] ?? 'Draft';
}

type Act = { action: 'Submit' | 'Confirm' | 'Approve' | 'Return' | 'Reject' | 'Revise'; label: string; tone?: 'primary' | 'danger'; note: 'required' | 'optional' | 'none'; sub: string };

export default function WageRecord() {
  const id = Number(useParams().id);
  const { user, finance, signatory } = useSession();
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['wage', id], queryFn: () => api<WageSheet>('wage-comparisons/' + id) });
  const pay = useQuery({ queryKey: ['wage-pay-status'], queryFn: () => api<Record<string, PayState>>('wage-payments/status'), enabled: finance });
  const paidList = useQuery({ queryKey: ['wage-payees', id], queryFn: () => api<{ id: number; payment: number | null }[]>('wage-comparisons/' + id + '/payees'), enabled: finance && q.data?.status === 'Approved' });
  const files = useDocs([{ id: q.data?.field_doc, label: 'Supervisor sheet' }, { id: q.data?.accounts_doc, label: 'Accounts / Scanify' }]);
  const [act, setAct] = useState<Act | null>(null);
  const [explain, setExplain] = useState<{ line: WageLine; payee?: WagePayee } | null>(null);
  if (q.isLoading) return <div className="panel"><Skeleton rows={8} /></div>;
  if (q.isError || !q.data) return <Notice tone="danger" title="This wage sheet could not open">{(q.error as Error)?.message}</Notice>;
  const c = q.data;
  const ps = pay.data?.[String(c.id)];
  const status = normal(c.status, ps);
  const issues = c.lines.flatMap((l) => l.issues.map((i) => `${l.label}: ${i}`));
  const mismatches = c.lines.filter((l) => l.mismatch.length);
  const paidPayees = new Set<number>((paidList.data || []).filter((p) => p.payment).map((p) => p.id));

  const run = async (a: Act, note: string) => {
    await api(`wage-comparisons/${c.id}/action`, { action: a.action, version: c.version, note });
    await qc.invalidateQueries();
    toast(`${a.label}: done. Saved in the history.`);
  };

  // What this person may do at this step. The server checks again; this only hides buttons that would be refused.
  const acts: Act[] = [];
  if (c.status === 'Draft' && finance) acts.push({ action: 'Submit', label: 'Send for approval', note: 'none', sub: c.pcs ? 'The project coordinator confirms the counts next, then a Signatory approves.' : 'A Signatory approves it next.' });
  if (c.status === 'Submitted' && user.role === 'PCS' && c.pcs === user.id) acts.push({ action: 'Confirm', label: 'Confirm counts', note: 'required', sub: 'Write what you checked, for example “Matches the field book”.' });
  if (signatory && ((c.status === 'Submitted' && !c.pcs) || c.status === 'Coordinator confirmed')) acts.push({ action: 'Approve', label: 'Approve', note: 'optional', sub: 'Approval does not pay anyone. Payments are recorded separately.' });
  if (finance && ['Submitted', 'Coordinator confirmed'].includes(c.status)) acts.push({ action: 'Return', label: 'Return to draft', note: 'required', sub: 'Accounts can then correct it and send it again.' });
  if (finance && ['Draft', 'Submitted', 'Coordinator confirmed'].includes(c.status)) acts.push({ action: 'Reject', label: 'Reject', tone: 'danger', note: 'required', sub: 'A rejected sheet cannot be sent again. Make a new one if needed.' });
  if (finance && c.status === 'Approved' && status !== 'Paid') acts.push({ action: 'Revise', label: 'Open a revision', note: 'required', sub: 'Creates a new draft copy. This sheet stays approved until the revision is approved.' });
  const primary = acts.find((a) => ['Submit', 'Confirm', 'Approve'].includes(a.action));
  const secondary = acts.filter((a) => a !== primary);
  const blocked = c.status === 'Draft' && c.blocking > 0;
  const why = blocked ? `${c.blocking} problem${c.blocking === 1 ? '' : 's'} must be fixed in the classic view before this can be sent.`
    : c.status === 'Submitted' && c.pcs ? `Waiting for ${c.pcs_name || 'the project coordinator'} to confirm the counts.`
    : c.status === 'Coordinator confirmed' ? `Confirmed by ${c.confirmed_name || 'the coordinator'}. Waiting for a Signatory.`
    : c.status === 'Submitted' ? 'Waiting for a Signatory to approve.'
    : status === 'Approved' || status === 'Part paid' ? `Approved by ${c.approved_name || 'a Signatory'}. ${ps ? `${ps.paid} of ${ps.payees} payees paid.` : ''}`
    : status === 'Paid' ? 'Every payee is paid.' : c.status === 'Rejected' ? `Rejected: ${c.closed_reason}` : '';

  const history = c.history.map((h) => ({ event: h.event, detail: h.detail, time: h.time, who: h.name }));
  return (
    <>
      <RecordLayout
        crumbs={[{ label: 'Work', to: '/work/wages' }, { label: 'Wages', to: '/work/wages' }]}
        title={`${c.wage_type} · ${c.ulb}`}
        sub={<>WC-{String(c.id).padStart(5, '0')} · {period(c.period_from, c.period_to)} · <StatusBadge status={status} title={c.status} /></>}
        status={status} skipVerified={!c.pcs} files={files} history={history}
        headerActions={<>
          <a className="btn" href={`/api/wage-comparisons/${c.id}/xlsx`}><FileSpreadsheet size={16} />Excel</a>
          <a className="btn" href={`/api/wage-comparisons/${c.id}/pdf`} target="_blank" rel="noopener"><Download size={16} />PDF</a>
        </>}
        facts={<>
          <Fact label="Total wages"><b className="num" style={{ fontSize: 20 }}>{inr(c.total)}</b></Fact>
          <Fact label="Plates accepted">{count(c.unique_plates)}</Fact>
          <Fact label="Payees">{c.workers}</Fact>
          <Fact label="Counts from">{c.accounts_source}</Fact>
          <Fact label="Prepared by">{c.author_name || '—'}</Fact>
          {c.pcs_name && <Fact label="Project coordinator">{c.pcs_name}</Fact>}
          {c.approved && <Fact label="Approved">{dateTime(c.approved)} · {c.approved_name}</Fact>}
          {ps && c.status === 'Approved' && <Fact label="Paid so far">{inr(String(ps.paid_amount))} · {ps.paid}/{ps.payees} payees</Fact>}
        </>}
        why={why}
        actions={<>
          {secondary.map((a) => <Button key={a.action} variant={a.tone === 'danger' ? 'danger' : 'default'} onClick={() => setAct(a)}>{a.label}</Button>)}
          {finance && (status === 'Approved' || status === 'Part paid') && <Button variant="primary" icon={<Wallet size={16} />} onClick={() => nav(`/payments/pay/wage/${c.id}`)}>Record payment</Button>}
          {primary && <Button variant="primary" disabled={blocked && primary.action === 'Submit'} onClick={() => setAct(primary)}>{primary.label}</Button>}
        </>}
      >
        {(issues.length > 0 || blocked) && (
          <Notice tone={blocked ? 'danger' : 'warn'} title={blocked ? 'Fix these before sending' : 'Check these'}>
            <ul>{issues.slice(0, 8).map((i) => <li key={i}>{i}</li>)}</ul>
            {blocked && <a href={classic('Wages')}>Open in the classic view to fix them</a>}
          </Notice>
        )}
        {mismatches.length > 0 && (
          <Notice tone="warn" title={`${mismatches.length} team${mismatches.length === 1 ? '' : 's'} with different counts`}>
            Highlighted cells below. The lower count of the two is used for pay. Missing counts are never treated as zero.
          </Notice>
        )}
        <Panel flush title="Counts compared" sub="Field = supervisor’s sheet. Accounts = Scanify or the Accounts workbook. Accepted = lower of the two, per category.">
          <div className="table-wrap" style={{ maxHeight: 'none' }} tabIndex={0}>
            <table className="dt cmp" aria-label="Counts compared per team">
              <thead>
                <tr>
                  <th>Team / worker</th><th>Source</th>
                  {CATS.map((k) => <th key={k} className="num" title={CAT_LABEL[k]}>{k.toUpperCase()}</th>)}
                  <th className="num">Total</th><th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                {c.lines.map((l) => (['field', 'acct', 'accepted'] as const).map((src, i) => (
                  <tr key={l.id + src} style={i === 2 ? { fontWeight: 600 } : undefined}>
                    {i === 0 && <td rowSpan={3} style={{ verticalAlign: 'top' }}><b>{l.label}</b><br /><small className="faint">{l.payees.map((p) => p.name).join(', ')}</small></td>}
                    <td className="cat">{src === 'field' ? 'Field' : src === 'acct' ? 'Accounts' : 'Accepted'}</td>
                    {CATS.map((k) => {
                      const v = l[`${src}_${k}`] as number | null;
                      const diff = l.mismatch.includes(k) && src !== 'accepted';
                      return (
                        <td key={k} className={'num ' + (v === null || v === undefined ? 'missing' : diff ? 'diff' : '')} title={diff ? `${CAT_LABEL[k]}: field and Accounts differ` : v === null ? `${CAT_LABEL[k]}: missing (not zero)` : CAT_LABEL[k]}>
                          {v === null || v === undefined ? <span><AlertTriangle size={11} /> missing</span> : diff ? <b>{count(v)}</b> : count(v)}
                        </td>
                      );
                    })}
                    <td className="num">{src === 'accepted' ? count(l.accepted_total) : ''}</td>
                    <td className="num">{src === 'accepted' ? <button className="amount-link" onClick={() => setExplain({ line: l })}>{inr(l.proposed)}</button> : ''}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
        </Panel>
        <Panel flush title="Payees" sub="Select an amount to see exactly how it was worked out.">
          <div className="table-wrap" style={{ maxHeight: 'none' }} tabIndex={0}>
            <table className="dt cards" aria-label="Payees">
              <thead><tr><th>Name</th><th>Team</th><th className="num">Units</th><th className="num">Rate</th><th className="num">Amount</th><th>Bank</th>{c.status === 'Approved' && <th>Paid</th>}</tr></thead>
              <tbody>
                {c.lines.flatMap((l) => l.payees.map((p) => (
                  <tr key={p.id}>
                    <td className="primary-cell" data-label="Name"><b>{p.name}</b></td>
                    <td data-label="Team">{l.label}</td>
                    <td className="num" data-label="Units">{count(p.units)}</td>
                    <td className="num" data-label="Rate">{inr(p.rate)}</td>
                    <td className="num" data-label="Amount"><button className="amount-link" onClick={() => setExplain({ line: l, payee: p })}>{inr(p.amount)}</button></td>
                    <td data-label="Bank">{p.beneficiary ? 'Saved' : <span className="flag">Missing</span>}</td>
                    {c.status === 'Approved' && <td data-label="Paid">{paidPayees.has(p.id) ? <StatusBadge status="Paid" /> : <span className="muted">Not yet</span>}</td>}
                  </tr>
                )))}
              </tbody>
              <tfoot><tr><td>Total</td><td /><td className="num">{count(c.unique_plates)}</td><td /><td className="num">{inr(c.total)}</td><td />{c.status === 'Approved' && <td />}</tr></tfoot>
            </table>
          </div>
        </Panel>
        {(c.confirm_note || c.approve_note || c.note) && (
          <Panel title="Notes">
            {c.note && <p><b>Sheet note:</b> {c.note}</p>}
            {c.confirm_note && <p><b>Coordinator:</b> {c.confirm_note}</p>}
            {c.approve_note && <p><b>Signatory:</b> {c.approve_note}</p>}
          </Panel>
        )}
        {c.status === 'Submitted' && <p className="muted small"><a href={classic('Wages')}>Open Wages in Classic for checker edits and coordinator review</a></p>}
        {c.status === 'Draft' && <p className="muted small">To change counts, payees or rates, <a href={classic('Wages')}>edit this sheet in the classic view</a>. Every change is kept in the history.</p>}
      </RecordLayout>

      {act && (
        <ConfirmDialog title={act.label} sub={act.sub} confirmLabel={act.label} tone={act.tone === 'danger' ? 'danger' : 'primary'}
          note={act.note !== 'none'} noteRequired={act.note === 'required'} noteLabel={act.action === 'Confirm' ? 'What you checked' : act.note === 'required' ? 'Reason' : 'Note'}
          onConfirm={(n) => run(act, n)} onClose={() => setAct(null)}>
          <p><b>{c.wage_type} · {c.ulb}</b><br /><span className="muted">{period(c.period_from, c.period_to)} · {inr(c.total)} · {c.workers} payees</span></p>
        </ConfirmDialog>
      )}
      {explain && <ExplainDrawer sheet={c} line={explain.line} payee={explain.payee} onClose={() => setExplain(null)} />}
    </>
  );
}

/** “Where does this number come from”: source, counts, rate, formula and who changed it. */
function ExplainDrawer({ sheet, line, payee, onClose }: { sheet: WageSheet; line: WageLine; payee?: WagePayee; onClose: () => void }) {
  const steps = line.explanation.filter((e) => !payee || !e.includes(':') || e.startsWith(payee.name) || /^[HSLDM]:/.test(e));
  return (
    <Drawer title={payee ? `${payee.name}: ${inr(payee.amount)}` : `${line.label}: ${inr(line.proposed)}`} sub={`${line.label} · ${period(sheet.period_from, sheet.period_to)}`} onClose={onClose}>
      <dl className="facts">
        <Fact label="Pay basis">{line.basis}</Fact>
        <Fact label="Rate">{payee ? inr(payee.rate) : line.team_rate ? inr(line.team_rate) + ' (team)' : 'Per payee'}</Fact>
        <Fact label="Rate source">{line.rate_source || '—'}</Fact>
        <Fact label="Accepted plates">{count(line.accepted_total)}</Fact>
        {line.book_ref && <Fact label="Field book reference">{line.book_ref}</Fact>}
        <Fact label="Counts from">{sheet.accounts_source}</Fact>
      </dl>
      <div>
        <h4 style={{ marginBottom: 6 }}>How it was worked out</h4>
        <div className="formula">{steps.length ? steps.map((s) => <div key={s}>{s.replace(/->/g, '→')}</div>) : 'No calculation steps were stored for this line.'}</div>
        {payee && payee.unrounded !== payee.amount && <p className="small muted" style={{ marginTop: 6 }}>Exact amount {inr(payee.unrounded)} is rounded half up to the nearest rupee, as on the approved sample sheet.</p>}
      </div>
      <div>
        <h4 style={{ marginBottom: 6 }}>Counts</h4>
        <table className="dt" aria-label="Counts for this line">
          <thead><tr><th /> {CATS.map((k) => <th key={k} className="num">{CAT_LABEL[k]}</th>)}</tr></thead>
          <tbody>
            {(['field', 'acct', 'accepted'] as const).map((src) => (
              <tr key={src}><td>{src === 'acct' ? 'Accounts' : src[0]!.toUpperCase() + src.slice(1)}</td>{CATS.map((k) => { const v = line[`${src}_${k}`] as number | null; return <td key={k} className="num">{v === null || v === undefined ? 'missing' : count(v)}</td>; })}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">Changes to this sheet and who made them are under History. <Link to="/settings/audit">Full audit log</Link></p>
    </Drawer>
  );
}
