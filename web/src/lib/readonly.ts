// The console is read-only: refuse statements that write before they reach the engine.
// (The worker store is writable because it was bulk-loaded; App also reloads the
// graph if a statement slips through and reports writes in its stats.)

const WRITE = /(?<![.\w$])(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|FOREACH|LOAD\s+CSV|ALTER|RENAME|GRANT|DENY|REVOKE)\b/i;
const READ_PROCEDURES = /^(db\.(labels|relationshipTypes|propertyKeys|indexes|constraints|schema\.\w+)|dbms\.(components|procedures|functions))$/i;

/** The first write clause in `cypher`, or null if it only reads. */
export function writeClause(cypher: string): string | null {
  const code = cypher
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/\/\/[^\n]*/g, ' ')
    .replace(/'(?:[^'\\]|\\.)*'/g, "''")
    .replace(/"(?:[^"\\]|\\.)*"/g, '""')
    .replace(/`[^`]*`/g, '``');
  const m = WRITE.exec(code);
  if (m) return m[1].toUpperCase().replace(/\s+/g, ' ');
  for (const call of code.matchAll(/\bCALL\s+([A-Za-z_][\w.]*)/gi)) {
    if (!READ_PROCEDURES.test(call[1])) return `CALL ${call[1]}`;
  }
  return null;
}

/** True if an envelope's stats report any write. */
export function wroteSomething(stats: Record<string, number> | undefined): boolean {
  return Object.entries(stats ?? {}).some(
    ([k, v]) => /created|deleted|set|added|removed/i.test(k) && typeof v === 'number' && v > 0,
  );
}
