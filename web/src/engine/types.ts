// Shared types for the relate WASM engine plumbing (worker <-> page).

/** The engine's timing split, in milliseconds. Same keys as the CLI's `timings`. */
export interface Timings {
  elapsed_ms: number;
  parse_ms: number;
  plan_ms: number;
  execute_ms: number;
  lex_parse_ms?: number;
  rewrite_ms?: number;
  lower_ms?: number;
  result_generation_ms?: number;
}

export type Row = Record<string, unknown>;

/**
 * A relate result envelope. The WASM build returns the timings flat
 * (`elapsed_ms`, ..., `plan_cache`); the worker also adds the CLI's shape
 * (`timings.elapsed_ms`, `planCache`) so UI code can read either.
 */
export interface Envelope extends Partial<Timings> {
  columns: string[];
  columnTypes?: string[];
  rows: Row[];
  stats?: Record<string, number>;
  notifications?: unknown[];
  plan?: unknown;
  plan_cache?: string;
  error: string | null;
  /** Added by the worker: CLI-compatible nesting of the timing keys. */
  timings: Timings;
  /** Added by the worker: CLI-compatible name for `plan_cache`. */
  planCache?: string;
}

// ---- Seed: the JSON the worker bulk-loads (export it with scripts/export_seed.py) ----

export type SeedId = number | string;

export interface SeedNode {
  id: SeedId;
  labels: string[];
  properties?: Record<string, unknown>;
}

export interface SeedRelationship {
  id?: SeedId;
  type: string;
  start_node: SeedId;
  end_node: SeedId;
  properties?: Record<string, unknown>;
}

export interface GraphSeed {
  format?: string; // "errata-seed/v1"
  nodes: SeedNode[];
  relationships: SeedRelationship[];
  /** Cypher schema statements (indexes, constraints) run after the data loads. */
  schema?: string[];
}

export interface LoadStats {
  url: string;
  nodes: number;
  relationships: number;
  /** Fetching and instantiating relate_bg.wasm (first load only, else 0). */
  initMs: number;
  /** Downloading and parsing the seed JSON. */
  fetchMs: number;
  /** Bulk-loading the seed into the in-memory store. */
  loadMs: number;
  /**
   * SHA-256 of the seed's graph content ({"nodes":...,"relationships":...} as
   * canonical JSON), i.e. the fingerprint the generator writes next to the .rl.
   * null when the seed text is not in canonical form.
   */
  graphSha256: string | null;
  /** Hashing the graph content for graphSha256. */
  fingerprintMs: number;
  engineVersion: string;
}

// ---- Worker protocol ----

export type WorkerRequest =
  | { id: number; type: 'load'; url: string }
  | { id: number; type?: 'query'; cypher: string; params?: Record<string, unknown> | null };

export type WorkerResponse =
  | { id: number; loaded: LoadStats }
  | { id: number; envelope: Envelope; elapsedMs: number }
  | { id: number; error: string; trap?: boolean; envelope?: Envelope };

export interface QueryResult {
  envelope: Envelope;
  /** Round trip inside the worker: execute() plus JSON parse. */
  elapsedMs: number;
}
