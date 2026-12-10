import { forwardRef, useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react';
import { NavLink } from 'react-router';
import { AlertTriangle, CheckCircle2, Check, Info, XCircle, Inbox as InboxIcon } from 'lucide-react';
import type { Status } from '../lib/types';
import { inr } from '../lib/format';

type Variant = 'primary' | 'default' | 'ghost' | 'danger';
export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: 'sm' | 'md';
  loading?: boolean;
  icon?: ReactNode;
}
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'default', size = 'md', loading, icon, className = '', children, disabled, ...rest },
  ref,
) {
  const cls = ['btn', variant !== 'default' && variant, size === 'sm' && 'sm', loading && 'loading', !children && 'icon', className].filter(Boolean).join(' ');
  return (
    <button ref={ref} type="button" className={cls} disabled={disabled || loading} aria-busy={loading || undefined} {...rest}>
      {icon}
      {children}
    </button>
  );
});

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  children: (id: string, describedBy: string | undefined) => ReactNode;
}
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId();
  const hintId = hint || error ? id + '-hint' : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id, hintId)}
      {error ? <span id={hintId} className="error" role="alert">{error}</span> : hint ? <span id={hintId} className="hint">{hint}</span> : null}
    </div>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { money?: boolean }>(function Input({ money, className = '', ...rest }, ref) {
  return <input ref={ref} className={['input', money && 'money', className].filter(Boolean).join(' ')} inputMode={money ? 'decimal' : rest.inputMode} {...rest} />;
});
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={'select ' + (props.className || '')} />;
}
export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={'textarea ' + (props.className || '')} />;
}

export function Money({ value, strong }: { value: string | number | null | undefined; strong?: boolean }) {
  const text = inr(value);
  return strong ? <b className="num">{text}</b> : <span className="num">{text}</span>;
}

const STATUS_CLASS: Record<string, string> = {
  Draft: 'draft', Submitted: 'submitted', Verified: 'verified', Approved: 'approved', 'Part paid': 'partpaid', Paid: 'paid', Held: 'held', Rejected: 'rejected', Closed: 'closed',
  Unpaid: 'approved', 'Waiting for approval': 'submitted', Overdue: 'rejected', Settled: 'paid', Open: 'submitted',
};
export const STATUS_TEXT: Record<Status, string> = {
  Draft: 'Draft', Submitted: 'Submitted', Verified: 'Verified', Approved: 'Approved', 'Part paid': 'Part paid', Paid: 'Paid', Held: 'Held', Rejected: 'Rejected', Closed: 'Closed',
};
export function StatusBadge({ status, title }: { status: string; title?: string }) {
  return <span className={'badge ' + (STATUS_CLASS[status] || '')} title={title}>{status}</span>;
}

const FLOW: Status[] = ['Draft', 'Submitted', 'Verified', 'Approved', 'Paid'];
/** Draft → Submitted → Verified → Approved → Paid, with this record's position marked. */
export function StatusFlow({ status, skipVerified }: { status: Status; skipVerified?: boolean }) {
  const steps = FLOW.filter((s) => !(skipVerified && s === 'Verified'));
  const pos = status === 'Part paid' ? steps.indexOf('Approved') + 0.5 : steps.indexOf(status);
  if (pos < 0) return <StatusBadge status={status} />;
  return (
    <div className="flow" aria-label={`Status: ${status}`}>
      {steps.map((s, i) => {
        const done = i < pos || (status === 'Paid' && s === 'Paid');
        const now = i === Math.ceil(pos) && !done;
        return (
          <span key={s} style={{ display: 'contents' }}>
            {i > 0 && <span className={'flow-sep ' + (i <= pos ? 'done' : '')} />}
            <span className={'flow-step ' + (done ? 'done' : now ? 'now' : '')}>
              <span className="dot">{done && <Check size={11} strokeWidth={3} />}</span>
              {s === 'Paid' && status === 'Part paid' ? 'Part paid' : s}
            </span>
          </span>
        );
      })}
    </div>
  );
}

export function Notice({ tone = 'info', title, children }: { tone?: 'info' | 'warn' | 'danger' | 'ok'; title?: string; children?: ReactNode }) {
  const Icon = tone === 'warn' ? AlertTriangle : tone === 'danger' ? XCircle : tone === 'ok' ? CheckCircle2 : Info;
  return (
    <div className={'notice ' + tone} role={tone === 'danger' ? 'alert' : undefined}>
      <Icon size={16} aria-hidden />
      <div>
        {title && <b>{title}</b>}
        {children && <div>{children}</div>}
      </div>
    </div>
  );
}

export function EmptyState({ title, sub, icon, action }: { title: string; sub?: string; icon?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="icon">{icon ?? <InboxIcon size={20} />}</div>
      <b>{title}</b>
      {sub && <p>{sub}</p>}
      {action}
    </div>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="panel-body stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${90 - (i % 3) * 18}%` }} />
      ))}
    </div>
  );
}

export function PageHeader({ title, sub, actions, crumbs }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; crumbs?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        {crumbs && <div className="crumbs">{crumbs}</div>}
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

export interface TabItem {
  key: string;
  label: string;
  count?: number;
  to?: string;
}
export function Tabs({ items, active, onChange }: { items: TabItem[]; active: string; onChange?: (key: string) => void }) {
  return (
    <div className="tabs" role="tablist">
      {items.map((t) =>
        t.to ? (
          <NavLink key={t.key} to={t.to} role="tab" aria-selected={active === t.key} className={active === t.key ? 'active' : ''}>
            {t.label}
            {t.count !== undefined && <span className="tab-count">{t.count}</span>}
          </NavLink>
        ) : (
          <button key={t.key} role="tab" aria-selected={active === t.key} className={active === t.key ? 'active' : ''} onClick={() => onChange?.(t.key)}>
            {t.label}
            {t.count !== undefined && <span className="tab-count">{t.count}</span>}
          </button>
        ),
      )}
    </div>
  );
}

export function Kpi({ label, value, tone, onClick }: { label: string; value: ReactNode; tone?: 'warn' | 'accent'; onClick?: () => void }) {
  const body = (
    <>
      <small>{label}</small>
      <b>{value}</b>
    </>
  );
  return onClick ? (
    <button type="button" className={'kpi ' + (tone || '')} onClick={onClick}>{body}</button>
  ) : (
    <div className={'kpi ' + (tone || '')}>{body}</div>
  );
}

export function Panel({ title, sub, actions, children, flush }: { title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className="panel">
      {(title || actions) && (
        <div className="panel-head">
          <div>
            {title && <h3>{title}</h3>}
            {sub && <p>{sub}</p>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {flush ? children : <div className="panel-body">{children}</div>}
    </section>
  );
}
