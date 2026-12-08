// TraceGraph: an organisation's applications, actions, documents, decisions, policies and
// workflows in one Relate graph, loaded into relate (WASM) in a worker and explored
// through the same named Cypher queries the CLI and MCP server run.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { AppPicker } from './components/AppPicker.tsx';
import { Console } from './components/Console.tsx';
import { createEngine, type Engine, type LoadStats } from './engine/client.ts';
import { ExplorerContext, type Explorer, type NamedQuery } from './lib/explorer.ts';
import { ms, num, short, when } from './lib/format.ts';
import { DEFAULT_ROUTE, hashOf, hrefOf, readHash, type Route, type Screen } from './lib/route.ts';
import { CaseFile } from './screens/CaseFile.tsx';
import { Dashboard } from './screens/Dashboard.tsx';
import { Explore } from './screens/Explore.tsx';
import { Timeline } from './screens/Timeline.tsx';
import { WorkflowCompare } from './screens/WorkflowCompare.tsx';

const STEM = './data/kvu_2026';

const GLOBAL_SCREENS: { id: Screen; label: string }[] = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'explore', label: 'Graph explorer' },
];
const APP_SCREENS: { id: Screen; label: string }[] = [
  { id: 'case', label: 'Case file' },
  { id: 'timeline', label: 'Timeline' },
  { id: 'workflow', label: 'Workflow' },
];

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

const TITLES: Record<Screen, string> = {
  dashboard: 'Dashboard',
  explore: 'Graph explorer',
  case: 'Case file',
  timeline: 'Timeline',
  workflow: 'Workflow comparison',
};

