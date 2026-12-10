import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { Button, Field, Textarea } from './ui';

function useEscape(onClose: () => void) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [onClose]);
}

/** Keeps keyboard focus inside the dialog and returns it to where it was on close. */
function useFocusTrap(ref: React.RefObject<HTMLElement | null>) {
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const el = ref.current;
    const first = el?.querySelector<HTMLElement>('[autofocus], input, textarea, select, button:not([data-close])') ?? el;
    first?.focus();
    const h = (e: KeyboardEvent) => {
      if (e.key !== 'Tab' || !el) return;
      const f = Array.from(el.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])'));
      if (!f.length) return;
      const a = f[0]!, b = f[f.length - 1]!;
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); b.focus(); }
      else if (!e.shiftKey && document.activeElement === b) { e.preventDefault(); a.focus(); }
    };
    el?.addEventListener('keydown', h);
    return () => { el?.removeEventListener('keydown', h); prev?.focus?.(); };
  }, [ref]);
}

export function Dialog({ title, sub, onClose, children, footer, wide }: { title: string; sub?: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEscape(onClose);
  useFocusTrap(ref);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className={'dialog ' + (wide ? 'wide' : '')} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}>
        <header>
          <div>
            <h3>{title}</h3>
            {sub && <p>{sub}</p>}
          </div>
          <Button variant="ghost" data-close aria-label="Close" icon={<X size={16} />} onClick={onClose} />
        </header>
        <div className="body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </div>
    </div>
  );
}

export function Drawer({ title, sub, onClose, children, footer }: { title: string; sub?: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEscape(onClose);
  useFocusTrap(ref);
  return (
    <div className="overlay drawer-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside ref={ref} className="drawer" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}>
        <header>
          <div>
            <h3>{title}</h3>
            {sub && <p>{sub}</p>}
          </div>
          <Button variant="ghost" data-close aria-label="Close" icon={<X size={16} />} onClick={onClose} />
        </header>
        <div className="body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </aside>
    </div>
  );
}

/** A confirm step that can ask for a written reason. Replaces window.prompt / window.confirm. */
export function ConfirmDialog({
  title, sub, confirmLabel, tone = 'primary', note, noteLabel = 'Note', noteRequired, onConfirm, onClose, children,
}: {
  title: string; sub?: string; confirmLabel: string; tone?: 'primary' | 'danger'; note?: boolean; noteLabel?: string; noteRequired?: boolean;
  onConfirm: (note: string) => Promise<unknown>; onClose: () => void; children?: ReactNode;
}) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const go = async () => {
    if (noteRequired && text.trim().length < 3) return setError('Write a short reason (at least 3 letters). It is kept in the history.');
    setBusy(true);
    setError('');
    try {
      await onConfirm(text.trim());
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog title={title} sub={sub} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant={tone} loading={busy} onClick={go}>{confirmLabel}</Button></>}>
      {children}
      {note && (
        <Field label={noteLabel + (noteRequired ? '' : ' (optional)')} hint={noteRequired ? 'Required. Saved in the record history.' : 'Saved in the record history.'} error={error && noteRequired ? error : undefined}>
          {(id, d) => <Textarea id={id} aria-describedby={d} value={text} onChange={(e) => setText(e.target.value)} autoFocus />}
        </Field>
      )}
      {error && !(note && noteRequired) && <p className="error" role="alert" style={{ color: 'var(--danger)' }}>{error}</p>}
      {error && note && noteRequired && text.trim().length >= 3 && <p role="alert" style={{ color: 'var(--danger)' }}>{error}</p>}
    </Dialog>
  );
}

type ToastItem = { id: number; text: string; tone: 'ok' | 'error' };
const ToastCtx = createContext<(text: string, tone?: 'ok' | 'error') => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((text: string, tone: 'ok' | 'error' = 'ok') => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, text, tone }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === 'error' ? 9000 : 5000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={'toast ' + (t.tone === 'error' ? 'error' : '')} role={t.tone === 'error' ? 'alert' : 'status'}>
            <span>{t.text}</span>
            <button aria-label="Dismiss" onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))}><X size={14} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
