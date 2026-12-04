# Relate (relatedb.ai) notes for Errata

Verified on 2026-12-05 against **relate 1.5.0** (CLI and `relate-db` 1.5.0), Windows 11 x64, Python 3.12.10.
Every snippet and result below was actually run. Docs: https://relatedb.ai/docs/llms.txt

## 1. Install

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://relatedb.ai/install.ps1 | iex"
# -> Good "relate-release" signature ... ED25519 key SHA256:BfnIA0YD0h+ldihdq8V1k/xFY91lm8mRCuVS21+3kzA
# -> Installed relate v1.5.0 at C:\Users\prabo\AppData\Local\Programs\relate\relate.exe
python -m pip install relate-db          # relate-db 1.5.0; import name is `relate`
```

- CLI full path: `C:\Users\prabo\AppData\Local\Programs\relate\relate.exe` (installer added it to the user PATH; new shells only).
- Git Bash: `/c/Users/prabo/AppData/Local/Programs/relate/relate.exe --version` -> `Relate v1.5.0`.
- Upgrade on Windows = rerun the installer (`relate upgrade` is unsupported on Windows).
- Under Claude Code the CLI auto-enters agent mode: 100-row cap (`--max-rows 0` lifts it), piped output is `toon` unless `--mode` is given.

**Telemetry** (CLI only; the Python client never sends anything). First matching layer wins:
1. `DO_NOT_TRACK=1` (or `true`) -- per process, beats everything. Use this in scripts/CI.
2. `RELATE_TELEMETRY=0` (`false`/`off`).
3. `relate telemetry off` -- writes `"telemetry": false` to the user's `config.json` (global; not done here).
`relate telemetry status` prints the effective state, e.g. `disabled (DO_NOT_TRACK)`. `relate serve` sends one event at exit unless off.

## 2. Python API (all ran)

```python
import relate                                       # relate.__version__ == "1.5.0", paramstyle "named"

conn = relate.connect("cycle.rl")                   # .rl suffix => single-file store; created if missing
cur = conn.execute("CREATE (s:Student {id:$id}) RETURN s", {"id": "S1"})
row = cur.single()                                  # Record (dict subclass); row["s"] / row.s
cur.stats                                           # {'nodes_created': 1, ...} 11 counters
conn.close()                                        # checkpoints + releases the file lock

# explicit transaction (one WAL commit; cap 64 MiB per commit)
conn = relate.connect("cycle.rl")
conn.autocommit = False
try:
    conn.execute("UNWIND $rows AS r CREATE (n:Student) SET n = r", {"rows": students})
    conn.execute("UNWIND $rels AS r MATCH (a:Student {id:r.a}) MATCH (b:Course {id:r.b}) "
                 "CREATE (a)-[:ENROLLED {at:r.at}]->(b)", {"rels": rels})
    bookmark = conn.commit()                        # 'relate:<n>'
except Exception:
    conn.rollback(); raise                          # an error poisons the tx: next stmt raises
finally:                                            # "transaction failed; rollback required"
    conn.close()

# read-only (never writes, checkpoints or migrates; missing file => OperationalError)
with relate.connect("cycle.rl", read_only=True) as ro:
    rows = ro.execute("MATCH (s:Student) RETURN s.id AS id ORDER BY id").fetchall()   # list[Record]
    ro.execute("CREATE (:X)")   # OperationalError: semantic error: WriteOnReadOnlyAccessDatabase: ...

