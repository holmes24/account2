/** Screen words live here so Hindi and Marathi can be added as two more dictionaries.
 *  Only English is filled in today; a missing key falls back to English. */
const en = {
  home: 'Home',
  inbox: 'Inbox',
  work: 'Work',
  approvals: 'Approvals',
  payments: 'Payments',
  reports: 'Reports',
  settings: 'Settings',
  search: 'Search records, people, UTR…',
  needsAction: 'Needs my action',
  signOut: 'Sign out',
  classic: 'Classic view',
} as const;

export type Key = keyof typeof en;
const dictionaries: Record<string, Partial<Record<Key, string>>> = { en, hi: {}, mr: {} };
let lang = 'en';
export function setLanguage(code: string) {
  if (dictionaries[code]) lang = code;
}
export function t(key: Key): string {
  return dictionaries[lang]?.[key] ?? en[key];
}
