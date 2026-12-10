import { useParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { api, classic } from '../../lib/api';
import { date, dateTime } from '../../lib/format';
import { useSession } from '../../app/session';
import { DataTable } from '../../components/DataTable';
import { Notice, PageHeader, Panel, StatusBadge, Tabs } from '../../components/ui';

const SECTIONS = [
  { key: 'team', label: 'Team', to: '/settings/team' },
  { key: 'rates', label: 'Expense limits', to: '/settings/rates' },
  { key: 'bank', label: 'Bank details', to: '/settings/bank' },
  { key: 'integrations', label: 'Integrations', to: '/settings/integrations' },
  { key: 'audit', label: 'Who did what', to: '/settings/audit' },
];

export default function SettingsPage() {
  const { section = 'team' } = useParams();
  return (
    <>
      <PageHeader title="Settings" sub="Team, expense limits, bank details, connections and the audit log." />
      <Tabs items={SECTIONS} active={section} />
      {section === 'team' && <Team />}
      {section === 'rates' && <Rates />}
      {section === 'bank' && <Bank />}
      {section === 'integrations' && <Integrations />}
      {section === 'audit' && <Audit />}
    </>
  );
}

function Team() {
  const { finance } = useSession();
  const q = useQuery({ queryKey: ['state-people'], queryFn: () => api<{ people: { id: number; name: string; role: string; ulb: string; pcs: number | null }[] }>('state') });
  const names = new Map((q.data?.people || []).map((p) => [p.id, p.name]));
  return (
    <Panel flush title="Team" sub="People in this workspace and who they report to." actions={finance && <a className="btn sm" href={classic('Workspace setup')}>Add or edit people</a>}>
      <DataTable label="Team" rows={q.data?.people} loading={q.isLoading} rowKey={(p) => String(p.id)} empty="No team members yet"
        cols={[
          { key: 'name', label: 'Name', primary: true, render: (p) => <b>{p.name}</b> },
          { key: 'role', label: 'Role', render: (p) => p.role },
          { key: 'ulb', label: 'ULB', render: (p) => p.ulb || '—' },
          { key: 'pcs', label: 'Reports to', render: (p) => (p.pcs ? names.get(p.pcs) || '—' : '—') },
        ]} />
    </Panel>
  );
}

function Rates() {
  const { signatory } = useSession();
  const q = useQuery({ queryKey: ['policies'], queryFn: () => api<{ policies: { id: number; code: string; label: string; effective_from: string; effective_to: string | null; status: string; confirmed_by?: string | null }[]; codes: Record<string, string> }>('policies') });
  return (
    <>
      <Notice tone="info">Only limits confirmed by a Signatory, with a start date, are applied. Pending limits are shown as provisional and never change an amount.</Notice>
      <Panel flush title="Expense limits" actions={<a className="btn sm" href={classic('Rate master')}>{signatory ? 'Add or confirm limits' : 'Propose a limit'}</a>}>
        <DataTable label="Expense limits" rows={q.data?.policies} loading={q.isLoading} rowKey={(p) => String(p.id)} empty="No expense limits set up yet" emptySub="Petrol per km, the auto chart, water and room items are set up in Rate master."
          cols={[
            { key: 'label', label: 'Limit', primary: true, render: (p) => <div className="primary-cell"><b>{p.label || q.data?.codes[p.code] || p.code}</b><small>{q.data?.codes[p.code]}</small></div> },
            { key: 'from', label: 'From', render: (p) => date(p.effective_from) },
            { key: 'to', label: 'Until', render: (p) => (p.effective_to ? date(p.effective_to) : 'No end date') },
            { key: 'status', label: 'Status', render: (p) => <StatusBadge status={p.status === 'Confirmed' || p.status === 'Active' ? 'Approved' : p.status === 'Pending' ? 'Submitted' : p.status} title={p.status} /> },
          ]} />
      </Panel>
    </>
  );
}

function Bank() {
  const { finance } = useSession();
  const q = useQuery({ queryKey: ['bank-details'], queryFn: () => api<{ items: { id: number; name: string; bank: string; ifsc: string; employee_name: string; relation: string; source: string; last_four: string; uses: number; archived: string | null }[] }>('bank-details'), enabled: finance });
  if (!finance) return <Notice>Bank details are visible to Accounts and Signatory logins.</Notice>;
  return (
    <Panel flush title="Saved bank accounts" sub="Account numbers are shown as the last four digits only. The account holder can be a relative or friend of the employee." actions={<a className="btn sm" href={classic('Wages')}>Add or edit</a>}>
      <DataTable label="Bank accounts" rows={q.data?.items} loading={q.isLoading} rowKey={(b) => String(b.id)} empty="No bank details saved"
        cols={[
          { key: 'holder', label: 'Account holder', primary: true, render: (b) => <div className="primary-cell"><b>{b.name}</b><small>{b.employee_name && b.employee_name !== b.name ? `for ${b.employee_name}` : ''}{b.relation ? ` · ${b.relation}` : ''}</small></div> },
          { key: 'bank', label: 'Bank', render: (b) => `${b.bank} ····${b.last_four}` },
          { key: 'ifsc', label: 'IFSC', render: (b) => b.ifsc },
          { key: 'source', label: 'Used for', render: (b) => b.source || '—' },
          { key: 'uses', label: 'Payments', num: true, render: (b) => String(b.uses) },
          { key: 'state', label: 'Status', render: (b) => (b.archived ? <StatusBadge status="Closed" title="Archived" /> : <StatusBadge status="Approved" title="In use" />) },
        ]} />
    </Panel>
  );
}

function Integrations() {
  return (
    <div className="grid-2">
      <Panel title="Scanify" sub="Read-only: fetches plate counts and FE work. Fetching never creates wages or payments."><a className="btn" href={classic('Integrations')}>Open Scanify settings</a></Panel>
      <Panel title="WhatsApp" sub="Files sent to the business number arrive in the Inbox. Exported chats can be uploaded today."><a className="btn" href={classic('Workspace setup')}>Connection details</a></Panel>
    </div>
  );
}

function Audit() {
  const { reader } = useSession();
  const q = useQuery({ queryKey: ['audit'], queryFn: () => api<{ id: number; time: string; event: string; entity: string; entity_id: number; detail: string; actor: string }[]>('audit'), enabled: reader });
  if (!reader) return <Notice>The audit log is visible to Accounts, Signatory and Auditor logins.</Notice>;
  const ENT: Record<string, string> = { wage_comparison: 'Wage sheet', fs_expense_sheet: 'Supervisor expenses', claim: 'Claim', payment: 'Payment', person: 'Person', beneficiary: 'Bank details', fooding_roster: 'Fooding roster', fs_supervisor: 'Field supervisor' };
  return (
    <Panel flush title="Who did what" sub="Every financial action, newest first. This log cannot be edited.">
      <DataTable label="Audit log" rows={q.data} loading={q.isLoading} rowKey={(a) => String(a.id)} empty="Nothing recorded yet"
        cols={[
          { key: 'time', label: 'When', render: (a) => dateTime(a.time) },
          { key: 'who', label: 'Who', render: (a) => a.actor || '—' },
          { key: 'what', label: 'What', primary: true, render: (a) => <div className="primary-cell"><b>{a.event}</b><small>{ENT[a.entity] || a.entity} #{a.entity_id}{a.detail ? ' · ' + a.detail : ''}</small></div> },
        ]} />
    </Panel>
  );
}