# native layer
db = relate.Database("cycle.rl", read_only=True)    # read_only is keyword-only here
qr = db.execute("MATCH (s:Student) RETURN s, s.id AS id")
qr.columns, qr.column_types, qr.data                # ['s','id'] ['NODE','STRING'] list[dict]
db.begin_transaction(); db.commit_transaction(); db.rollback_transaction()  # (on writable handles)
db.close()
```

- Other helpers that ran: `conn.executemany(q, [dict, ...])`, `cur.consume().notifications` (EXPLAIN gives "Missing index" hints), `row.data()` (plain props), `row.to_dict()` (ids/labels/props, JSON-safe).
- Errors: `relate.ProgrammingError` (syntax, missing param, WrongThread), `IntegrityError` (constraint), `OperationalError` (lock, read-only, tx state), `DataError` (bad property type). `e.kind` holds the engine kind.
- **Thread-affine**: a connection may only be used on the thread that opened it, else `ProgrammingError kind=WrongThread`.

### Value mapping (observed)
| Cypher result | Python |
|---|---|
| node / relationship / path | `relate.Node` (`.id`, `.element_id` e.g. `4:rl-id:n0`, `.labels`, `.properties`, `n["k"]`) / `relate.Relationship` (`.type`, `.start_node`, `.end_node`, `.start_node_element_id`, `.properties`) / `relate.Path` (`.nodes`, `.relationships`, `len(p)` = hops) |
| map / list | plain `dict` / `list` (recursively converted) |
| zoned datetime / local datetime / date | aware `datetime.datetime` / naive `datetime.datetime` / `datetime.date`; nanosecond precision -> `relate.Temporal` |
| duration | `relate.Duration(months, days, seconds, nanoseconds)` |
| Python params | `dict`->MAP, `list`->LIST, aware `datetime`->ZONED DATETIME, `date`->DATE, `timedelta`->DURATION |

## 3. Dialect probe (Cypher 25 / Neo4j 5 style; openCypher-complete)

| Construct | Result | Working form / note |
|---|---|---|
| `CREATE CONSTRAINT name IF NOT EXISTS FOR (s:Student) REQUIRE s.id IS UNIQUE` | OK | also `IS NODE KEY`, `IS NOT NULL`, `IS :: INTEGER`; owns a range index |
| `CREATE CONSTRAINT ON (x:L) ASSERT x.id IS UNIQUE` (4.x) | FAIL `syntax error: parse error: expected FOR, got "ON"` | use the `FOR ... REQUIRE` form |
| `CREATE INDEX name IF NOT EXISTS FOR (c:Cert) ON (c.id)` | OK | composite `ON (c.a, c.b)`, rel `FOR ()-[r:T]-() ON (r.at)`, `CREATE TEXT INDEX`; legacy `CREATE INDEX ON :L(p)` also OK |
| range index on a property that already has a unique constraint | FAIL `EquivalentSchemaRuleAlreadyExists` | not needed: the constraint owns an index |
| constraint violation | `IntegrityError: ConstraintValidationFailed: \`student_id\` uniqueness` | whole statement rolled back |
| `UNWIND $rows AS r CREATE (n:L) SET n = r` | OK | `null` values are dropped; `SET n += r` OK |
| property value = nested map / list of maps / mixed list | FAIL `DataError: type error: InvalidPropertyType` | flatten, or store `json.dumps(...)` string |
| `UNWIND $rels AS r MATCH (a:A {id:r.a}) MATCH (b:B {id:r.b}) CREATE (a)-[:X {at:r.at}]->(b)` | OK | see timings below |
| `-[:SUPERSEDES*1..5]->` | OK | explicit bound max 500 (`TraversalDepthExceeded` above); raise via env `RELATE_MAX_TRAVERSAL_DEPTH` (<=2000, works from Python too) |
| `-[:UNLOCKS*]->` / `*0..` unbounded | OK | not checked against the 500 limit: 2999-hop chain in ~100 ms |
| QPP `(m) (()-[:SUPERSEDES]->()){1,5} (o)`, `(()-[:X]->())+`, `((a)-[r]->(b)){1,3}` group vars | OK | group vars come back as lists |
| `OPTIONAL MATCH`, `collect(DISTINCT x)`, `collect({a: x.a})`, `n{.a, .b, k: 1}`, `n{.*}` | OK | |
| list comprehension, pattern comprehension `[(s)-->(m) \| m.x]`, `reduce`, `CASE` (both forms), `coalesce`, `x IN $list`, `any/all/none/single` | OK | |
| `EXISTS { (m)<-[:SUPERSEDES]-() }`, `EXISTS { MATCH ... WHERE ... }`, legacy `exists((m)-->())` | OK | |
| `COUNT { ... }`, `COLLECT { MATCH ... RETURN x ORDER BY x }` | OK | |
| `CALL { WITH s ... }`, `CALL (s) { ... }`, `OPTIONAL CALL (s) { ... }`, `CALL (i) {...} IN TRANSACTIONS OF 5 ROWS` | OK | |
| `nodes(p)`, `relationships(p)`, `length(p)`, `[r IN relationships(p) \| type(r)]`, `properties(r)`, `labels(n)`, `keys(n)`, `elementId(n)`, `id(n)`, `startNode/endNode` | OK | `elementId` = `4:rl-id:n<id>` (rels `5:rl-id:r<id>`) |
| `shortestPath(...)`, `allShortestPaths(...)`, `SHORTEST 1 (a)-[:X]->+(b)`, `ANY SHORTEST` | OK | |
| `sum, avg, min, max, count, round(x,2), round(x,2,'HALF_EVEN'), toFloat, toInteger, percentileCont, stDev` | OK | `round` is half-up toward +inf: `round(2.5)=3.0`, `round(-2.5)=-2.0`, `round(1.005,2)=1.01` (Python's `round` gives 1.0 -- don't recompute in Python) |
| `max({a:1})` over maps | OK (returns the map) | for arg-max use `WITH m ORDER BY m.score DESC LIMIT 1` |
| string fns: `toUpper/upper, toLower, trim/btrim/ltrim/rtrim, substring, left, right, replace, split, reverse, size, string.join, string.indexOf, string.regexReplace, STARTS WITH, ENDS WITH, CONTAINS, =~, +, \|\|` | OK | |
| `lpad(...)` | FAIL `UnknownFunction` | `right('000' + toString(x), 3)` |
| **`sha256()`, `md5()`, `sha1()`, `apoc.util.sha256()`** | **FAIL `syntax error: UnknownFunction: unknown function sha256()`** | **no hash function exists** (`SHOW FUNCTIONS`, 194 sigs). Hash in Python `hashlib` and store as a string property |
| `apoc.*` functions | FAIL `UnknownFunction` | only procs `apoc.create.addLabels`, `apoc.merge.relationship` exist |
| `datetime('2026-01-10T09:00:00Z')`, `date()`, `localdatetime()`, `duration('P1D')`, `.year/.epochMillis/.epochSeconds`, `format(d,'dd/MM/yyyy')`, `timestamp()`, `randomUUID()` | OK | |
| `duration.between(a,b)` | OK -> `Duration(months=1, days=19, ...)` | for day counts use `duration.inDays(a,b).days` (`.days` of `between` is only the days component) |
| storing ISO strings vs `datetime()` | both OK | `datetime` property compares by instant with `<`/`>`/`ORDER BY`; ISO strings compare lexicographically (correct only with one fixed format + `Z`) |
| `datetime('..09:00Z') = datetime('..14:30+05:30')` | returns **false** (same instant!) | `=` also compares offset; normalize everything to UTC (`Z`) or compare `.epochMillis` |
| `LET x = 1`, `FILTER x > 1`, `... NEXT ...`, `IS :: INTEGER`, `UNION`, `MERGE ... ON CREATE SET`, `FOREACH` | OK | GQL extensions available |

