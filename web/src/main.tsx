import { StrictMode, lazy, Suspense, Component, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider, Navigate, useRouteError } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import './styles.css';
import { SessionGate } from './app/session';
import { Shell } from './app/Shell';
import { ToastProvider } from './components/overlay';
import { Skeleton, Notice } from './components/ui';

// Each area loads on first visit.
const HomePage = lazy(() => import('./features/home/HomePage'));
const InboxPage = lazy(() => import('./features/inbox/InboxPage'));
const DocumentPage = lazy(() => import('./features/inbox/DocumentPage'));
const WorkPage = lazy(() => import('./features/work/WorkPage'));
const WageRecord = lazy(() => import('./features/wages/WageRecord'));
const ExpenseRecord = lazy(() => import('./features/expenses/ExpenseRecord'));
const ClaimRecord = lazy(() => import('./features/claims/ClaimRecord'));
const FoodingRecord = lazy(() => import('./features/claims/FoodingRecord'));
const ApprovalsPage = lazy(() => import('./features/approvals/ApprovalsPage'));
const PaymentsPage = lazy(() => import('./features/payments/PaymentsPage'));
const PayFlow = lazy(() => import('./features/payments/PayFlow'));
const ReportsPage = lazy(() => import('./features/reports/ReportsPage'));
const SettingsPage = lazy(() => import('./features/settings/SettingsPage'));

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 15_000, retry: (n, e) => n < 1 && !(e as { status?: number }).status, refetchOnWindowFocus: true } },
});

function RouteError() {
  const e = useRouteError() as Error;
  return <div className="content"><Notice tone="danger" title="This page could not open">{e?.message || 'Unknown error'}. <a href="/v2/">Go to Home</a></Notice></div>;
}

class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (this.state.error) return <Notice tone="danger" title="Something on this page failed">{this.state.error.message}. Reload the page; your saved work is safe.</Notice>;
    return this.props.children;
  }
}

const page = (el: ReactNode) => <Boundary><Suspense fallback={<div className="panel"><Skeleton rows={6} /></div>}>{el}</Suspense></Boundary>;

const router = createBrowserRouter(
  [
    {
      element: <SessionGate><Shell /></SessionGate>,
      errorElement: <RouteError />,
      children: [
        { index: true, element: page(<HomePage />) },
        { path: 'inbox', element: page(<InboxPage />) },
        { path: 'inbox/:id', element: page(<DocumentPage />) },
        { path: 'work', element: <Navigate to="/work/wages" replace /> },
        { path: 'work/wages/:id', element: page(<WageRecord />) },
        { path: 'work/expenses/:id', element: page(<ExpenseRecord />) },
        { path: 'work/claims/:id', element: page(<ClaimRecord />) },
        { path: 'work/fooding/:id', element: page(<FoodingRecord />) },
        { path: 'work/:area', element: page(<WorkPage />) },
        { path: 'approvals', element: page(<ApprovalsPage />) },
        { path: 'payments', element: page(<PaymentsPage />) },
        { path: 'payments/pay/:type/:id', element: page(<PayFlow />) },
        { path: 'reports', element: page(<ReportsPage />) },
        { path: 'reports/:name', element: page(<ReportsPage />) },
        { path: 'settings', element: <Navigate to="/settings/team" replace /> },
        { path: 'settings/:section', element: page(<SettingsPage />) },
        { path: '*', element: <Navigate to="/" replace /> },
      ],
    },
  ],
  { basename: '/v2' },
);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
