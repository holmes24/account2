import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { History } from 'lucide-react';
import type { Status } from '../lib/types';
import { FileViewer, type ViewerFile } from './FileViewer';
import { Drawer } from './overlay';
import { Timeline, type TimelineEvent } from './Timeline';
import { Button, PageHeader, StatusFlow } from './ui';

/** One page layout for every record type: original document on the left, values, flags and
 *  calculation on the right, history in a side panel, and one primary action at the bottom. */
export function RecordLayout({
  crumbs, title, sub, status, skipVerified, files, facts, children, actions, why, history, headerActions,
}: {
  crumbs: { label: string; to: string }[]; title: string; sub?: ReactNode; status: Status; skipVerified?: boolean; files: ViewerFile[]; facts: ReactNode;
  children: ReactNode; actions?: ReactNode; why?: ReactNode; history: TimelineEvent[]; headerActions?: ReactNode;
}) {
  const [showHistory, setShowHistory] = useState(false);
  return (
    <>
      <PageHeader
        crumbs={crumbs.map((c, i) => <span key={c.to} className="row" style={{ gap: 6 }}>{i > 0 && '/'}<Link to={c.to}>{c.label}</Link></span>)}
        title={title} sub={sub}
        actions={<>{headerActions}<Button icon={<History size={16} />} onClick={() => setShowHistory(true)}>History ({history.length})</Button></>} />
      <StatusFlow status={status} skipVerified={skipVerified} />
      <div className={'record ' + (files.length ? '' : 'no-doc')}>
        {files.length > 0 && <FileViewer files={files} />}
        <div className="record-main">
          <section className="panel"><div className="panel-body"><dl className="facts">{facts}</dl></div></section>
          {children}
        </div>
      </div>
      {(actions || why) && (
        <div className="action-bar" role="region" aria-label="Actions">
          <span className="why">{why}</span>
          {actions}
        </div>
      )}
      {showHistory && (
        <Drawer title="History" sub="Every change, who made it and when." onClose={() => setShowHistory(false)}>
          <Timeline events={history} />
        </Drawer>
      )}
    </>
  );
}

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children}</dd></div>;
}

export const docFile = (id: number | null | undefined, name: string, label?: string): ViewerFile[] =>
  id ? [{ id, name, label, url: `/api/documents/${id}/original` }] : [];
