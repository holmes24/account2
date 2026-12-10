/** Display helpers. Amounts arrive as decimal strings and are only formatted here, never added up:
 *  totals come from the server, which uses Decimal. */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** Indian digit grouping on the string itself (12,34,567.50) so no precision is lost. */
export function inr(value: string | number | null | undefined, opts: { symbol?: boolean; blank?: string } = {}): string {
  if (value === null || value === undefined || value === '') return opts.blank ?? '—';
  let s = String(value).trim();
  const neg = s.startsWith('-');
  if (neg) s = s.slice(1);
  let [whole, frac = ''] = s.split('.');
  whole = whole.replace(/^0+(?=\d)/, '');
  frac = frac.replace(/0+$/, '');
  if (frac.length === 1) frac += '0';
  let grouped = whole;
  if (whole.length > 3) {
    const last3 = whole.slice(-3);
    const rest = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
    grouped = rest + ',' + last3;
  }
  return (neg ? '−' : '') + (opts.symbol === false ? '' : '₹') + grouped + (frac ? '.' + frac : '');
}

export function count(n: number | string | null | undefined): string {
  if (n === null || n === undefined || n === '') return '—';
  return inr(String(n), { symbol: false });
}

/** DD MMM YYYY, read from the ISO date text (no time-zone shift). */
export function date(value: string | null | undefined): string {
  if (!value) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!m) return value;
  return `${m[3]} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const day = String(d.getDate()).padStart(2, '0');
  const time = d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
  return `${day} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${time}`;
}

export function period(from?: string | null, to?: string | null): string {
  if (!from && !to) return '—';
  if (from && to && from.slice(0, 7) === to.slice(0, 7)) {
    const a = date(from), b = date(to);
    return `${a.slice(0, 2)}–${b}`;
  }
  return `${date(from)} – ${date(to)}`;
}

export function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('') || '?';
}

export function plural(n: number, one: string, many = one + 's'): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function todayISO(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
