import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2 } from 'lucide-react';
import { api, classic } from '../../lib/api';
import { inr, period, todayISO } from '../../lib/format';
import { useToast } from '../../components/overlay';
import { Button, Field, Input, Notice, PageHeader, Panel, Select, Skeleton } from '../../components/ui';

interface Payee { id: number; name: string; amount: string; beneficiary: number | null; label: string; holder: string | null; bank: string | null; account_no: string | null; ifsc: string | null; relation: string | null; payment: number | null; utr: string | null }
interface Sheet { id: number; name: string; supervisor_code: string; period_start: string; period_end: string; pay: { balance: string | null; bank: { name: string; bank: string; account_no: string; relation?: string } | null; state: string } }
const MODES = ['Bank transfer', 'UPI', 'Cash', 'Cheque'];
const mask = (acc: string | null) => (acc ? '····' + acc.slice(-4) : '—');

/** Select approved items → review → record reference → confirmation. Uses the existing payment endpoints, so
 *  UTR uniqueness, bank-detail checks and over-payment checks stay on the server. */
export default function PayFlow() {
  const { type, id } = useParams();
  const rid = Number(id);
  if (type === 'wage') return <WagePay id={rid} />;
  if (type === 'expense') return <ExpensePay id={rid} />;
  return <Notice>Payments for this record type are recorded in the <a href={classic('Payments')}>classic view</a>.</Notice>;
}

function Steps({ at }: { at: number }) {
  const names = ['Choose who is paid', 'Bank reference', 'Done'];
  return (
    <div className="flow" aria-label={`Step ${at + 1} of 3`}>
      {names.map((n, i) => (
        <span key={n} style={{ display: 'contents' }}>
          {i > 0 && <span className={'flow-sep ' + (i <= at ? 'done' : '')} />}
          <span className={'flow-step ' + (i < at ? 'done' : i === at ? 'now' : '')}><span className="dot">{i < at ? '✓' : ''}</span>{n}</span>
        </span>
      ))}
    </div>
  );
}

