import { useParams } from 'react-router';
import { Plus } from 'lucide-react';
import { classic } from '../../lib/api';
import { useSession } from '../../app/session';
import { PageHeader, Tabs } from '../../components/ui';
import { WorkList } from './WorkList';
import AdvancesPanel from '../advances/AdvancesPanel';

const AREAS = [
  { key: 'wages', label: 'Wages', to: '/work/wages' },
  { key: 'expenses', label: 'Expenses', to: '/work/expenses' },
  { key: 'fooding', label: 'Fooding', to: '/work/fooding' },
  { key: 'advances', label: 'Advances', to: '/work/advances' },
];

const STATUS_TABS = [
  { key: '', label: 'All' },
  { key: 'drafts', label: 'Drafts' },
  { key: 'waiting', label: 'Waiting for approval' },
  { key: 'approved', label: 'Approved, to pay' },
  { key: 'paid', label: 'Paid' },
  { key: 'rejected', label: 'Rejected / closed' },
];

const INFO: Record<string, { title: string; sub: string; type: string; newLabel: string; classicPage: string; empty: string }> = {
  wages: { title: 'Wages', sub: 'Wage sheets made by comparing the supervisor’s counts with Scanify or the Accounts workbook. The lower count in each category is used.', type: 'wage,claim', newLabel: 'New wage sheet', classicPage: 'Wages', empty: 'No wage sheets yet' },
  expenses: { title: 'Expenses', sub: 'Field supervisor expense sheets and other expense claims, checked line by line against the expense limits.', type: 'expense', newLabel: 'New expense sheet', classicPage: 'Expenses', empty: 'No expense sheets yet' },
  fooding: { title: 'Fooding', sub: 'Weekly meal rosters, Monday to Sunday, confirmed by the project coordinator and approved by a Signatory.', type: 'fooding', newLabel: 'Prepare weekly roster', classicPage: 'Fooding', empty: 'No weekly rosters yet' },
};

export default function WorkPage() {
  const { area = 'wages' } = useParams();
  const { finance } = useSession();
  const info = INFO[area];
  return (
    <>
      <PageHeader title="Work" sub="Every sheet and claim your team prepares, in one place."
        actions={info && finance && <a className="btn primary" href={classic(info.classicPage)} title="Opens in the classic screens for now"><Plus size={16} />{info.newLabel}</a>} />
      <Tabs items={AREAS} active={area} />
      {area === 'advances' ? <AdvancesPanel /> : info ? (
        <>
          <p className="muted">{info.sub}</p>
          <WorkList key={area} type={info.type} tabs={STATUS_TABS} emptyText={info.empty} showType={area === 'wages'} />
        </>
      ) : null}
    </>
  );
}
