import { useQueries } from '@tanstack/react-query';
import { api } from './api';
import type { ViewerFile } from '../components/FileViewer';

/** Names and links for the original files behind a record. */
export function useDocs(docs: { id: number | null | undefined; label: string }[]): ViewerFile[] {
  const list = docs.filter((d): d is { id: number; label: string } => !!d.id);
  const results = useQueries({
    queries: list.map((d) => ({ queryKey: ['doc', d.id], queryFn: () => api<{ id: number; name: string }>('documents/' + d.id), staleTime: 300_000 })),
  });
  return list.flatMap((d, i) => {
    const r = results[i]?.data;
    return r ? [{ id: d.id, name: r.name, label: d.label, url: `/api/documents/${d.id}/original` }] : [];
  });
}
