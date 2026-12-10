import { useQuery } from '@tanstack/react-query';
import { api, classic } from '../../lib/api';
import { date, inr } from '../../lib/format';
import { useSession } from '../../app/session';
import { DataTable } from '../../components/DataTable';
import { Kpi, Notice, Panel, StatusBadge } from '../../components/ui';

interface Adv { payment: number; ref: string; employee: string; ulb: string; issued: string; amount: string; settled: string; outstanding: string; due: string | null; status: string; overdue: boolean }
interface Register { advances: Adv[]; totals: { issued: string; outstanding: string; overdue: number } }
interface FsAdv { id: number; supervisor_name: string; supervisor_code: string; pc_name: string; date: string; amount: string; reference: string; outstanding: string; adjusted: string; due: string; overdue: boolean; cancelled: string | null }

export default function AdvancesPanel() {
  const { reader, finance } = useSession();
  const reg = useQuery({ queryKey: ['advances'], queryFn: () => api<Register>('registers/advances'), enabled: reader });
  const fs = useQuery({ queryKey: ['fs-advances'], queryFn: () => api<{ items: FsAdv[] }>('supervisor-expenses/advances'), enabled: reader });
  if (!reader) return <Notice>Advances are visible to Accounts, Signatory and Auditor logins.</Notice>;
  const t = reg.data?.totals;
  return (
    <>
      <p className="muted">An advance is money given before the bills come in. It is settled against later expense sheets. Nothing is ever deducted from salary automatically.</p>
      {t && (
        <div className="kpis">
          <Kpi label="Issued" value={inr(t.issued)} />
          <Kpi label="Outstanding" value={inr(t.outstanding)} tone="accent" />
          <Kpi label="Overdue for bills" value={String(t.overdue)} tone={t.overdue ? 'warn' : undefined} />
        </div>
      )}
      <Panel flush title="Field supervisor advances" sub="Settled through supervisor expense sheets." actions={finance && <a className="btn sm" href={classic('Advances')}>Give an advance</a>}>
        <DataTable label="Field supervisor advances" rows={fs.data?.items} loading={fs.isLoading} rowKey={(a) => String(a.id)} empty="No field supervisor advances"
          cols={[
            { key: 'who', label: 'Supervisor', primary: true, render: (a) => <div className="primary-cell"><b>{a.supervisor_name}</b><small>{a.supervisor_code}{a.pc_name ? ' · PC ' + a.pc_name : ''}{a.reference ? ' · ' + a.reference : ''}</small></div> },
            { key: 'date', label: 'Given on', render: (a) => date(a.date) },
            { key: 'amount', label: 'Amount', num: true, render: (a) => inr(a.amount) },
            { key: 'open', label: 'Still open', num: true, render: (a) => inr(a.outstanding) },
            { key: 'state', label: 'Status', render: (a) => (a.cancelled ? <StatusBadge status="Closed" /> : a.overdue ? <StatusBadge status="Overdue" /> : Number(a.outstanding) > 0 ? <StatusBadge status="Open" /> : <StatusBadge status="Settled" />) },
          ]} />
      </Panel>
      <Panel flush title="Other advances" sub="Advances recorded as company payments to team members.">
        <DataTable label="Other advances" rows={reg.data?.advances} loading={reg.isLoading} rowKey={(a) => String(a.payment)} empty="No other advances"
          cols={[
            { key: 'who', label: 'Employee', primary: true, render: (a) => <div className="primary-cell"><b>{a.employee}</b><small>{a.ref} · {a.ulb}</small></div> },
            { key: 'issued', label: 'Issued', render: (a) => date(a.issued) },
            { key: 'amount', label: 'Amount', num: true, render: (a) => inr(a.amount) },
            { key: 'out', label: 'Outstanding', num: true, render: (a) => inr(a.outstanding) },
            { key: 'due', label: 'Bills due', render: (a) => date(a.due) },
            { key: 'status', label: 'Status', render: (a) => <StatusBadge status={a.overdue ? 'Overdue' : Number(a.outstanding) > 0 ? 'Open' : 'Settled'} title={a.status} /> },
          ]} />
      </Panel>
    </>
  );
}
