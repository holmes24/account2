import { Link, useParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { api, classic } from '../../lib/api';
import { dateTime } from '../../lib/format';
import { FileViewer } from '../../components/FileViewer';
import { Notice, PageHeader, Panel, Skeleton, StatusBadge } from '../../components/ui';

interface Doc { id: number; name: string; channel: string; received: string; status: string; error: string; result: { kind?: string; text?: string; method?: string; candidates?: { category?: string; amount?: string; date?: string; description?: string }[] } | null }

export default function DocumentPage() {
  const id = Number(useParams().id);
  const q = useQuery({ queryKey: ['doc-full', id], queryFn: () => api<Doc>('documents/' + id) });
  if (q.isLoading) return <div className="panel"><Skeleton rows={6} /></div>;
  if (!q.data) return <Notice tone="danger">{(q.error as Error)?.message || 'This file could not open.'}</Notice>;
  const d = q.data;
  const c = d.result?.candidates || [];
  return (
    <>
      <PageHeader crumbs={<Link to="/inbox">Inbox</Link>} title={d.name} sub={<>{d.channel} · {dateTime(d.received)} · <StatusBadge status={d.status} /></>} />
      <div className="record">
        <FileViewer files={[{ id: d.id, name: d.name, url: `/api/documents/${d.id}/original` }]} />
        <div className="record-main">
          {d.error && <Notice tone="danger" title="Could not read this file">{d.error}</Notice>}
          <Panel title="What was read" sub={d.result?.method ? `Read by: ${d.result.method}. These are suggestions; check them against the original.` : undefined}>
            <dl className="facts"><div><dt>Looks like</dt><dd>{d.result?.kind || 'Not known yet'}</dd></div><div><dt>Suggested lines</dt><dd>{c.length}</dd></div></dl>
          </Panel>
          {c.length > 0 && (
            <Panel flush title="Suggested lines">
              <table className="dt cards" aria-label="Suggested lines"><thead><tr><th>Date</th><th>Category</th><th>Details</th><th className="num">Amount</th></tr></thead>
                <tbody>{c.slice(0, 100).map((x, i) => <tr key={i}><td data-label="Date">{x.date || '—'}</td><td data-label="Category">{x.category || '—'}</td><td data-label="Details">{x.description || ''}</td><td className="num" data-label="Amount">{x.amount || '—'}</td></tr>)}</tbody></table>
            </Panel>
          )}
          {d.result?.text && <Panel title="Text found in the file"><pre style={{ whiteSpace: 'pre-wrap', margin: 0, maxHeight: 320, overflow: 'auto', fontSize: 12 }}>{d.result.text.slice(0, 6000)}</pre></Panel>}
          <p className="muted small">To turn this file into a wage sheet or an expense claim, use the <a href={classic('Document inbox')}>classic view</a> for now.</p>
        </div>
      </div>
    </>
  );
}
