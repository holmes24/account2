import { useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query';
import { Camera, Search, UploadCloud } from 'lucide-react';
import { api, qs } from '../../lib/api';
import { dateTime } from '../../lib/format';
import type { DocumentRow, Page } from '../../lib/types';
import { DataTable } from '../../components/DataTable';
import { useToast } from '../../components/overlay';
import { Input, Notice, PageHeader, StatusBadge } from '../../components/ui';

const tone = (s: string) => (s === 'Ready for review' ? 'Submitted' : s === 'Failed' ? 'Rejected' : s === 'Verified' ? 'Approved' : s === 'Queued' || s === 'Reading' ? 'Draft' : s);

/** All uploads in one place: field sheets, Scanify exports, bills, WhatsApp files. */
export default function InboxPage() {
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const q = params.get('q') || '';
  const page = Number(params.get('page') || 1);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const list = useQuery({
    queryKey: ['documents', q, page], queryFn: () => api<Page<DocumentRow>>('v1/documents' + qs({ q, page, size: 50 })), placeholderData: keepPreviousData,
    refetchInterval: (query) => ((query.state.data?.items || []).some((d) => d.status === 'Queued' || d.status === 'Reading') ? 2000 : false),
  });
  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setError('');
    let done = 0;
    for (const f of Array.from(files)) {
      if (f.size > 25 * 1024 * 1024) { setError(`${f.name} is larger than 25 MB. Split it and upload the parts.`); continue; }
      const form = new FormData();
      form.append('file', f);
      form.append('channel', 'Web upload');
      try { await api('upload', form); done++; } catch (e) { setError(`${f.name}: ${(e as Error).message}`); }
    }
    setBusy(false);
    if (done) { toast(`${done} file${done === 1 ? '' : 's'} uploaded. Reading them now.`); qc.invalidateQueries({ queryKey: ['documents'] }); }
  };
  return (
    <>
      <PageHeader title="Inbox" sub="Every file that comes in: supervisor sheets, Scanify exports, bills and WhatsApp files. Values read from a file are only suggestions until a person checks them." />
      <div className={'dropzone ' + (over ? 'over' : '')}
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
        <UploadCloud size={28} aria-hidden />
        <p><b>{busy ? 'Uploading…' : 'Drop files here or click to choose'}</b></p>
        <p className="small">Excel, CSV, PDF, photos (JPG, PNG, WebP), Word, ZIP · up to 25 MB each</p>
        <button className="btn sm" style={{ marginTop: 8, marginRight: 8 }} onClick={(e) => { e.stopPropagation(); input.current?.click(); }}><UploadCloud size={14} />Choose files</button>
        <button className="btn sm" style={{ marginTop: 8 }} onClick={(e) => { e.stopPropagation(); camera.current?.click(); }}><Camera size={14} />Take a photo of a bill</button>
        <input ref={input} type="file" multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = ''; }} />
        <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={(e) => { upload(e.target.files); e.target.value = ''; }} />
      </div>
      {error && <Notice tone="danger">{error}</Notice>}
      <section className="panel">
        <div className="toolbar">
          <div className="input-group"><Search size={16} /><Input aria-label="Search files" placeholder="File name, sender…" defaultValue={q} onChange={(e) => { const v = e.target.value; const n = new URLSearchParams(params); v ? n.set('q', v) : n.delete('q'); n.delete('page'); setParams(n, { replace: true }); }} /></div>
        </div>
        <DataTable label="Uploaded files" rows={list.data?.items} loading={list.isLoading} rowKey={(d) => String(d.id)} onRow={(d) => nav('/inbox/' + d.id)}
          empty="No files yet" emptySub="Upload a supervisor sheet, a Scanify export or a bill to begin."
          page={list.data?.page} size={list.data?.size} total={list.data?.total} onPage={(p) => { const n = new URLSearchParams(params); n.set('page', String(p)); setParams(n); }}
          cols={[
            { key: 'name', label: 'File', primary: true, render: (d) => <div className="primary-cell"><b>{d.name}</b><small>{d.kind || 'Not read yet'}{d.owner_name ? ' · ' + d.owner_name : ''}</small></div> },
            { key: 'from', label: 'Came from', render: (d) => d.channel },
            { key: 'when', label: 'Received', render: (d) => dateTime(d.received) },
            { key: 'status', label: 'Status', render: (d) => <StatusBadge status={tone(d.review_status === 'Verified' ? 'Verified' : d.status)} title={d.error || d.status} /> },
          ]} />
      </section>
    </>
  );
}