export default function App() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [route, setRoute] = useState<Route>(() => readHash(location.hash, DEFAULT_ROUTE));
  const [consoleDraft, setConsoleDraft] = useState<{ cypher: string; params: Record<string, unknown>; n: number } | null>(
    null,
  );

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
    if (!location.hash) history.replaceState(null, '', hashOf(DEFAULT_ROUTE));
    const onHash = () => setRoute((r) => readHash(location.hash, r));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const id = route.screen === 'dashboard' ? null : route.screen === 'explore' ? route.node : route.app;
    document.title = `${id ? `${id} · ` : ''}${TITLES[route.screen]} · TraceGraph`;
  }, [route]);

  const pickApp = useCallback(
    (appId: string) => {
      const screen = route.screen === 'timeline' || route.screen === 'workflow' ? route.screen : 'case';
      location.hash = hrefOf(screen, appId);
    },
    [route.screen],
  );

  const asOf = useMemo(() => {
    if (!loaded) return null;
    for (const q of loaded.queries.values()) if (typeof q.params.as_of === 'string') return q.params.as_of;
    return null;
  }, [loaded]);

  const explorer = useMemo<Explorer | null>(
    () =>
      loaded
        ? {
            engine: loaded.engine,
            queries: loaded.queries,
            asOf,
            openConsole: (cypher, params = {}) => setConsoleDraft((d) => ({ cypher, params, n: (d?.n ?? 0) + 1 })),
          }
        : null,
    [loaded, asOf],
  );

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <div className="topbar">
        <div className="wrap">
          <header className="masthead">
            <div className="brand">
              <a className="wordmark" href={hrefOf('dashboard')} aria-label="TraceGraph dashboard">
                <Mark />
                <span>TraceGraph</span>
              </a>
              <p className="tagline">Understand the connections. Reconstruct the events. Establish accountability.</p>
            </div>
            <div className="mast-actions">
              <button
                type="button"
                className="ghost console-open"
                disabled={!explorer}
                onClick={() =>
                  explorer?.openConsole('MATCH (n)\nRETURN labels(n)[0] AS label, count(*) AS nodes\nORDER BY nodes DESC, label')
                }
              >
                <span aria-hidden="true" className="console-glyph">
                  {'>_'}
                </span>
                Query console
              </button>
            </div>
            <GraphFacts loaded={loaded} failure={failure} asOf={asOf} />
          </header>

          <nav className="nav" aria-label="Screens">
            <ul className="nav-group">
              {GLOBAL_SCREENS.map((s) => (
                <li key={s.id}>
                  <a
                    className="nav-link"
                    href={s.id === 'dashboard' ? hrefOf('dashboard') : hrefOf('explore', route.node)}
                    aria-current={route.screen === s.id ? 'page' : undefined}
                  >
                    {s.label}
                  </a>
                </li>
              ))}
            </ul>
            <div className="nav-app">
              <span className="nav-app-label" id="app-picker-label">
                Application
              </span>
              {explorer ? (
                <ExplorerContext.Provider value={explorer}>
                  <AppPicker value={route.app} onPick={pickApp} labelledBy="app-picker-label" />
                </ExplorerContext.Provider>
              ) : (
                <span className="picker-button placeholder">{route.app}</span>
              )}
              <ul className="nav-group">
                {APP_SCREENS.map((s) => (
                  <li key={s.id}>
                    <a className="nav-link" href={hrefOf(s.id, route.app)} aria-current={route.screen === s.id ? 'page' : undefined}>
                      {s.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </nav>
        </div>
      </div>

      <div className="app wrap">
        {failure && (
          <div className="error load-error" role="alert">
            <strong>The graph did not load.</strong> {failure}
            <p>
              Reload the page. If it keeps failing, rebuild the site (<code>npm --prefix web run build</code>) so the data files
              in <code>web/public/data/</code> are in place.
            </p>
          </div>
        )}

        {!explorer && !failure && (
          <div className="loading" role="status">
            <p>Loading Kaveri Valley University into Relate, running as WebAssembly in your browser.</p>
            <p className="muted small">Nothing is sent anywhere: the graph, the queries and the engine all run on this page.</p>
          </div>
        )}

        {explorer && (
          <ExplorerContext.Provider value={explorer}>
            <main id="main" tabIndex={-1}>
              {route.screen === 'dashboard' && <Dashboard />}
              {route.screen === 'explore' && <Explore key={route.node} startId={route.node} />}
              {route.screen === 'case' && <CaseFile key={route.app} appId={route.app} />}
              {route.screen === 'timeline' && <Timeline key={route.app} appId={route.app} />}
              {route.screen === 'workflow' && <WorkflowCompare key={route.app} appId={route.app} />}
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
            <strong>Synthetic data.</strong> Kaveri Valley University and every person, application, document and amount here
            are fictional, generated from a fixed seed. Findings are rule-based leads for review, not proof of misconduct:
            they say what was recorded and what has no record.
          </p>
          <p>
            The graph is <code>data/kvu_2026.rl</code>, exported to JSON and loaded into an in-memory Relate store in your
            browser. Every panel runs a named query from <code>src/tracegraph/queries.py</code>, shown in its Cypher drawer.
            Built with AI assistance (Claude Code); no AI runs on this page.
          </p>
        </footer>
      </div>
    </>
  );
}

function Mark() {
  return (
    <svg className="mark" width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <path d="M6 19 L13 7 L20 15" className="mark-line" />
      <circle cx="6" cy="19" r="3.2" className="mark-a" />
      <circle cx="13" cy="7" r="3.2" className="mark-b" />
      <circle cx="20" cy="15" r="3.2" className="mark-c" />
    </svg>
  );
}

function GraphFacts({ loaded, failure, asOf }: { loaded: Loaded | null; failure: string | null; asOf: string | null }) {
  if (!loaded) {
    return (
      <dl className="graph-facts pending-facts">
        {failure ? null : (
          <div>
            <dt>Graph</dt>
            <dd>loading…</dd>
          </div>
        )}
      </dl>
    );
  }
  const { stats, fingerprint, fileSha } = loaded;
  const total = stats.initMs + stats.fetchMs + stats.fingerprintMs + stats.loadMs;
  const fpState = !fingerprint || !stats.graphSha256 ? 'unknown' : fingerprint === stats.graphSha256 ? 'match' : 'mismatch';
  return (
    <dl className="graph-facts">
      <div>
        <dt>Engine</dt>
        <dd>Relate {stats.engineVersion} · WebAssembly</dd>
      </div>
      <div>
        <dt>Graph</dt>
        <dd>
          {num(stats.nodes)} nodes · {num(stats.relationships)} relationships
        </dd>
      </div>
      <div>
        <dt>Loaded in</dt>
        <dd
          title={`engine start ${ms(stats.initMs)}, download ${ms(stats.fetchMs)}, fingerprint ${ms(stats.fingerprintMs)}, graph build ${ms(stats.loadMs)}`}
        >
          {ms(total)}
        </dd>
      </div>
      <div>
        <dt>Fingerprint</dt>
        <dd title={`computed in the browser: ${stats.graphSha256 ?? 'n/a'}\nkvu_2026.fingerprint: ${fingerprint ?? 'n/a'}`}>
          <code>{short(stats.graphSha256 ?? fingerprint, 10)}</code>{' '}
          <span className={`fp ${fpState}`}>
            {fpState === 'match' ? '✓ matches the sealed store' : fpState === 'mismatch' ? '✕ does not match the sealed store' : 'not checked'}
          </span>
        </dd>
      </div>
      <div>
        <dt>Store</dt>
        <dd title={fileSha ?? undefined}>
          kvu_2026.rl <code>{short(fileSha, 8)}</code>
        </dd>
      </div>
      {asOf && (
        <div>
          <dt>Snapshot</dt>
          <dd title="Every waiting time is measured at this moment, so answers never drift">{when(asOf)} UTC</dd>
        </div>
      )}
    </dl>
  );
}
