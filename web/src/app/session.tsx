import { createContext, useContext, type ReactNode } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import type { Session, User } from '../lib/types';
import { LoginPage } from '../features/auth/LoginPage';

interface Ctx {
  user: User;
  finance: boolean;
  signatory: boolean;
  reader: boolean;
  refresh: () => void;
}
const SessionCtx = createContext<Ctx | null>(null);

export function useSession(): Ctx {
  const c = useContext(SessionCtx);
  if (!c) throw new Error('useSession outside SessionGate');
  return c;
}

/** Shows the sign-in page until there is a signed-in user. */
export function SessionGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['session'], queryFn: () => api<Session>('session'), staleTime: 60_000 });
  if (q.isLoading) return <div className="login"><p className="muted">Opening FieldLedger…</p></div>;
  if (q.isError) return <div className="login"><p role="alert">Could not reach the FieldLedger server. Start it with “Start FieldLedger.cmd” and reload this page.</p></div>;
  const s = q.data!;
  if (!s.user) return <LoginPage setup={s.setup} onDone={() => qc.invalidateQueries()} />;
  const role = s.user.role;
  const value: Ctx = {
    user: s.user,
    finance: role === 'Accounts' || role === 'Signatory',
    signatory: role === 'Signatory',
    reader: role === 'Accounts' || role === 'Signatory' || role === 'Auditor',
    refresh: () => qc.invalidateQueries(),
  };
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}