function WagePay({ id }: { id: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const sheet = useQuery({ queryKey: ['wage', id], queryFn: () => api<{ ulb: string; wage_type: string; period_from: string; period_to: string; status: string }>('wage-comparisons/' + id) });
  const payees = useQuery({ queryKey: ['wage-payees', id], queryFn: () => api<Payee[]>('wage-comparisons/' + id + '/payees') });
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [paidOn, setPaidOn] = useState(todayISO());
  const [paidFrom, setPaidFrom] = useState('');
  const [bulk, setBulk] = useState(true);
  const [utr, setUtr] = useState<Record<number, string>>({});
  const [oneUtr, setOneUtr] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const unpaid = useMemo(() => (payees.data || []).filter((p) => !p.payment), [payees.data]);
  const ready = unpaid.filter((p) => p.beneficiary && p.account_no);
  const chosen = ready.filter((p) => picked.has(p.id));
  if (sheet.isLoading || payees.isLoading) return <div className="panel"><Skeleton rows={6} /></div>;
  if (!sheet.data || sheet.data.status !== 'Approved') return <Notice tone="warn">Only an approved wage sheet can be paid. <Link to={`/work/wages/${id}`}>Back to the sheet</Link></Notice>;
  const s = sheet.data;
  const submit = async () => {
    setError('');
    const items = chosen.map((p) => ({ payee: p.id, utr: bulk ? oneUtr : utr[p.id] || '' }));
    if (items.some((i) => !i.utr.trim())) return setError('Enter the bank reference (UTR) for every payee.');
    setBusy(true);
    try {
      await api('wage-payments', { paid_on: paidOn, paid_from: paidFrom, items });
      await qc.invalidateQueries();
      setStep(2);
      toast(`${items.length} payee${items.length === 1 ? '' : 's'} marked paid.`);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader crumbs={<><Link to="/payments">Payments</Link> / <Link to={`/work/wages/${id}`}>WC-{String(id).padStart(5, '0')}</Link></>}
        title={`Record payment · ${s.wage_type}, ${s.ulb}`} sub={period(s.period_from, s.period_to)} />
      <Steps at={step} />
      {step === 0 && (
        <Panel flush title="Who was paid?" sub="Only payees with saved bank details can be marked paid."
          actions={<Button size="sm" onClick={() => setPicked(new Set(picked.size === ready.length ? [] : ready.map((p) => p.id)))}>{picked.size === ready.length ? 'Clear all' : 'Select all ready'}</Button>}>
          {!unpaid.length ? <div className="panel-body"><Notice tone="ok">Every payee on this sheet is already paid.</Notice></div> : (
            <table className="dt cards" aria-label="Unpaid payees">
              <thead><tr><th style={{ width: 40 }}><span className="sr-only">Select</span></th><th>Payee</th><th>Bank</th><th className="num">Amount</th></tr></thead>
              <tbody>{unpaid.map((p) => {
                const ok = !!(p.beneficiary && p.account_no);
                return (
                  <tr key={p.id} className={picked.has(p.id) ? 'selected' : ''}>
                    <td data-label="Select"><input type="checkbox" aria-label={'Select ' + p.name} disabled={!ok} checked={picked.has(p.id)} onChange={(e) => { const n = new Set(picked); e.target.checked ? n.add(p.id) : n.delete(p.id); setPicked(n); }} /></td>
                    <td className="primary-cell" data-label="Payee"><b>{p.name}</b><small>{p.label}{p.relation && p.relation !== 'Self' ? ` · paid to ${p.holder} (${p.relation})` : ''}</small></td>
                    <td data-label="Bank">{ok ? `${p.bank} ${mask(p.account_no)}` : <span className="flag">No bank details · <a href={classic('Wages')}>add</a></span>}</td>
                    <td className="num" data-label="Amount">{inr(p.amount)}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          )}
          <div className="panel-body row spread" style={{ borderTop: '1px solid var(--line)' }}>
            <span className="muted">{chosen.length} selected</span>
            <Button variant="primary" disabled={!chosen.length} onClick={() => setStep(1)}>Next: bank reference</Button>
          </div>
        </Panel>
      )}
      {step === 1 && (
        <Panel title="Bank reference" sub={`${chosen.length} payee${chosen.length === 1 ? '' : 's'}. The total is checked by the server against each payee’s approved amount.`}>
          <div className="stack" style={{ maxWidth: 560 }}>
            {error && <Notice tone="danger">{error}</Notice>}
            <div className="grid-2">
              <Field label="Paid on">{(i) => <Input id={i} type="date" value={paidOn} max={todayISO()} onChange={(e) => setPaidOn(e.target.value)} />}</Field>
              <Field label="Paid from (bank / account)">{(i) => <Input id={i} value={paidFrom} onChange={(e) => setPaidFrom(e.target.value)} placeholder="e.g. Current account" />}</Field>
            </div>
            <label className="row"><input type="checkbox" checked={bulk} onChange={(e) => setBulk(e.target.checked)} /> One bulk transfer (same UTR for everyone)</label>
            {bulk ? (
              <Field label="UTR / bank reference" hint="As shown on the bank statement.">{(i, d) => <Input id={i} aria-describedby={d} value={oneUtr} onChange={(e) => setOneUtr(e.target.value)} autoFocus />}</Field>
            ) : chosen.map((p) => (
              <Field key={p.id} label={`UTR for ${p.name} (${inr(p.amount)})`}>{(i) => <Input id={i} value={utr[p.id] || ''} onChange={(e) => setUtr({ ...utr, [p.id]: e.target.value })} />}</Field>
            ))}
            <div className="row spread">
              <Button onClick={() => setStep(0)}>Back</Button>
              <Button variant="primary" loading={busy} onClick={submit}>Mark {chosen.length} paid</Button>
            </div>
          </div>
        </Panel>
      )}
      {step === 2 && (
        <Panel>
          <div className="empty"><div className="icon" style={{ background: 'var(--success-weak)', color: 'var(--success)' }}><CheckCircle2 size={22} /></div><b>Payment recorded</b><p>It is in the payment ledger and the sheet’s history. To undo, cancel it with a reason in the classic view.</p>
            <div className="row"><Button onClick={() => nav(`/work/wages/${id}`)}>Back to the sheet</Button><Button variant="primary" onClick={() => nav('/payments?tab=ledger')}>Open the ledger</Button></div></div>
        </Panel>
      )}
    </>
  );
}

function ExpensePay({ id }: { id: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['expense', id], queryFn: () => api<Sheet>('supervisor-expenses/' + id) });
  const [step, setStep] = useState(0);
  const [amount, setAmount] = useState('');
  const [paidOn, setPaidOn] = useState(todayISO());
  const [paidFrom, setPaidFrom] = useState('');
  const [mode, setMode] = useState('Bank transfer');
  const [ref, setRef] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (q.isLoading) return <div className="panel"><Skeleton rows={6} /></div>;
  if (!q.data) return <Notice tone="danger">This sheet could not open.</Notice>;
  const s = q.data;
  const bal = s.pay.balance;
  const submit = async () => {
    setError('');
    setBusy(true);
    try {
      await api('supervisor-payments', { paid_on: paidOn, paid_from: paidFrom, mode, items: [{ sheet: s.id, utr: ref, amount: amount.trim() }] });
      await qc.invalidateQueries();
      setStep(2);
      toast('Payment recorded.');
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader crumbs={<><Link to="/payments">Payments</Link> / <Link to={`/work/expenses/${id}`}>{s.supervisor_code}</Link></>}
        title={`Record payment · ${s.name}`} sub={`Supervisor expenses · ${period(s.period_start, s.period_end)}`} />
      <Steps at={step} />
      {step === 0 && (
        <Panel title="Amount and bank account">
          <div className="stack" style={{ maxWidth: 560 }}>
            {!s.pay.bank ? <Notice tone="warn" title="No bank account chosen">Choose the supervisor’s bank account in the <a href={classic('Expenses')}>classic view</a> first (cash payments do not need one).</Notice>
              : <p>Pay to <b>{s.pay.bank.name}</b> ····{(s.pay.bank.account_no || '').slice(-4)} {s.pay.bank.bank ? `(${s.pay.bank.bank})` : ''}</p>}
            <p>Still to pay: <b className="num">{inr(bal)}</b></p>
            <Field label="Amount paid" hint="Leave empty to pay the full balance. Part payments are allowed.">{(i, d) => <Input id={i} aria-describedby={d} money value={amount} placeholder={bal ? inr(bal, { symbol: false }) : ''} onChange={(e) => setAmount(e.target.value.replace(/[^\d.]/g, ''))} />}</Field>
            <Field label="How paid">{(i) => <Select id={i} value={mode} onChange={(e) => setMode(e.target.value)}>{MODES.map((m) => <option key={m}>{m}</option>)}</Select>}</Field>
            <div className="row spread"><Button onClick={() => nav(-1)}>Cancel</Button><Button variant="primary" onClick={() => setStep(1)}>Next: reference</Button></div>
          </div>
        </Panel>
      )}
      {step === 1 && (
        <Panel title="Reference">
          <div className="stack" style={{ maxWidth: 560 }}>
            {error && <Notice tone="danger">{error}</Notice>}
            <div className="grid-2">
              <Field label="Paid on">{(i) => <Input id={i} type="date" value={paidOn} max={todayISO()} onChange={(e) => setPaidOn(e.target.value)} />}</Field>
              <Field label="Paid from">{(i) => <Input id={i} value={paidFrom} onChange={(e) => setPaidFrom(e.target.value)} placeholder="Bank account or GPay" />}</Field>
            </div>
            <Field label={mode === 'Cash' ? 'Voucher / receipt number' : mode === 'Cheque' ? 'Cheque number' : 'UTR / UPI reference'}>{(i) => <Input id={i} value={ref} onChange={(e) => setRef(e.target.value)} autoFocus />}</Field>
            <p className="muted">You are recording <b>{amount ? inr(amount) : inr(bal)}</b> paid to {s.name} by {mode.toLowerCase()}.</p>
            <div className="row spread"><Button onClick={() => setStep(0)}>Back</Button><Button variant="primary" loading={busy} onClick={submit}>Record payment</Button></div>
          </div>
        </Panel>
      )}
      {step === 2 && (
        <Panel>
          <div className="empty"><div className="icon" style={{ background: 'var(--success-weak)', color: 'var(--success)' }}><CheckCircle2 size={22} /></div><b>Payment recorded</b><p>It is in the payment ledger and the sheet’s history.</p>
            <div className="row"><Button onClick={() => nav(`/work/expenses/${id}`)}>Back to the sheet</Button><Button variant="primary" onClick={() => nav('/payments?tab=ledger')}>Open the ledger</Button></div></div>
        </Panel>
      )}
    </>
  );
}