CLI check, same engine: `relate --mode envelope "RETURN sha256('abc') AS h"` ->
`{"error":{"code":"validation_error","exit_code":6,"kind":"syntax","message":"syntax error: UnknownFunction: unknown function sha256()","retryable":false}}`

## 4. Bulk load timing (Python, one explicit transaction, .rl on local SSD)

2,500 `:A` + 2,500 `:B` nodes (4-5 props each) via `UNWIND $rows ... CREATE ... SET n = r`, then 12,000 `:X` rels via the
`UNWIND $rels ... MATCH ... MATCH ... CREATE` form above. Median of repeated runs:

| Schema on `id` | nodes | rels | commit | close (checkpoint) | **total** | reopen read-only | point query |
|---|---|---|---|---|---|---|---|
| none | 0.04 s | 0.17 s | 0.15 s | 0.06 s | **0.41 s** | 0.04 s | 1.5 ms |
| UNIQUE constraint | 0.045 s | 0.17 s | 0.16 s | 0.06 s | **0.43 s** | 0.04 s | 0.3 ms |
| range index | 0.04 s | 0.17 s | 0.14 s | 0.06 s | **0.41 s** | 0.04 s | 0.3 ms |

- The MATCH-by-id rel load is not slower without an index (planner joins the UNWIND); indexes help point lookups (5x).
- `MERGE (n:A {id:r.id}) SET n += r` + `MERGE (a)-[x:X]->(b)` variant: 0.05 s nodes + 0.23 s rels.
- Recommendation: create UNIQUE constraints first (free safety, same speed), then load in one transaction.
- File size: the store file was 4.0 MB; `relate clone src.rl dst.rl` wrote a compact 312 KB copy (.rl files keep peak space).

## 5. Opening, locking, concurrency (.rl file; tested across processes on Windows)

| Situation | Result |
|---|---|
| two processes open the same `.rl` read-only at once (Python+Python, Python+CLI `--read-only`, Python+`relate serve --mcp --read-only`) | OK |
| writer opens while any reader holds the file | `OperationalError: storage locked: \\?\C:\...\x.rl` (CLI exit 5) |
| reader (`read_only=True`, CLI `--read-only` or `--load`) while a writer holds it | same `storage locked` |
| second writer | same `storage locked` |
| `os.replace(new, x.rl)` while a reader holds x.rl | `PermissionError [WinError 5]` (delete does work) -> write each sealed cycle to a new filename |
| file with `attrib +R` | read-only open OK; writable open fails `io error: Access is denied. (os error 5)` -- cheap protection for a sealed file |

A directory store (path without `.rl`) allows readers beside a writer and `--read-only=live`; a `.rl` never does.

## 6. MCP

`relate serve --mcp stdio --database X.rl --read-only` (JSON-RPC over stdin/stdout; serverInfo `relate-mcp` 1.5.0; capabilities: tools only, no resources/prompts):

