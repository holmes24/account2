import type { ReactNode } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button, EmptyState, Skeleton } from './ui';

export interface Column<T> {
  key: string;
  label: string;
  num?: boolean;
  primary?: boolean;
  render: (row: T) => ReactNode;
  footer?: ReactNode;
  width?: number | string;
}

/** Table with sticky header and totals row. On a phone it turns into one card per row. */
export function DataTable<T>({
  rows, cols, rowKey, onRow, loading, empty, emptySub, selected, footer, page, size, total, onPage, label,
}: {
  rows: T[] | undefined; cols: Column<T>[]; rowKey: (r: T) => string; onRow?: (r: T) => void; loading?: boolean; empty: string; emptySub?: string;
  selected?: string | null; footer?: boolean; page?: number; size?: number; total?: number; onPage?: (p: number) => void; label: string;
}) {
  if (loading && !rows) return <Skeleton rows={6} />;
  if (!rows?.length) return <EmptyState title={empty} sub={emptySub} />;
  const pages = total && size ? Math.max(1, Math.ceil(total / size)) : 1;
  return (
    <>
      <div className="table-wrap" tabIndex={0} role="region" aria-label={label}>
        <table className="dt cards" aria-label={label}>
          <thead>
            <tr>{cols.map((c) => <th key={c.key} className={c.num ? 'num' : ''} style={{ width: c.width }}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const k = rowKey(r);
              return (
                <tr key={k} className={(onRow ? 'clickable ' : '') + (selected === k ? 'selected' : '')} onClick={onRow ? () => onRow(r) : undefined}
                  onKeyDown={onRow ? (e) => { if (e.key === 'Enter') onRow(r); } : undefined} tabIndex={onRow ? 0 : undefined}>
                  {cols.map((c) => (
                    <td key={c.key} data-label={c.label} className={(c.num ? 'num ' : '') + (c.primary ? 'primary-cell' : '')}>{c.render(r)}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
          {footer && (
            <tfoot>
              <tr>{cols.map((c) => <td key={c.key} className={c.num ? 'num' : ''}>{c.footer}</td>)}</tr>
            </tfoot>
          )}
        </table>
      </div>
      {onPage && total !== undefined && size !== undefined && page !== undefined && total > size && (
        <nav className="pager" aria-label="Pages">
          <span>{(page - 1) * size + 1}–{Math.min(page * size, total)} of {total}</span>
          <div className="row">
            <Button size="sm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)} icon={<ChevronLeft size={14} />} />
            <span>Page {page} of {pages}</span>
            <Button size="sm" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)} icon={<ChevronRight size={14} />} />
          </div>
        </nav>
      )}
    </>
  );
}
