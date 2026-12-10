import { useState, type FormEvent } from 'react';
import { Layers3 } from 'lucide-react';
import { api } from '../../lib/api';
import { Button, Field, Input, Notice } from '../../components/ui';

export function LoginPage({ setup, onDone }: { setup: boolean; onDone: () => void }) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api(setup ? 'setup' : 'login', setup ? { name, login, password } : { login, password });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="login">
      <form className="panel" onSubmit={submit} aria-label={setup ? 'Set up workspace' : 'Sign in'}>
        <div className="panel-body stack" style={{ gap: 16 }}>
          <div className="brand" style={{ padding: 0 }}>
            <span className="brand-mark"><Layers3 size={17} /></span>
            <span className="brand-text">FieldLedger<small>Field operations finance</small></span>
          </div>
          <div>
            <h2>{setup ? 'Create the first Signatory login' : 'Sign in'}</h2>
            <p className="muted">{setup ? 'This person can add the team and approve payments.' : 'Use the login your Accounts team gave you.'}</p>
          </div>
          {error && <Notice tone="danger">{error}</Notice>}
          {setup && (
            <Field label="Your full name">{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} required autoComplete="name" />}</Field>
          )}
          <Field label="Login name">{(id) => <Input id={id} value={login} onChange={(e) => setLogin(e.target.value)} required autoComplete="username" autoFocus />}</Field>
          <Field label="Password" hint={setup ? 'At least 10 characters.' : undefined}>
            {(id, d) => <Input id={id} aria-describedby={d} type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete={setup ? 'new-password' : 'current-password'} />}
          </Field>
          <Button type="submit" variant="primary" loading={busy}>{setup ? 'Create workspace' : 'Sign in'}</Button>
          <a href="/" className="small">Open the classic FieldLedger screens instead</a>
        </div>
      </form>
    </main>
  );
}