| Tool | Input | Notes |
|---|---|---|
| `read_cypher` | `statement` (string, required), `parameters` (object, default `{}`), `timeout_seconds` (number) | planned with EXPLAIN first; writes/DDL refused: `Only MATCH queries are allowed for read-query`. Result text = envelope JSON (`columns`, `columnTypes`, `rows`, `stats`, `notifications`, `plan`, timings) |
| `get_schema` | `sample_size` (int, default 1000, `-1` = all) | labels -> props + inferred types + outgoing rel types |
| `write_cypher` | same as read_cypher | **not listed** with `--read-only`; calling it -> `unknown tool 'write_cypher'` |

- Names follow Neo4j's `mcp-neo4j-cypher` (`read_neo4j_cypher` -> `read_cypher` etc.).
- **No saved/named queries or custom tools** in `relate serve`: only those 3 tools. No row cap, no per-call timeout default; `--safe` refuses unbounded `MATCH` without `LIMIT`.
- One statement per call; a statement starting with `EXPLAIN`/`PROFILE` fails (the tool already prefixes EXPLAIN).
- HTTP transport (`--mcp 8000`) writes `<store>.auth-token` beside the store -> gitignore `*.auth-token`. stdio writes nothing.

**Custom Python MCP server (verified with `mcp` 2.3.0 + relate-db 1.5.0 over stdio): sound plan.**
- `mcp` 2.x renamed FastMCP: `from mcp.server.mcpserver import MCPServer` (`from mcp.server.fastmcp import FastMCP` raises in 2.x; pin `mcp<2` to keep v1 code). Client: `from mcp import Client`.
- MCPServer runs **sync** tools in an AnyIO worker thread -> a connection opened at import time fails with
  `ProgrammingError: Relate connection used from a thread other than the one that opened it ... kind=WrongThread`.
  Working patterns (both ran): (a) `async def` tools with a connection lazily opened inside the tool (runs on MainThread, reused);
  (b) sync tools that open `relate.connect(path, read_only=True)` per call (~40 ms for 5k nodes/12k rels).
- No locking conflict: our server and `relate serve --mcp --read-only` held the same `.rl` simultaneously and both answered.
  Only a *writer* is blocked while either is running -> build/seal first, then serve.

```python
from mcp.server.mcpserver import MCPServer
import relate
DB_PATH = r"data\cycle-2026S1.rl"   # illustrative
server = MCPServer("errata"); _conn = None
@server.tool()
async def trace_correction(mark_id: str) -> list[dict]:
    global _conn
    if _conn is None: _conn = relate.connect(DB_PATH, read_only=True)
    return [r.data() for r in _conn.execute("MATCH ... {id:$id} ... RETURN ...", {"id": mark_id})]
server.run("stdio")
```

## 7. `.rl` determinism (matters for committing `.rl` + `.sha256`)

- **Not byte-reproducible.** Same graph, same insertion order, built twice (different paths or same path, 1.5 s apart or
  back-to-back): SHA-256 differs. Diff = 174 bytes in 6 regions, all inside the parquet part names in `manifest.json` and
  the container directory, e.g. `nodes/0-262144-e114fb4e24c197c91e9486d79f15fdaf.parquet` vs `...-e1a1626dd48c82b33d1a13349bf74e37.parquet`.
  Size and all other bytes were identical. `relate clone` of the same source twice also differs.
- **Read-only opens do not touch the file**: bytes and mtime unchanged after Python `read_only=True`, `relate.Database(..., read_only=True)`,
  CLI `--read-only`, CLI `--load`, and `relate serve --mcp stdio --read-only` (no side files for stdio).
- **A writable open with only reads DOES rewrite it** (checkpoint on close -> new part names, new SHA-256, new mtime).
  Never open a sealed file without `read_only=True`; `attrib +R` enforces it.
- So: the `.sha256` works as an **integrity seal of the exact committed bytes** (verify = recompute, matches as long as only
  read-only opens happen), but cannot be **reproduced by rebuilding**. For a reproducible fingerprint use a logical hash:
  - `relate clone --to-snapshot-format json src.rl outdir` -> `outdir/graph.json` was byte-identical across the two builds; or
  - canonical dump in Python (ran; identical across 3 builds):

```python
def content_hash(path):
    with relate.connect(path, read_only=True) as c:
        n = c.execute("MATCH (n) RETURN id(n) AS i, labels(n) AS l, properties(n) AS p ORDER BY i").fetchall()
        r = c.execute("MATCH (a)-[r]->(b) RETURN id(r) AS i, id(a) AS a, type(r) AS t, id(b) AS b, properties(r) AS p ORDER BY i").fetchall()
    doc = {"nodes": [[x["i"], sorted(x["l"]), x["p"]] for x in n], "rels": [[x["i"], x["a"], x["t"], x["b"], x["p"]] for x in r]}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
```

Internal ids follow insertion order, so keep the build order deterministic (sort input rows) for the logical hash to reproduce.
