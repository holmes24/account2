import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router';
import { BarChart3, Briefcase, CheckSquare, Home, Inbox, Layers3, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Search, Settings, Wallet, ExternalLink } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { initials } from '../lib/format';
import { t } from '../lib/i18n';
import { useCounts } from '../lib/records';
import { useSession } from './session';
import { CommandPalette } from './CommandPalette';

export function Shell() {
  const { user, finance, reader } = useSession();
  const qc = useQueryClient();
  const counts = useCounts();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('fl2-nav') === 'small');
  const [open, setOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette(true); }
      if (e.key === '/' && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)) { e.preventDefault(); setPalette(true); }
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);
  const c = counts.data;
  const items = [
    { to: '/', label: t('home'), icon: Home, count: c?.mine, hot: true, end: true },
    { to: '/inbox', label: t('inbox'), icon: Inbox },
    { to: '/work', label: t('work'), icon: Briefcase, count: finance ? c?.drafts : undefined },
    { to: '/approvals', label: t('approvals'), icon: CheckSquare, count: c?.approvals },
    ...(finance ? [{ to: '/payments', label: t('payments'), icon: Wallet, count: c?.payments }] : []),
    ...(reader ? [{ to: '/reports', label: t('reports'), icon: BarChart3 }] : []),
    { to: '/settings', label: t('settings'), icon: Settings },
  ];
  const toggle = () => { const v = !collapsed; setCollapsed(v); localStorage.setItem('fl2-nav', v ? 'small' : 'full'); };
  const signOut = async () => { await api('logout', {}); qc.clear(); location.reload(); };
  return (
    <div className={'shell ' + (collapsed ? 'collapsed ' : '') + (open ? 'nav-open' : '')}>
      <a className="skip" href="#main">Skip to content</a>
      {open && <button className="scrim" aria-label="Close menu" onClick={() => setOpen(false)} />}
      <aside className="sidebar" aria-label="Main menu">
        <div className="brand">
          <span className="brand-mark"><Layers3 size={17} /></span>
          <span className="brand-text">FieldLedger<small>Field operations finance</small></span>
        </div>
        <nav className="nav">
          {items.map(({ to, label, icon: Icon, count, hot, end }) => (
            <NavLink key={to} to={to} end={end} title={collapsed ? label : undefined}>
              <Icon size={18} aria-hidden />
              <span>{label}</span>
              {!!count && <em className={'count ' + (hot ? 'hot' : '')} aria-label={`${count} waiting`}>{count}</em>}
            </NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <button onClick={() => (location.href = '/')} title="The previous FieldLedger screens, for work not yet moved here">
            <ExternalLink size={18} /><span>{t('classic')}</span>
          </button>
          <button className="collapse-btn" onClick={toggle} aria-label={collapsed ? 'Expand menu' : 'Collapse menu'}>
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}<span>Collapse menu</span>
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="btn ghost icon menu-btn" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={18} /></button>
          <button className="search-trigger" onClick={() => setPalette(true)} aria-label="Search (Ctrl+K)">
            <Search size={16} /><span>{t('search')}</span><kbd>Ctrl K</kbd>
          </button>
          <div className="spacer" />
          <button className="user-chip" onClick={signOut} title={t('signOut')}>
            <span className="avatar" aria-hidden>{initials(user.name)}</span>
            <span className="who"><b>{user.name}</b><small>{user.role}</small></span>
            <LogOut size={15} aria-label={t('signOut')} />
          </button>
        </header>
        <main id="main" className="content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} />}
    </div>
  );
}
