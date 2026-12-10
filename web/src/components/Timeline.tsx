import { dateTime } from '../lib/format';

export interface TimelineEvent {
  event: string;
  detail?: unknown;
  time: string;
  who?: string | null;
}

/** History entries can hold structured details; show them as plain sentences, never as JSON. */
function sentence(detail: unknown): string {
  if (detail === null || detail === undefined || detail === '') return '';
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map(sentence).filter(Boolean).join('; ');
  if (typeof detail === 'object') {
    return Object.entries(detail as Record<string, unknown>)
      .filter(([, v]) => v !== '' && v !== null && v !== undefined && !(Array.isArray(v) && !v.length))
      .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${sentence(v)}`)
      .join('; ');
  }
  return String(detail);
}

export function Timeline({ events }: { events: TimelineEvent[] }) {
  if (!events.length) return <p className="muted">No history yet.</p>;
  return (
    <ol className="timeline">
      {events.map((e, i) => (
        <li key={i}>
          <b>{e.event}</b>
          {sentence(e.detail) && <div className="muted">{sentence(e.detail)}</div>}
          <small>{dateTime(e.time)}{e.who ? ` · ${e.who}` : ''}</small>
        </li>
      ))}
    </ol>
  );
}
