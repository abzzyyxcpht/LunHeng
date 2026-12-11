'use strict';

// Recompute an audit record's hash chain in the browser. This mirrors prototype.engine.digest,
// seal and verify_review: the same canonical JSON, the same SHA-256, link by link.
//
// Verification runs on the response text rather than on the parsed object, because Python writes
// 1 and 1.0 differently and JSON.parse forgets which one a number was. Numbers keep the exact
// characters the server wrote, so a record only passes when it would pass in Python as well.
(() => {
  // A JSON number, kept as the characters it was written with.
  class Num { constructor(lexeme) { this.lexeme = lexeme; } }
  const token = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;

  function parse(text) {
    let at = 0;
    const space = () => { while (at < text.length && ' \t\n\r'.includes(text[at])) at += 1; };
    const expect = word => {
      if (text.slice(at, at + word.length) !== word) throw new SyntaxError('记录不是合法的 JSON');
      at += word.length;
    };
    function string() {
      let end = at + 1;
      while (end < text.length && text[end] !== '"') end += text[end] === '\\' ? 2 : 1;
      if (text[end] !== '"') throw new SyntaxError('记录不是合法的 JSON');
      const raw = text.slice(at, end + 1);
      at = end + 1;
      return JSON.parse(raw);
    }
    function number() {
      token.lastIndex = at;
      const found = token.exec(text);
      if (!found) throw new SyntaxError('记录不是合法的 JSON');
      at += found[0].length;
      return new Num(found[0]);
    }
    // Reads the members of an array or an object up to its closing bracket.
    function members(closer, add) {
      at += 1;
      space();
      if (text[at] === closer) { at += 1; return; }
      for (;;) {
        space();
        add();
        space();
        if (text[at] === ',') { at += 1; continue; }
        if (text[at] === closer) { at += 1; return; }
        throw new SyntaxError('记录不是合法的 JSON');
      }
    }
    function array() {
      const items = [];
      members(']', () => items.push(value()));
      return items;
    }
    function object() {
      const table = Object.create(null);
      members('}', () => {
        if (text[at] !== '"') throw new SyntaxError('记录不是合法的 JSON');
        const key = string();
        space();
        if (text[at] !== ':') throw new SyntaxError('记录不是合法的 JSON');
        at += 1;
        table[key] = value();
      });
      return table;
    }
    function value() {
      space();
      const c = text[at];
      if (c === '{') return object();
      if (c === '[') return array();
      if (c === '"') return string();
      if (c === 't') { expect('true'); return true; }
      if (c === 'f') { expect('false'); return false; }
      if (c === 'n') { expect('null'); return null; }
      if (c === '-' || (c >= '0' && c <= '9')) return number();
      throw new SyntaxError('记录不是合法的 JSON');
    }
    const result = value();
    space();
    if (at !== text.length) throw new SyntaxError('记录不是合法的 JSON');
    return result;
  }

  // Keep numeric spelling on its owning object so ordinary JS comparisons, counts and forms
  // still receive numbers. Only fields which would change in native JSON need extra storage.
  const spellings = new WeakMap();
  function materialize(node) {
    if (node instanceof Num) return Number(node.lexeme);
    if (node === null || typeof node !== 'object') return node;
    for (const key of Object.keys(node)) {
      const original = node[key], value = materialize(original);
      if (original instanceof Num && original.lexeme !== JSON.stringify(value)) {
        if (!spellings.has(node)) spellings.set(node, new Map());
        spellings.get(node).set(key, original.lexeme);
      }
      node[key] = value;
    }
    // The parser builds objects without a prototype so "__proto__" stays an ordinary JSON key.
    if (!Array.isArray(node)) Object.setPrototypeOf(node, Object.prototype);
    return node;
  }

  function stringify(value, replacer = null, space = 0) {
    if (replacer != null) throw new TypeError('此方法仅序列化完整的 JSON 数据');
    const unit = ' '.repeat(Math.min(10, Math.max(0, space)));
    function write(owner, key, indent) {
      const item = owner[key];
      if (item === null || typeof item !== 'object') {
        const raw = spellings.get(owner)?.get(key);
        return raw !== undefined && Object.is(item, Number(raw)) ? raw : JSON.stringify(item);
      }
      const isArray = Array.isArray(item);
      const [open, close] = isArray ? ['[', ']'] : ['{', '}'];
      const nested = indent + unit;
      const parts = [];
      if (isArray) {
        for (let index = 0; index < item.length; index++) parts.push(write(item, String(index), nested) ?? 'null');
      } else {
        for (const name of Object.keys(item)) {
          const part = write(item, name, nested);
          if (part !== undefined) parts.push(JSON.stringify(name) + (unit ? ': ' : ':') + part);
        }
      }
      if (!unit || !parts.length) return open + parts.join(',') + close;
      return open + '\n' + nested + parts.join(',\n' + nested) + '\n' + indent + close;
    }
    return write({'': value}, '', '');
  }

  window.lunhengJSON = {
    parse: text => materialize(parse(text)),
    stringify,
    clone: value => value === null || typeof value !== 'object' ? value : materialize(parse(stringify(value))),
  };

  // Python sorts strings by code point; the default JavaScript sort would use UTF-16 units.
  function byCodePoint(left, right) {
    const a = Array.from(left), b = Array.from(right);
    for (let i = 0; i < Math.min(a.length, b.length); i += 1) {
      if (a[i] !== b[i]) return a[i].codePointAt(0) - b[i].codePointAt(0);
    }
    return a.length - b.length;
  }

  // json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
  function canonical(node) {
    if (node instanceof Num) return node.lexeme;
    if (node === null) return 'null';
    if (typeof node === 'boolean') return node ? 'true' : 'false';
    if (typeof node === 'string') return JSON.stringify(node);
    if (Array.isArray(node)) return '[' + node.map(canonical).join(',') + ']';
    return '{' + Object.keys(node).sort(byCodePoint).map(key => JSON.stringify(key) + ':' + canonical(node[key])).join(',') + '}';
  }

  async function sha256(text) {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
  }

  const isObject = node => node !== null && typeof node === 'object' && !Array.isArray(node) && !(node instanceof Num);
  const isRecord = node => isObject(node) && isObject(node.integrity) && Array.isArray(node.events)
    && typeof node.schema_version === 'string';

  function collect(node, found, owner, owners) {
    if (!isObject(node) && !Array.isArray(node)) return;
    if (!Array.isArray(node) && isRecord(node)) {
      found.push(node);
      owners?.push(owner);
      return;
    }
    Object.keys(node).forEach(key => collect(node[key], found, owner?.[key], owners));
  }

  async function verifyRecord(node) {
    const events = node.events;
    if (!events.length) return {ok: false, head: null, events: 0, reason: '没有事件'};
    const head = typeof node.integrity.chain_head === 'string' ? node.integrity.chain_head : null;
    let previous = '0'.repeat(64);
    for (const [index, event] of events.entries()) {
      if (!(event.sequence instanceof Num) || event.sequence.lexeme !== String(index + 1) || event.previous_hash !== previous) {
        return {ok: false, head, events: events.length, reason: '事件顺序或前序哈希不衔接'};
      }
      const {hash, ...body} = event;
      if (await sha256(canonical(body)) !== hash) {
        return {ok: false, head, events: events.length, reason: `第 ${index + 1} 个事件的哈希不一致`};
      }
      previous = hash;
    }
    const payload = Object.create(null);
    Object.keys(node).forEach(key => { if (key !== 'events' && key !== 'integrity') payload[key] = node[key]; });
    const expected = await sha256(canonical(payload));
    const last = events[events.length - 1];
    const sameVersion = last.version instanceof Num && node.version instanceof Num && last.version.lexeme === node.version.lexeme;
    const intact = head === previous && last.input_hash === node.input_hash && sameVersion
      && last.result_hash === expected && node.integrity.result_hash === expected;
    return {ok: intact, head, events: events.length, reason: intact ? null : '记录内容与结果哈希不一致'};
  }

  const verdicts = new WeakMap();
  const workflowRoleHashes = new WeakMap();
  let pending = Promise.resolve();

  function examine(text, value) {
    if (typeof text !== 'string' || !text.includes('"integrity"')) return;
    const found = [], owners = [];
    const raw = parse(text);
    collect(raw, found, value, owners);
    // WorkSwarm logs the digest of each initial tool output. Bind its exact
    // numeric representation to this response, including after a task restore.
    const run = value?.result?.run_id ? value.result : value;
    if (run?.run_id && Array.isArray(run.events)) {
      const rawRun = raw.result?.run_id ? raw.result : raw;
      const initial = (rawRun.history?.length ? rawRun.history : [rawRun.review]).find(item => item?.version?.lexeme === '1');
      const roles = initial?.roles || [];
      workflowRoleHashes.set(run, Promise.all(roles.map(async role =>
        [role.id, await sha256(canonical(role))]
      )).then(entries => new Map(entries)).catch(() => new Map()));
    }
    // A session may repeat the same record under review and history. Only
    // identical content in this response may share the work, never a claimed head.
    const sameContent = new Map();
    const work = Promise.all(found.map(async (node, index) => {
      if (!owners[index]) return;
      const key = found.length === 1 ? '' : canonical(node);
      if (!sameContent.has(key)) sameContent.set(key, verifyRecord(node).catch(() => null));
      const result = await sameContent.get(key);
      if (result) verdicts.set(owners[index], result);
    }));
    pending = pending.then(() => work);
  }

  window.lunhengIntegrity = {
    // Called for every server response; reads only responses that carry an audit record.
    observe(text, value) {
      try { examine(text, value); } catch (error) { /* integrity reporting must never break a request */ }
    },
    workflowRoleHashes: run => workflowRoleHashes.get(run),
    // Resolves once every record seen so far has been examined.
    settle: () => pending,
    status(review) {
      const result = verdicts.get(review);
      return result ? (result.ok ? 'verified' : 'broken') : 'unknown';
    },
    detail(review) { return verdicts.get(review) || null; },
    // For checks outside the page: verify every record inside one JSON text.
    async verifyText(text) {
      const found = [];
      collect(parse(text), found);
      return Promise.all(found.map(verifyRecord));
    },
    // The exact characters that get hashed for the first record in a text, so a check can compare
    // them with Python's own json.dumps. Returns null when the text carries no record.
    payloadText(text) {
      const found = [];
      collect(parse(text), found);
      if (!found.length) return null;
      const node = found[0], payload = Object.create(null);
      Object.keys(node).forEach(key => { if (key !== 'events' && key !== 'integrity') payload[key] = node[key]; });
      return canonical(payload);
    },
  };
})();
