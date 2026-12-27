const SRC = new URLSearchParams(location.search).get('src') || 'https://raw.githubusercontent.com/Enoch-Nemili/codeagent-ai/main/';
const FILES = ['codeagent/__init__.py', 'codeagent/models/__init__.py', 'codeagent/models/findings.py', 'codeagent/models/state.py', 'codeagent/agents/__init__.py', 'codeagent/agents/orchestrator.py'];
const GLUE = `
import sys, json
sys.path.insert(0, '/home/pyodide')
from codeagent.agents.orchestrator import build_report
from codeagent.models.findings import Finding

def review(payload):
    d = json.loads(payload)
    mk = lambda xs: [Finding(**x) for x in xs]
    r = build_report(pr_url="https://github.com/owner/repo/pull/42", pr_title="Add login and file helpers",
                     logic_findings=mk(d["logic"]), style_findings=mk(d["style"]), security_findings=mk(d["security"]))
    return json.dumps({"report": json.loads(r.model_dump_json()), "markdown": r.format_markdown()})
`;

const CODE = [
  'import sqlite3', 'import os', 'import pickle', '', 'DB_PASSWORD = "admin123"', 'API_KEY = "sk-secret-key-12345"', '',
  'def login(username, password):', '    conn = sqlite3.connect("users.db")',
  `    query = "SELECT * FROM users WHERE username='" + username + "' AND password='" + password + "'"`,
  '    result = conn.execute(query)', '    user = result.fetchone()', '    return user', '',
  'def get_users(data):', '    users = pickle.loads(data)', '    return users', '',
  'def get_items(items, index):', '    return items[index]', '',
  'def process_file(filename):', '    path = "/data/" + filename', '    f = open(path, "r")', '    content = f.read()', '    return content',
];

const F = (agent, line, severity, category, confidence, message, suggestion) => ({ file: 'app/auth.py', line, severity, category, agent, confidence, message, suggestion });
const FINDINGS = {
  security: [
    F('security', 10, 'critical', 'sql-injection', 0.97, 'The query is built by concatenating username and password, so input like \' OR 1=1 -- bypasses login.', 'Use a parameterized query: conn.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password)).'),
    F('security', 5, 'critical', 'hardcoded-secret', 0.95, 'Database password is hardcoded in source and will be exposed in version control.', 'Load it from an environment variable or a secrets manager.'),
    F('security', 6, 'critical', 'hardcoded-secret', 0.95, 'API key is hardcoded in source.', 'Move it to an environment variable and rotate the leaked key.'),
    F('security', 16, 'critical', 'insecure-deserialization', 0.92, 'pickle.loads on untrusted data can execute arbitrary code.', 'Use json.loads with schema validation instead of pickle.'),
    F('security', 23, 'warning', 'path-traversal', 0.88, 'filename is joined into a path unchecked, so "../etc/passwd" escapes /data/.', 'Resolve the path and verify it stays inside /data/ before opening.'),
  ],
  logic: [
    F('logic', 20, 'warning', 'edge-case', 0.74, 'No bounds check: an out-of-range index raises IndexError.', 'Validate 0 <= index < len(items) or return a default.'),
    F('logic', 24, 'warning', 'bug', 0.81, 'The file is opened but never closed, leaking a file handle on every call.', 'Use "with open(path) as f:" so it is always closed.'),
    F('logic', 9, 'warning', 'bug', 0.70, 'The database connection is never closed.', 'Use a context manager or call conn.close() in a finally block.'),
    F('logic', 23, 'warning', 'path-traversal', 0.62, 'User-controlled filename can point outside the data directory.', 'Sanitize the filename before building the path.'),
  ],
  style: [
    F('style', 2, 'suggestion', 'best-practice', 0.90, 'os is imported but never used.', 'Remove the unused import.'),
    F('style', 24, 'suggestion', 'best-practice', 0.77, 'Manual open/read is less idiomatic than a context manager.', 'Prefer: with open(path) as f: return f.read()'),
    F('style', 8, 'suggestion', 'readability', 0.55, 'login returns a raw row or None with no type hints, so callers must guess.', 'Add type hints and return a clear User object or None.'),
    F('style', 5, 'suggestion', 'hardcoded-secret', 0.60, 'Constant holds a credential; configuration belongs outside code.', 'Read configuration from the environment.'),
  ],
};
const AGENTS = [
  { id: 'logic', name: 'Logic agent', desc: 'bugs, edge cases, error handling', color: 'var(--logic)' },
  { id: 'style', name: 'Style agent', desc: 'naming, idioms, readability', color: 'var(--style)' },
  { id: 'security', name: 'Security agent', desc: 'injection, secrets, unsafe I/O', color: 'var(--security)' },
];

