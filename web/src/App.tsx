// Errata explorer: the sealed exam cycle, loaded into relate (WASM) in a worker,
// explored through the same named Cypher queries the CLI and MCP server run.
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { Console } from './components/Console.tsx';
import { createEngine, type Engine, type LoadStats } from './engine/client.ts';
import { ExplorerContext, type Explorer, type NamedQuery, type Tab } from './lib/explorer.ts';
import { ms, num, short } from './lib/format.ts';
import { BatchTab } from './tabs/BatchTab.tsx';
import { CertificateTab } from './tabs/CertificateTab.tsx';
import { StudentTab } from './tabs/StudentTab.tsx';

const STEM = './data/exam_cycle_2026';

const TABS: { id: Tab; label: string }[] = [
  { id: 'batch', label: 'Batch blast radius & escrow' },
  { id: 'student', label: 'Student explain' },
  { id: 'cert', label: 'Certificate verifier' },
];

interface Route {
  tab: Tab;
  batch: string;
  student: string;
  cert: string;
}

const DEFAULT_ROUTE: Route = { tab: 'batch', batch: 'BATCH-CS204-B3', student: 'STU-0142', cert: 'CERT-2026-0142' };

function readHash(prev: Route): Route {
  const m = /^#\/(batch|student|cert)(?:\/(.+))?$/.exec(location.hash);
  if (!m) return prev;
  const tab = m[1] as Tab;
  const id = m[2] ? decodeURIComponent(m[2]) : prev[tab];
  return { ...prev, tab, [tab]: id };
}

const hashOf = (r: Route) => `#/${r.tab}/${encodeURIComponent(r[r.tab])}`;

async function firstToken(url: string): Promise<string | null> {
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return (await res.text()).trim().split(/\s+/)[0] || null;
  } catch {
    return null;
  }
}

interface Loaded {
  engine: Engine;
  stats: LoadStats;
  queries: Map<string, NamedQuery>;
  fingerprint: string | null;
  fileSha: string | null;
}

export default function App() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [route, setRoute] = useState<Route>(() => readHash(DEFAULT_ROUTE));
  const [consoleDraft, setConsoleDraft] = useState<{ cypher: string; params: Record<string, unknown>; n: number } | null>(
    null,
  );
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    const e = createEngine(`${STEM}.seed.json`);
    let live = true;
    Promise.all([
      e.ready,
      fetch('./data/queries.json').then((r) => {
        if (!r.ok) throw new Error(`fetching queries.json: ${r.status} ${r.statusText}`);
        return r.json() as Promise<NamedQuery[]>;
      }),
      firstToken(`${STEM}.fingerprint`),
      firstToken(`${STEM}.sha256`),
    ]).then(
      ([stats, queries, fingerprint, fileSha]) => {
        if (live) setLoaded({ engine: e, stats, queries: new Map(queries.map((q) => [q.name, q])), fingerprint, fileSha });
      },
      (err: Error) => live && setFailure(err.message),
    );
    return () => {
      live = false;
      e.terminate();
    };
  }, []);

  useEffect(() => {
    const onHash = () => setRoute((r) => readHash(r));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const navigate = useCallback((next: Route) => {
    setRoute(next);
    if (location.hash !== hashOf(next)) history.pushState(null, '', hashOf(next));
  }, []);

  const go = useCallback(
    (tab: Tab, id: string) => {
      navigate({ ...route, tab, [tab]: id });
      window.scrollTo({ top: 0 });
    },
    [navigate, route],
  );

  const explorer = useMemo<Explorer | null>(
    () =>
      loaded
        ? {
            engine: loaded.engine,
            queries: loaded.queries,
            go,
            openConsole: (cypher, params = {}) => setConsoleDraft((d) => ({ cypher, params, n: (d?.n ?? 0) + 1 })),
          }
        : null,
    [loaded, go],
  );

  const onTabKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (i + step + TABS.length) % TABS.length;
    navigate({ ...route, tab: TABS[next].id });
    tabRefs.current[next]?.focus();
  };

  return (
    <div className="app">
      <header className="masthead">
        <div className="brand">
          <h1>Errata</h1>
          <p>
            Every correction to an exam result, traced through the graph. Kaveri Valley University (synthetic), May
            2026 examinations.
          </p>
        </div>
        <button
          type="button"
          className="ghost console-open"
          disabled={!explorer}
          onClick={() => explorer?.openConsole('MATCH (n)\nRETURN labels(n)[0] AS label, count(*) AS nodes\nORDER BY nodes DESC')}
        >
          Query console
        </button>
        <CycleFacts loaded={loaded} failure={failure} />
      </header>

      {failure && (
        <p className="error load-error" role="alert">
          The exam cycle did not load: {failure}. Reload the page; if it keeps failing, run{' '}
          <code>npm run build</code> again so the data files are in place.
        </p>
      )}

      {!explorer && !failure && (
        <p className="loading" role="status">
          Loading the exam cycle into relate, running as WebAssembly in your browser. Nothing is sent anywhere.
        </p>
      )}

      {explorer && (
        <ExplorerContext.Provider value={explorer}>
          <nav className="tabs" role="tablist" aria-label="Views">
            {TABS.map((t, i) => (
              <button
                key={t.id}
                ref={(el) => {
                  tabRefs.current[i] = el;
                }}
                type="button"
                role="tab"
                id={`tab-${t.id}`}
                aria-selected={route.tab === t.id}
                aria-controls={`view-${t.id}`}
                tabIndex={route.tab === t.id ? 0 : -1}
                className="tab"
                onClick={() => navigate({ ...route, tab: t.id })}
                onKeyDown={(e) => onTabKey(e, i)}
              >
                {t.label}
              </button>
            ))}
          </nav>
          <main id={`view-${route.tab}`} role="tabpanel" aria-labelledby={`tab-${route.tab}`}>
            {route.tab === 'batch' && <BatchTab batchId={route.batch} onLoad={(id) => navigate({ ...route, batch: id })} />}
            {route.tab === 'student' && (
              <StudentTab studentId={route.student} onLoad={(id) => navigate({ ...route, student: id })} />
            )}
            {route.tab === 'cert' && <CertificateTab certRef={route.cert} onLoad={(id) => navigate({ ...route, cert: id })} />}
          </main>
          {consoleDraft && (
            <Console
              key={consoleDraft.n}
              initialCypher={consoleDraft.cypher}
              initialParams={consoleDraft.params}
              onClose={() => setConsoleDraft(null)}
            />
          )}
        </ExplorerContext.Provider>
      )}

      <footer className="foot">
        <p>
          All people, marks and money here are synthetic. The graph is data/exam_cycle_2026.rl, exported to JSON and
          loaded into an in-memory relate store; every panel runs a named query from src/errata/queries.py, shown in its
          Cypher drawer.
        </p>
      </footer>
    </div>
  );
}

