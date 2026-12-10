export type Role = 'Accounts' | 'Signatory' | 'PCS' | 'Auditor' | string;
export type RecordType = 'wage' | 'expense' | 'claim' | 'fooding';
export type Status = 'Draft' | 'Submitted' | 'Verified' | 'Approved' | 'Part paid' | 'Paid' | 'Held' | 'Rejected' | 'Closed';

export interface User {
  id: number;
  name: string;
  role: Role;
  ulb?: string;
}
export interface Session {
  setup: boolean;
  user: User | null;
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}
export interface WorkItem {
  key: string;
  type: RecordType;
  id: number;
  title: string;
  who: string;
  ulb: string;
  period_from: string;
  period_to: string;
  amount: string | null;
  status: Status;
  raw_status: string;
  waiting_on: string;
  problems: number;
  updated: string;
}
export interface Metric {
  key: string;
  label: string;
  value: string;
  kind: 'count' | 'money';
}
export interface Home {
  user_name: string;
  role: Role;
  queue: WorkItem[];
  metrics: Metric[];
  exceptions: { kind: string; text: string; link: string }[];
}
export interface Counts {
  approvals: number;
  mine: number;
  payments: number;
  drafts: number;
}
export interface Payable {
  key: string;
  type: RecordType;
  id: number;
  title: string;
  who: string;
  period_from: string;
  period_to: string;
  approved: string;
  paid: string;
  left: string;
  state: string;
}
export interface LedgerEntry {
  key: string;
  kind: string;
  date: string;
  paid_to: string;
  reference: string;
  amount: string;
  paid_from: string;
  record_type: RecordType | null;
  record_id: number | null;
  record_title: string;
  reversed: boolean;
  reverse_reason: string;
  recorded_by: string;
}
export interface SearchHit {
  type: string;
  id: number;
  title: string;
  detail: string;
  status: string;
}
export interface DocumentRow {
  id: number;
  name: string;
  channel: string;
  received: string;
  status: string;
  error: string;
  kind: string | null;
  owner_name: string | null;
  review_status: string | null;
}

export const CATS = ['h', 's', 'l', 'd', 'm'] as const;
export type Cat = (typeof CATS)[number];
export const CAT_LABEL: Record<Cat, string> = { h: 'House', s: 'Street', l: 'Liquid', d: 'Dump', m: 'Master plate' };

export interface WagePayee {
  id: number;
  name: string;
  person: number | null;
  beneficiary: number | null;
  rate: string;
  units: string;
  unrounded: string;
  amount: string;
  claim: number | null;
}
export interface WageLine {
  id: number;
  position: number;
  label: string;
  role: string;
  basis: string;
  team_rate: string | null;
  book_ref: string;
  accepted_total: number | null;
  rate_source: string;
  proposed: string | null;
  difference: string | null;
  remarks: string;
  explanation: string[];
  issues: string[];
  mismatch: Cat[];
  payees: WagePayee[];
  [k: string]: unknown;
}
export interface WageSheet {
  id: number;
  ulb: string;
  period_from: string;
  period_to: string;
  wage_type: string;
  accounts_source: string;
  accounts_doc: number | null;
  field_doc: number | null;
  pcs: number | null;
  status: string;
  unique_plates: string;
  workers: number;
  total: string;
  blocking: number;
  note: string;
  revises: number | null;
  version: number;
  pc_name: string;
  author_name: string | null;
  submitted_name: string | null;
  confirmed_name: string | null;
  approved_name: string | null;
  pcs_name: string | null;
  submitted: string | null;
  confirmed: string | null;
  approved: string | null;
  confirm_note: string;
  approve_note: string;
  closed_reason: string;
  issues?: string[];
  lines: WageLine[];
  history: { event: string; detail: string; time: string; name: string | null }[];
}
