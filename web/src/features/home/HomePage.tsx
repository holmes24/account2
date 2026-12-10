import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router';
import { AlertTriangle, CheckCircle2, ChevronRight, Upload } from 'lucide-react';
import { api } from '../../lib/api';
import { count, date, inr, period } from '../../lib/format';
import type { Home } from '../../lib/types';
import { recordPath, TypeIcon, TYPE_LABEL } from '../../lib/records';
import { useSession } from '../../app/session';
import { EmptyState, Kpi, PageHeader, Panel, Skeleton, StatusBadge } from '../../components/ui';

const ACTION: Record<string, string> = {
  Signatory: 'Approve or return',
  Accounts: 'Check and send for approval',
  'Project coordinator': 'Confirm the counts',
};

function linkFor(link: string): string {
  const [kind, id] = link.split(':');
  if (kind === 'wage_comparison') return recordPath('wage', Number(id));
  if (kind === 'claim') return recordPath('claim', Number(id));
  if (kind === 'payment') return '/work/advances';
  return '/';
}

export default function HomePage() {
  const { user, finance } = useSession();
  const nav = useNavigate();
  const home = useQuery({ queryKey: ['home'], queryFn: () => api<Home>('v1/home') });
  const h = home.data;
  const hour = new Date().getHours();
  const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const m = (key: string) => h?.metrics.find((x) => x.key === key);
  return (
    <>
      <PageHeader title={`${greet}, ${user.name.split(' ')[0]}`}
        sub={h ? (h.queue.length ? `${h.queue.length} record${h.queue.length === 1 ? ' needs' : 's need'} your action.` : 'Nothing is waiting for you right now.') : ' '}
        actions={finance && <Link className="btn primary" to="/inbox"><Upload size={16} />Upload a file</Link>} />
      {h && h.metrics.length > 0 && (
        <div className="kpis">
          {m('approved_payable') && <Kpi label="Approved, still to pay" value={inr(m('approved_payable')!.value)} tone="accent" onClick={() => nav('/payments')} />}
          {m('advances') && <Kpi label="Advances outstanding" value={inr(m('advances')!.value)} onClick={() => nav('/work/advances')} />}
          {m('overdue') && <Kpi label="Advances overdue for bills" value={count(m('overdue')!.value)} tone={Number(m('overdue')!.value) ? 'warn' : undefined} onClick={() => nav('/work/advances')} />}
          {m('bills_awaited') && <Kpi label="Bills awaited from supervisors" value={count(m('bills_awaited')!.value)} tone={Number(m('bills_awaited')!.value) ? 'warn' : undefined} onClick={() => nav('/work/expenses')} />}
          {m('documents') && <Kpi label="Uploaded files to check" value={count(m('documents')!.value)} onClick={() => nav('/inbox')} />}
        </div>
      )}
      <div className="grid-2" style={{ gridTemplateColumns: h?.exceptions.length ? 'minmax(0,3fr) minmax(0,2fr)' : '1fr' }}>
        <Panel flush title="Needs my action" sub="Oldest first. Open one to see the original beside the figures."
          actions={<Link to="/approvals" className="btn ghost sm">All approvals <ChevronRight size={14} /></Link>}>
          {home.isLoading ? <Skeleton rows={5} /> : !h?.queue.length ? (
            <EmptyState icon={<CheckCircle2 size={20} />} title="You are all caught up" sub="New sheets sent to you will appear here." />
          ) : (
            <div>
              {h.queue.map((x) => (
                <Link key={x.key} to={recordPath(x.type, x.id)} className="queue-item">
                  <span className="type-icon"><TypeIcon type={x.type} /></span>
                  <span style={{ minWidth: 0 }}>
                    <b>{x.who || x.title}</b>
                    <small>{TYPE_LABEL[x.type]} · {period(x.period_from, x.period_to)} · {ACTION[x.waiting_on] || 'Open'}</small>
                    {x.problems > 0 && <small className="flag" style={{ display: 'flex' }}><AlertTriangle size={12} />&nbsp;{x.problems} to check</small>}
                  </span>
                  <span className="num q-amount"><b>{inr(x.amount)}</b></span>
                  <span className="q-status"><StatusBadge status={x.status} title={x.raw_status} /></span>
                </Link>
              ))}
            </div>
          )}
        </Panel>
        {!!h?.exceptions.length && (
          <Panel flush title="Needs attention" sub="Problems found in the records.">
            {h.exceptions.map((e, i) => (
              <Link key={i} to={linkFor(e.link)} className="exception" style={{ color: 'inherit', textDecoration: 'none' }}>
                <AlertTriangle size={16} />
                <span><b>{e.kind}</b><br /><span className="muted">{e.text.replace(/\d{4}-\d{2}-\d{2}/g, (d) => date(d))}</span></span>
              </Link>
            ))}
          </Panel>
        )}
      </div>
    </>
  );
}
