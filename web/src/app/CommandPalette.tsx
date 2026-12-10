import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, Search } from 'lucide-react';
import { api } from '../lib/api';
import type { SearchHit } from '../lib/types';
import { recordPath, TypeIcon } from '../lib/records';
import { StatusBadge } from '../components/ui';

const PLACES = [
  { title: 'Home: what needs my action', to: '/' },
  { title: 'Inbox: uploaded files', to: '/inbox' },
  { title: 'Wage sheets', to: '/work/wages' },
  { title: 'Supervisor expenses', to: '/work/expenses' },
  { title: 'Weekly fooding', to: '/work/fooding' },
  { title: 'Advances', to: '/work/advances' },
  { title: 'Approvals waiting', to: '/approvals' },
  { title: 'Payments: still to pay', to: '/payments' },
  { title: 'Payments: ledger of everything paid', to: '/payments?tab=ledger' },
  { title: 'Reports', to: '/reports' },
  { title: 'Settings: team', to: '/settings/team' },
  { title: 'Settings: expense limits', to: '/settings/rates' },
  { title: 'Settings: bank details', to: '/settings/bank' },
  { title: 'Settings: who did what (audit)', to: '/settings/audit' },
];

export function CommandPalette({ onClose }: { onClose: () => void }) {
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  const [sel, setSel] = useState(0);
  const nav = useNavigate();
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  useEffect(() => { const h = setTimeout(() => setDebounced(q.trim()), 200); return () => clearTimeout(h); }, [q]);
  const hits = useQuery({ queryKey: ['search', debounced], queryFn: () => api<SearchHit[]>('v1/search?q=' + encodeURIComponent(debounced)), enabled: debounced.length >= 2 });
  const places = useMemo(() => PLACES.filter((p) => !q || p.title.toLowerCase().includes(q.toLowerCase())).slice(0, q ? 4 : 8), [q]);
  const options = [
    ...(hits.data || []).map((h) => ({ key: `${h.type}-${h.id}-${h.title}`, title: h.title, detail: h.detail, status: h.status, type: h.type, to: recordPath(h.type, h.id) })),
    ...places.map((p) => ({ key: p.to, title: p.title, detail: 'Go to page', status: '', type: 'place', to: p.to })),
  ];
  useEffect(() => setSel(0), [debounced]);
  const go = (to: string) => { onClose(); nav(to); };
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search">
        <div className="input-group">
          <Search size={18} />
          <input ref={ref} value={q} placeholder="Search wage sheets, supervisors, ULBs, UTR, files…" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="palette-list"
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
              if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(options.length - 1, s + 1)); }
              if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
              if (e.key === 'Enter' && options[sel]) go(options[sel].to);
            }} />
        </div>
        <ul id="palette-list" role="listbox">
          {debounced.length >= 2 && hits.isFetching && <li className="group">Searching…</li>}
          {debounced.length >= 2 && hits.data && !hits.data.length && <li className="group">No records match “{debounced}”.</li>}
          {options.map((o, i) => (
            <li key={o.key}>
              <button role="option" aria-selected={i === sel} onMouseEnter={() => setSel(i)} onClick={() => go(o.to)}>
                {o.type === 'place' ? <ArrowRight size={16} /> : <TypeIcon type={o.type} />}
                <span style={{ flex: 1, minWidth: 0 }}>{o.title}<small>{o.detail}</small></span>
                {o.status && o.status !== 'Payment' && <StatusBadge status={o.status} />}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
