import { useSession } from '../../app/session';
import { PageHeader, Notice } from '../../components/ui';
import { WorkList } from '../work/WorkList';

/** One approval inbox for wage sheets, supervisor expenses, claims and fooding rosters. */
export default function ApprovalsPage() {
  const { user, signatory } = useSession();
  const tabs = [
    { key: 'mine', label: 'Waiting for me' },
    { key: 'waiting', label: 'All waiting' },
    { key: 'approved', label: 'Approved, not fully paid' },
    { key: 'rejected', label: 'Rejected / returned' },
  ];
  return (
    <>
      <PageHeader title="Approvals" sub="Every record waiting for a decision, whatever its type. Open one to review it beside its original and decide." />
      {signatory && <Notice tone="info">Approving a sheet does not pay anyone. Payments are recorded separately, under Payments, with the bank reference.</Notice>}
      {user.role === 'PCS' && <Notice tone="info">You see the sheets of your own team. Confirm the counts you have checked; the Signatory approves after you.</Notice>}
      <WorkList tabs={tabs} defaultTab="mine" showType emptyText="Nothing is waiting here" />
    </>
  );
}
