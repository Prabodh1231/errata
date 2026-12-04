// Bulk-load a GraphSeed into an empty relate store with batched UNWIND.
// Pure: takes the store's execute(), so it runs in the worker and in Node.

import type { GraphSeed, SeedId } from './types.ts';

/** RelateDb.execute(): one statement in, its envelope out, as JSON text. */
export type ExecuteFn = (query: string, paramsJson: string | null) => string;

interface RawEnvelope {
  rows: Record<string, unknown>[];
  stats?: Record<string, number>;
  error: string | null;
}

const BATCH = 2000;

// Dynamic labels/types keep one statement text for every label set, and need no
// identifier escaping. elementId() ties relationships to the nodes just created,
// so seed ids never have to match the engine's own ids.
const CREATE_NODES =
  'UNWIND $rows AS row CREATE (n:$(row.l)) SET n = row.p RETURN row.i AS i, elementId(n) AS e';
const CREATE_NODES_UNLABELED =
  'UNWIND $rows AS row CREATE (n) SET n = row.p RETURN row.i AS i, elementId(n) AS e';
const CREATE_RELS =
  'UNWIND $rows AS row MATCH (a) WHERE elementId(a) = row.s MATCH (b) WHERE elementId(b) = row.e ' +
  'CREATE (a)-[r:$(row.t)]->(b) SET r = row.p';

// relate's JSON-codec graph.json tags non-JSON values ({"__type": "date", "value": "2026-01-15"});
// a map can't be a property, so keep the ISO text, as scripts/export_seed.py does.
function plain(props: Record<string, unknown> | undefined): Record<string, unknown> {
  if (!props) return {};
  let out: Record<string, unknown> | null = null;
  for (const [k, v] of Object.entries(props)) {
    if (v && typeof v === 'object' && !Array.isArray(v) && '__type' in v) {
      const tagged = v as { value?: unknown };
      out ??= { ...props };
      out[k] = typeof tagged.value === 'string' ? tagged.value : JSON.stringify(v);
    }
  }
  return out ?? props;
}

function run(exec: ExecuteFn, query: string, params: unknown): RawEnvelope {
  const env = JSON.parse(exec(query, params == null ? null : JSON.stringify(params))) as RawEnvelope;
  if (env.error) throw new Error(`seed load failed: ${env.error}`);
  return env;
}

/**
 * The graph-content part of a canonical seed file, as the text the generator's
 * fingerprint hashes: canonical JSON of {"nodes": ..., "relationships": ...}.
 *
 * A canonical seed (keys sorted, no whitespace) is
 *   {"format":"...","nodes":[...],"relationships":[...],"schema":[...]}
 * so the fingerprint input is a slice of the file. Slicing instead of
 * re-serializing keeps Python's number formatting (e.g. 11.0) byte-exact.
 * Returns null when the text is not laid out that way.
 */
export function graphContentText(seedText: string): string | null {
  const head = '{"format":';
  const start = seedText.indexOf(',"nodes":[');
  const end = seedText.lastIndexOf(',"schema":[');
  if (!seedText.startsWith(head) || start < 0 || end < start) return null;
  return '{' + seedText.slice(start + 1, end) + '}';
}

export function validateSeed(seed: unknown): GraphSeed {
  const s = seed as GraphSeed;
  if (!s || !Array.isArray(s.nodes) || !Array.isArray(s.relationships)) {
    throw new Error('seed must be {nodes: [...], relationships: [...]}');
  }
  return s;
}

/** Load `seed` into an empty store. Returns the number of nodes and relationships written. */
export function loadSeed(exec: ExecuteFn, seed: GraphSeed): { nodes: number; relationships: number } {
  const elementIds = new Map<SeedId, string>();

  const labeled = seed.nodes.filter((n) => n.labels && n.labels.length > 0);
  const unlabeled = seed.nodes.filter((n) => !n.labels || n.labels.length === 0);
  const loadNodes = (query: string, nodes: typeof seed.nodes) => {
    for (let i = 0; i < nodes.length; i += BATCH) {
      const rows = nodes
        .slice(i, i + BATCH)
        .map((n) => ({ i: n.id, l: n.labels, p: plain(n.properties) }));
      for (const row of run(exec, query, { rows }).rows) {
        elementIds.set(row.i as SeedId, row.e as string);
      }
    }
  };
  loadNodes(CREATE_NODES, labeled);
  loadNodes(CREATE_NODES_UNLABELED, unlabeled);
  if (elementIds.size !== seed.nodes.length) {
    throw new Error(`seed has duplicate node ids (${seed.nodes.length} nodes, ${elementIds.size} distinct ids)`);
  }

  let relationships = 0;
  for (let i = 0; i < seed.relationships.length; i += BATCH) {
    const rows = seed.relationships.slice(i, i + BATCH).map((r) => {
      const s = elementIds.get(r.start_node);
      const e = elementIds.get(r.end_node);
      if (s === undefined || e === undefined) {
        throw new Error(`relationship ${r.id ?? i} (${r.type}) points at a missing node`);
      }
      return { s, e, t: r.type, p: plain(r.properties) };
    });
    relationships += run(exec, CREATE_RELS, { rows }).stats?.relationships_created ?? 0;
  }
  if (relationships !== seed.relationships.length) {
    throw new Error(`created ${relationships} of ${seed.relationships.length} relationships`);
  }

  for (const statement of seed.schema ?? []) run(exec, statement, null);

  return { nodes: elementIds.size, relationships };
}