function CycleFacts({ loaded, failure }: { loaded: Loaded | null; failure: string | null }) {
  if (!loaded) return <dl className="cycle-facts pending">{failure ? null : <div><dt>Graph</dt><dd>loading</dd></div>}</dl>;
  const { stats, fingerprint, fileSha } = loaded;
  const total = stats.initMs + stats.fetchMs + stats.fingerprintMs + stats.loadMs;
  const fpState = !fingerprint || !stats.graphSha256 ? 'unknown' : fingerprint === stats.graphSha256 ? 'match' : 'mismatch';
  return (
    <dl className="cycle-facts">
      <div>
        <dt>Graph</dt>
        <dd>
          {num(stats.nodes)} nodes, {num(stats.relationships)} relationships
        </dd>
      </div>
      <div>
        <dt>Loaded in</dt>
        <dd
          title={`engine start ${ms(stats.initMs)}, download ${ms(stats.fetchMs)}, fingerprint ${ms(stats.fingerprintMs)}, graph build ${ms(stats.loadMs)}`}
        >
          {ms(total)}{' '}
          <span className="muted">
            (engine {ms(stats.initMs)}, download {ms(stats.fetchMs)}, build {ms(stats.loadMs)})
          </span>
        </dd>
      </div>
      <div>
        <dt>Fingerprint</dt>
        <dd title={fingerprint ?? undefined}>
          <code>{short(fingerprint ?? stats.graphSha256, 16)}</code>{' '}
          <span className={`fp ${fpState}`}>
            {fpState === 'match'
              ? 'matches the sealed store'
              : fpState === 'mismatch'
                ? 'does not match the sealed store'
                : 'not checked'}
          </span>
        </dd>
      </div>
      <div>
        <dt>Store file</dt>
        <dd title={fileSha ?? undefined}>
          exam_cycle_2026.rl <code>{short(fileSha, 12)}</code>
        </dd>
      </div>
      <div>
        <dt>Engine</dt>
        <dd>relate {stats.engineVersion}, WebAssembly</dd>
      </div>
    </dl>
  );
}