const $ = id => document.getElementById(id);
const esc = s => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
const sleep = ms => new Promise(r => setTimeout(r, reduce ? 0 : ms));
let reviewFn = null, runToken = 0;

function hl(line) {
  let s = esc(line);
  s = s.replace(/(&quot;.*?&quot;)/g, '<span class="tk-s">$1</span>');
  s = s.replace(/\b(import|def|return)\b/g, '<span class="tk-k">$1</span>');
  s = s.replace(/\b(login|get_users|get_items|process_file)\b(?=\()/g, '<span class="tk-f">$1</span>');
  return s;
}

function renderDiff(shown = {}, merged = {}) {
  const box = $('diff'); box.replaceChildren();
  CODE.forEach((t, i) => {
    const n = i + 1;
    const row = document.createElement('div');
    const has = (shown[n] || []).length || (merged[n] || []).length;
    row.className = 'dl add' + (has ? ' hit' : '');
    row.innerHTML = `<span class="n">${n}</span><span class="s">+</span><span class="t">${hl(t) || ' '}</span>`;
    box.appendChild(row);
    const list = [...(shown[n] || []).map(f => [f, false]), ...(merged[n] || []).map(f => [f, true])];
    if (list.length) {
      const c = document.createElement('div'); c.className = 'comments';
      for (const [f, isMerged] of list) {
        const el = document.createElement('div');
        el.className = `cmt ${f.agent}${isMerged ? ' merged' : ''}`;
        el.innerHTML = `<div class="cmt-h"><span class="who ${f.agent}">${f.agent} agent</span><span class="sev ${f.severity}">${f.severity}</span><span class="cat">${f.category}</span><span class="conf">conf ${f.confidence.toFixed(2)}</span></div>` +
          `<div class="msg">${esc(f.message)}</div><div class="fix">${esc(f.suggestion)}</div>` +
          (isMerged ? `<div class="mergenote">merged by orchestrator: duplicate of a ${esc(f._keptBy)} finding on this line</div>` : '');
        c.appendChild(el);
      }
      box.appendChild(c);
    }
  });
}

function renderToggles() {
  const box = $('toggles');
  for (const a of AGENTS) {
    const l = document.createElement('label'); l.className = 'tog';
    l.innerHTML = `<span class="l"><input type="checkbox" checked data-agent="${a.id}"><span class="dot" style="background:${a.color}"></span><span>${a.name}<small>${a.desc}</small></span></span><span class="state" id="st-${a.id}">idle</span>`;
    box.appendChild(l);
  }
  box.addEventListener('change', () => { if (reviewFn) run(true); });
}

const enabled = () => AGENTS.filter(a => document.querySelector(`input[data-agent="${a.id}"]`).checked).map(a => a.id);
const minConf = () => parseFloat($('conf').value);
const key = f => `${f.line}|${f.category}|${f.agent}|${f.message}`;

function setGraph(state) {
  const on = (id, v) => $(id).classList.toggle('on', v);
  const flow = (id, cls, v) => { const e = $(id); e.classList.toggle('flow', v); e.classList.toggle(cls, v); };
  for (const a of AGENTS) $('g-' + a.id).classList.toggle('off', !enabled().includes(a.id));
  on('g-pr', state.pr); on('g-fetch', state.pr); flow('e-pr', 'orch', !!state.fetching);
  const ed = { logic: ['e-l1', 'e-l2'], style: ['e-s1', 'e-s2'], security: ['e-x1', 'e-x2'] };
  for (const a of AGENTS) {
    on('g-' + a.id, !!state[a.id]);
    flow(ed[a.id][0], a.id, state[a.id] === 'run');
    flow(ed[a.id][1], a.id, state.orch === 'run' && enabled().includes(a.id));
  }
  on('g-orch', !!state.orch); on('g-out', !!state.out); flow('e-out', 'orch', state.out === 'run');
}

async function run(instant = false) {
  if (!reviewFn) return;
  const token = ++runToken;
  const ag = enabled(), mc = minConf();
  const input = { logic: [], style: [], security: [] };
  for (const a of ag) input[a] = FINDINGS[a].filter(f => f.confidence >= mc);
  const raw = [...input.logic, ...input.style, ...input.security];
  const { report, markdown } = JSON.parse(reviewFn(JSON.stringify(input)));
  const keptKeys = new Set(report.findings.map(key));
  const mergedList = raw.filter(f => !keptKeys.has(key(f))).map(f => {
    const winner = report.findings.find(k => k.line === f.line && k.category === f.category);
    return { ...f, _keptBy: winner ? winner.agent : 'another' };
  });

  $('prc').hidden = true;
  for (const a of AGENTS) $('st-' + a.id).textContent = ag.includes(a.id) ? 'queued' : 'off';
  $('run').disabled = true;

  if (!instant) {
    renderDiff();
    setGraph({ pr: true, fetching: true }); await sleep(600); if (token !== runToken) return;
    const st = { pr: true };
    for (const a of ag) { st[a] = 'run'; $('st-' + a).innerHTML = '<span style="color:var(--text)">reviewing…</span>'; }
    setGraph(st);
    const shown = {};
    const order = ag.flatMap(a => input[a].map(f => f)).sort((x, y) => x.confidence < y.confidence ? 1 : -1);
    const counts = Object.fromEntries(ag.map(a => [a, 0]));
    for (const f of order) {
      await sleep(260); if (token !== runToken) return;
      (shown[f.line] ||= []).push(f); counts[f.agent]++;
      $('st-' + f.agent).textContent = `${counts[f.agent]} found`;
      renderDiff(shown);
    }
    for (const a of ag) { st[a] = 'done'; $('st-' + a).textContent = `${counts[a]} found`; }
    st.orch = 'run'; setGraph(st);
    $('funnel').innerHTML = `<span class="spin"></span> Orchestrator merging <b>${raw.length}</b> findings…`;
    await sleep(900); if (token !== runToken) return;
    st.orch = 'done'; st.out = 'run'; setGraph(st);
    await sleep(500); if (token !== runToken) return;
    st.out = 'done'; setGraph(st);
  } else {
    const st = { pr: true, orch: 'done', out: 'done' };
    for (const a of ag) st[a] = 'done';
    setGraph(st);
    for (const a of AGENTS) $('st-' + a.id).textContent = ag.includes(a.id) ? `${input[a.id].length} found` : 'off';
  }

  const shown = {}, merged = {};
  for (const f of report.findings) (shown[f.line] ||= []).push(f);
  for (const f of mergedList) (merged[f.line] ||= []).push(f);
  renderDiff(shown, merged);
  $('tc').textContent = report.critical_count; $('tw').textContent = report.warning_count; $('tg').textContent = report.suggestion_count;
  $('funnel').innerHTML = `<b>${raw.length}</b> raw findings <span class="arrow">→</span> <b>${mergedList.length}</b> duplicates merged <span class="arrow">→</span> <b>${report.total_findings}</b> in the report, critical first`;
  $('md').innerHTML = mdToHtml(markdown);
  $('prc').hidden = false;
  $('run').disabled = false;
}

function mdToHtml(md) {
  const inline = s => esc(s).replace(/\*\*`([^`]+)`\*\*/g, '<b><code>$1</code></b>').replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>').replace(/^\*(.+)\*$/, '<em>$1</em>');
  const out = []; let inList = false;
  for (const raw of md.split('\n')) {
    const line = raw.trimEnd();
    if (/^- /.test(line)) { if (!inList) { out.push('<ul>'); inList = true; } out.push('<li>' + inline(line.slice(2))); continue; }
    if (/^\s+> /.test(line)) { out.push('<blockquote>' + inline(line.replace(/^\s+> /, '')) + '</blockquote></li>'); continue; }
    if (inList && line === '') continue;
    if (inList) { out.push('</ul>'); inList = false; }
    if (line.startsWith('## ')) out.push('<h2>' + inline(line.slice(3)) + '</h2>');
    else if (line.startsWith('### ')) out.push('<h3>' + inline(line.slice(4)) + '</h3>');
    else if (line === '---') out.push('<hr>');
    else if (line) out.push('<p>' + inline(line) + '</p>');
  }
  if (inList) out.push('</ul>');
  return out.join('');
}

async function boot() {
  try {
    const py = await loadPyodide();
    $('statusText').textContent = 'Installing Pydantic…';
    await py.loadPackage(['pydantic']);
    $('statusText').textContent = 'Fetching the orchestrator source…';
    const texts = await Promise.all(FILES.map(async f => { const r = await fetch(SRC + f); if (!r.ok) throw new Error(`could not fetch ${f} (${r.status})`); return [f, await r.text()]; }));
    for (const [f, t] of texts) { py.FS.mkdirTree('/home/pyodide/' + f.split('/').slice(0, -1).join('/')); py.FS.writeFile('/home/pyodide/' + f, t); }
    py.runPython(GLUE);
    reviewFn = py.globals.get('review');
    $('status').innerHTML = '<span style="color:var(--green)">●</span> Python ready';
    $('run').disabled = false; $('instant').disabled = false;
  } catch (err) {
    $('status').innerHTML = ''; $('status').textContent = 'Could not start: ' + err.message;
  }
}

$('run').onclick = () => run(false);
$('instant').onclick = () => run(true);
$('conf').oninput = () => { $('confv').textContent = parseFloat($('conf').value).toFixed(2); if (reviewFn) run(true); };
renderToggles(); renderDiff(); setGraph({});
boot();
