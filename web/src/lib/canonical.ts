// Canonical JSON, byte-identical to Python's
//   json.dumps(json.loads(text), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
// which is how Errata hashes certificate documents (content_hash = SHA-256 of it).
//
// JSON.parse + JSON.stringify is not enough: Python keeps "8.0" as a float
// ("8.0") where JS prints "8", and uses exponents at different magnitudes. So
// this parser keeps every number's source text and re-prints it the Python way.

type Value = null | boolean | string | PyNumber | Value[] | Map<string, Value>;

class PyNumber {
  readonly source: string;
  constructor(source: string) {
    this.source = source;
  }
}

export class CanonicalJsonError extends Error {
  readonly position: number;
  constructor(message: string, position: number) {
    super(`${message} at position ${position}`);
    this.position = position;
  }
}

function parse(text: string): Value {
  let i = 0;
  const ws = () => {
    while (i < text.length && ' \t\n\r'.includes(text[i])) i++;
  };
  const fail = (what: string): never => {
    throw new CanonicalJsonError(i < text.length ? `${what}, found ${JSON.stringify(text[i])}` : `${what}, found the end of the text`, i);
  };
  const literal = (word: string, value: Value): Value => {
    if (text.startsWith(word, i)) {
      i += word.length;
      return value;
    }
    return fail('Unexpected token');
  };
  const string = (): string => {
    // JSON forbids raw control characters in strings, so the class must name them.
    // oxlint-disable-next-line no-control-regex
    const m = /^"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/.exec(text.slice(i));
    if (!m) return fail('Malformed string');
    i += m[0].length;
    return JSON.parse(m[0]) as string;
  };
  const value = (): Value => {
    ws();
    const c = text[i];
    if (c === '{') {
      i++;
      const obj = new Map<string, Value>();
      ws();
      if (text[i] === '}') {
        i++;
        return obj;
      }
      for (;;) {
        ws();
        if (text[i] !== '"') fail('Expected a quoted key');
        const key = string();
        ws();
        if (text[i] !== ':') fail('Expected ":"');
        i++;
        obj.delete(key); // Python's dict keeps the last duplicate
        obj.set(key, value());
        ws();
        if (text[i] === ',') i++;
        else if (text[i] === '}') {
          i++;
          return obj;
        } else fail('Expected "," or "}"');
      }
    }
    if (c === '[') {
      i++;
      const arr: Value[] = [];
      ws();
      if (text[i] === ']') {
        i++;
        return arr;
      }
      for (;;) {
        arr.push(value());
        ws();
        if (text[i] === ',') i++;
        else if (text[i] === ']') {
          i++;
          return arr;
        } else fail('Expected "," or "]"');
      }
    }
    if (c === '"') return string();
    if (c === 't') return literal('true', true);
    if (c === 'f') return literal('false', false);
    if (c === 'n') return literal('null', null);
    const m = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(text.slice(i));
    if (!m) return fail('Unexpected token');
    i += m[0].length;
    return new PyNumber(m[0]);
  };
  const v = value();
  ws();
  if (i < text.length) fail('Unexpected text after the document');
  return v;
}

/** Python's repr() of the float a JSON number literal parses to. */
function pyFloat(source: string): string {
  const v = Number(source);
  if (v === Infinity) return 'Infinity';
  if (v === -Infinity) return '-Infinity';
  if (v === 0) return Object.is(v, -0) || source.startsWith('-') ? '-0.0' : '0.0';
  // Shortest round-trip digits, as Python's repr uses.
  const [mant, expText] = Math.abs(v).toExponential().split('e');
  const digits = mant.replace('.', '');
  const exp = Number(expText);
  const sign = v < 0 ? '-' : '';
  if (exp >= -4 && exp < 16) {
    let out: string;
    if (exp < 0) out = `0.${'0'.repeat(-exp - 1)}${digits}`;
    else if (digits.length <= exp + 1) out = `${digits}${'0'.repeat(exp + 1 - digits.length)}.0`;
    else out = `${digits.slice(0, exp + 1)}.${digits.slice(exp + 1)}`;
    return sign + out;
  }
  const m = digits.length > 1 ? `${digits[0]}.${digits.slice(1)}` : digits;
  const e = `${exp < 0 ? '-' : '+'}${String(Math.abs(exp)).padStart(2, '0')}`;
  return `${sign}${m}e${e}`;
}

function pyNumber(source: string): string {
  if (/^-?\d+$/.test(source)) return BigInt(source).toString(); // Python int: exact, "-0" -> "0"
  return pyFloat(source);
}

/** Compare by code point, as Python sorts str keys. */
function byCodePoint(a: string, b: string): number {
  const x = Array.from(a);
  const y = Array.from(b);
  for (let k = 0; k < Math.min(x.length, y.length); k++) {
    const d = x[k].codePointAt(0)! - y[k].codePointAt(0)!;
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

function emit(v: Value): string {
  if (v === null) return 'null';
  if (v === true) return 'true';
  if (v === false) return 'false';
  if (typeof v === 'string') return JSON.stringify(v);
  if (v instanceof PyNumber) return pyNumber(v.source);
  if (Array.isArray(v)) return `[${v.map(emit).join(',')}]`;
  const keys = [...v.keys()].sort(byCodePoint);
  return `{${keys.map((k) => `${JSON.stringify(k)}:${emit(v.get(k)!)}`).join(',')}}`;
}

/** Canonical form of a JSON text. Throws CanonicalJsonError if it is not valid JSON. */
export function canonicalJson(text: string): string {
  return emit(parse(text));
}

export async function sha256Hex(text: string): Promise<string> {
  if (!globalThis.crypto?.subtle) {
    throw new Error('SHA-256 needs a secure context: open the explorer over https or on localhost');
  }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}
