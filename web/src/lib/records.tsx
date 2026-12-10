import { useQuery } from '@tanstack/react-query';
import { ClipboardList, ReceiptText, Users, Utensils, Wallet } from 'lucide-react';
import type { ReactNode } from 'react';
import { api } from './api';
import type { Counts, RecordType } from './types';

export const TYPE_LABEL: Record<RecordType, string> = { wage: 'Wage sheet', expense: 'Supervisor expenses', claim: 'Claim', fooding: 'Weekly fooding' };

export function recordPath(type: string, id: number): string {
  switch (type) {
    case 'wage': return `/work/wages/${id}`;
    case 'expense': return `/work/expenses/${id}`;
    case 'claim': return `/work/claims/${id}`;
    case 'fooding': return `/work/fooding/${id}`;
    case 'document': return `/inbox/${id}`;
    default: return '/payments?tab=ledger';
  }
}

export function TypeIcon({ type, size = 16 }: { type: string; size?: number }): ReactNode {
  if (type === 'wage') return <Users size={size} />;
  if (type === 'expense') return <ReceiptText size={size} />;
  if (type === 'fooding') return <Utensils size={size} />;
  if (type === 'payment') return <Wallet size={size} />;
  return <ClipboardList size={size} />;
}

export function useCounts() {
  return useQuery({ queryKey: ['counts'], queryFn: () => api<Counts>('v1/counts'), refetchInterval: 60_000 });
}
