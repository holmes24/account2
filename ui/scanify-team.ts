export function scanifyTeam(label: string) {
 const names = label.replace(/\bfe\s*\)?\s*$/i, '').split(/\s*&\s*|\s+[x×]\s+/i)
   .map(name => name.trim()).filter(Boolean);
 return names.length > 1 ? names : [label];
}
