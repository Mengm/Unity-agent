#!/usr/bin/env node
import fs from 'node:fs/promises';
import path from 'node:path';
import https from 'node:https';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { analyze, parseFlame, fluctuations, frameRef } from './profile.mjs';

const sha = value => crypto.createHash('sha256').update(value).digest('hex');
const read = async file => JSON.parse((await fs.readFile(file, 'utf8')).replace(/^\uFEFF/, ''));
async function maybe(file) { try { return await read(file); } catch (e) { if (e.code === 'ENOENT') return null; throw e; } }
async function save(file, data) { await fs.mkdir(path.dirname(path.resolve(file)), { recursive: true }); await fs.writeFile(file, JSON.stringify(data, null, 2)); }

export function reportIdentity(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password) throw new Error('Report URL must be HTTPS without embedded credentials');
  const m = /^\/report\/([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})\/?$/i.exec(url.pathname);
  if (!m) throw new Error('Expected /report/<UUID>; a Unity login conversation is not a report');
  return { origin: url.origin, sid: m[1], report: `${url.origin}/report/${m[1]}` };
}

export function normalizeCookie(text) {
  const value = text.replace(/^\uFEFF/, '').trim().replace(/^Cookie:\s*/i, '');
  if (!value || /[\r\n\0]/.test(value)) throw new Error('Cookie must be one non-empty header value');
  return value;
}

export function cookieHelp(reason, report) {
  const page = report ? reportIdentity(report).report : '当前 UPR 报告页面';
  return `${reason}
请获取或更新这份报告站点的完整 Cookie：
1. 用 Chrome 或 Edge 打开 ${page}，登录并确认报告可读。
2. 按 F12 → Network / 网络，按 Ctrl+R 刷新。
3. 搜索 backend，选择报告数据请求，例如 /backend/cpu/.../list。
4. 在 Headers → Request Headers → Cookie 复制完整值。
5. 保存为独立的一行文本文件，例如 %USERPROFILE%\\Downloads\\upr-cookie.txt；向助手提供实际完整路径。
Cookie 不用贴进聊天，不要放进 skill 或报告目录。
脚本使用 --cookie-file FILE、UPR_COOKIE_FILE 或 UPR_COOKIE；离线 analyze/inspect/fluctuation 无需 Cookie。`;
}

export async function getCookie(options, env = process.env) {
  const file = options['cookie-file'] || env.UPR_COOKIE_FILE;
  let value;
  if (file) {
    try { value = await fs.readFile(file, 'utf8'); }
    catch { throw new Error(cookieHelp('Cookie 文件不存在或不可读，请检查文件路径。', options.report)); }
  } else value = env.UPR_COOKIE;
  if (!value || !value.trim()) {
    throw new Error(cookieHelp('Authentication required: 当前没有可用 Cookie（未配置或文件为空）。', options.report));
  }
  try { return normalizeCookie(value); }
  catch { throw new Error(cookieHelp('Cookie 格式无效：需要完整、单行的请求头值。', options.report)); }
}

export function endpoint(identity, kind, options = {}, cpu) {
  const base = `/backend/sessions/${identity.sid}`;
  let route, filename, metadata = { kind };
  const fixed = { session: [base, 'session.json'], cpu: [`/backend/cpu/${identity.sid}/list`, 'cpu.json'],
    summary: [`/backend/summary/${identity.sid}`, 'summary.json'], graph: [`/backend/graph/${identity.sid}/list`, 'graph.json'] };
  if (fixed[kind]) [route, filename] = fixed[kind];
  else if (kind === 'names' || kind === 'trend') {
    const thread = options.thread || 'Main Thread';
    const q = new URLSearchParams({ threadName: thread });
    metadata.thread = thread;
    if (kind === 'names') {
      route = `${base}/function-trends/function-names?${q}`;
      filename = thread === 'Main Thread' ? 'main-functions.json' : thread === 'Render Thread' ? 'render-functions.json' : `names-${sha(thread).slice(0, 12)}.json`;
    } else {
      if (!options.function) throw new Error('--function is required for trend');
      q.set('functionName', options.function); metadata.functionName = options.function;
      route = `${base}/function-trends?${q}`;
      const label = options.function.replace(/[^A-Za-z0-9._-]+/g, '-').slice(0, 45);
      filename = `trend-${label}-${sha(thread + '\0' + options.function).slice(0, 12)}.json`;
    }
  } else if (kind === 'frame' || kind === 'flame') {
    if (!cpu) throw new Error('Collect cpu.json in this output directory first');
    const ref = frameRef(cpu, Number(options.frame));
    metadata = { ...metadata, ...ref };
    if (kind === 'frame') route = `${base}/frames/${ref.databaseId}/function-info?aggregate=true`;
    else {
      const q = new URLSearchParams({ UIIndex: String(ref.position), frameIndex: String(ref.frame),
        selectedThread: options.threads || 'Main Thread,Render Thread' });
      route = `/backend/flame-details/${identity.sid}/${ref.databaseId}?${q}`;
    }
    filename = `${kind}-${ref.frame}.json`;
  } else throw new Error('Unknown kind; use session,cpu,summary,graph,names,trend,frame,flame');
  return { url: new URL(route, identity.origin).href, filename, metadata };
}

export function requestJSON(url, headers) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers }, response => {
      const status = response.statusCode;
      if (status !== 200 && status !== 400) {
        response.resume();
        // Do not follow redirects or expose response bodies / Set-Cookie headers.
        const message = status === 401 ? cookieHelp('HTTP 401: 当前 Cookie 已失效或认证被拒绝。', headers.Referer) :
          status === 403 ? cookieHelp('HTTP 403: 访问被拒绝；请先确认账号有该报告权限，再核对或更新 Cookie。', headers.Referer) : `HTTP ${status}: request refused`;
        reject(new Error(message));
        return;
      }
      const chunks = []; let length = 0;
      response.on('data', c => {
        length += c.length;
        if (length > 256 * 1024 * 1024) { req.destroy(new Error('Response exceeds 256 MiB')); return; }
        chunks.push(c);
      });
      response.on('error', () => reject(new Error('Response stream failed')));
      response.on('end', () => {
        const bytes = Buffer.concat(chunks);
        let data;
        try { data = JSON.parse(bytes.toString('utf8').replace(/^\uFEFF/, '')); }
        catch { reject(new Error('Expected JSON; login HTML or incompatible endpoint received')); return; }
        if (data?.errorMessage) { reject(new Error(/invalid login state/i.test(data.errorMessage) ? cookieHelp('Authentication expired: 当前 Cookie 已失效，请重新登录后更新。', headers.Referer) : 'UPR returned an API error')); return; }
        if (status !== 200) { reject(new Error(`HTTP ${status}: UPR rejected the request`)); return; }
        resolve({ bytes, data });
      });
    });
    req.setTimeout(30000, () => req.destroy(new Error('Request timed out')));
    req.on('error', () => reject(new Error('HTTPS request failed or timed out')));
  });
}

export async function createClient({ report, out, cookie, refresh = false, transport = requestJSON }) {
  const identity = reportIdentity(report), directory = path.resolve(out);
  const secret = normalizeCookie(cookie);
  await fs.mkdir(directory, { recursive: true });
  const manifestFile = path.join(directory, 'manifest.json');
  const existing = await maybe(manifestFile);
  if (existing && (!Array.isArray(existing.entries) || existing.report !== identity.report)) {
    throw new Error('Output directory has a different/legacy manifest; use a fresh report directory');
  }
  const manifest = existing || { report: identity.report, entries: [] };
  const storeManifest = () => save(manifestFile, manifest);
  return {
    identity,
    async get(kind, options = {}) {
      const cpu = kind === 'frame' || kind === 'flame' ? await maybe(path.join(directory, 'cpu.json')) : undefined;
      const spec = endpoint(identity, kind, options, cpu), dest = path.join(directory, spec.filename);
      if (new URL(spec.url).origin !== identity.origin) throw new Error('Credential destination differs from report origin');
      const old = manifest.entries.find(e => e.filename === spec.filename);
      if (!refresh && old?.url === spec.url) {
        const bytes = await fs.readFile(dest).catch(e => { if (e.code === 'ENOENT') return null; throw e; });
        if (bytes && sha(bytes) === old.sha256) return { file: dest, cached: true, data: JSON.parse(bytes.toString('utf8')) };
      }
      const result = await transport(spec.url, { Cookie: secret, Referer: identity.report,
        'User-Agent': 'Mozilla/5.0', Accept: 'application/json, text/plain, */*' });
      if (kind === 'session' && result.data?.SessionId && result.data.SessionId.toLowerCase() !== identity.sid.toLowerCase()) {
        throw new Error('Server returned a different report session');
      }
      await fs.writeFile(dest, result.bytes);
      const entry = { ...spec.metadata, filename: spec.filename, url: spec.url, bytes: result.bytes.length,
        sha256: sha(result.bytes), fetchedAt: new Date().toISOString() };
      const position = manifest.entries.findIndex(e => e.filename === entry.filename);
      if (position < 0) manifest.entries.push(entry); else manifest.entries[position] = entry;
      await storeManifest();
      return { file: dest, cached: false, data: result.data };
    }
  };
}

function argumentsFor(argv) {
  const [command = 'help', ...rest] = argv, options = {};
  for (let i = 0; i < rest.length; i++) {
    if (!rest[i].startsWith('--')) throw new Error('Expected --option');
    const key = rest[i].slice(2);
    if (key === 'refresh') { options.refresh = true; continue; }
    if (rest[i + 1] === undefined || rest[i + 1].startsWith('--')) throw new Error(`Missing value for --${key}`);
    options[key] = rest[++i];
  }
  return { command, options };
}
const required = (o, key) => { if (!o[key]) throw new Error(`--${key} is required`); return o[key]; };
const num = (o, key) => { if (o[key] === undefined) return undefined; const n = Number(o[key]); if (!Number.isFinite(n)) throw new Error(`Invalid --${key}`); return n; };
const range = o => ({ first: num(o, 'first'), start: num(o, 'start'), end: num(o, 'end') });

export async function main(argv = process.argv.slice(2)) {
  const { command, options: o } = argumentsFor(argv);
  if (command === 'help' || command === '--help') {
    console.log(`UPR read-only downloader and offline analysis (Node.js 20+)
collect --report URL --out DIR [--cookie-file FILE] [--refresh]
get --report URL --out DIR --kind KIND [--thread NAME --function NAME | --frame UI_INDEX] [--cookie-file FILE]
  KIND: session,cpu,summary,graph,names,trend,frame,flame
analyze --dir DIR [--first N | --start FRAME --end FRAME] [--window N] [--output FILE]
inspect --input FLAME_JSON [--frame UI_INDEX] [--match REGEX] [--output FILE]
fluctuation --dir DIR --wait-file TREND_JSON [--log-file TREND_JSON] [--start FRAME --end FRAME]
  [--lag 1 --wait-ms 10 --slow-ms 40 --max-frame-ms 100 --max-log-ms 1 --output FILE]
Authentication: --cookie-file, UPR_COOKIE_FILE, or UPR_COOKIE. Never pass raw cookies as CLI arguments.
Only /backend GET endpoints are implemented. Public /open-api BasicAuth is a different interface.
Results and full metadata stay in files; stdout contains compact summaries.`);
    return;
  }
  if (command === 'collect' || command === 'get') {
    const report = required(o, 'report'), out = required(o, 'out');
    reportIdentity(report); // Resolve a login URL error before asking for credentials.
    const client = await createClient({ report, out, cookie: await getCookie(o), refresh: !!o.refresh });
    const fetch = async (kind, opts = {}) => { const r = await client.get(kind, opts); console.log(JSON.stringify({ kind, file: r.file, cached: r.cached })); return r.data; };
    if (command === 'get') await fetch(required(o, 'kind'), o);
    else {
      // Authentication is verified before requesting other report data. A failure stops collection.
      const session = await fetch('session'); await fetch('cpu'); await fetch('summary');
      await fetch('names', { thread: 'Main Thread' });
      let threads;
      try { threads = JSON.parse(session.Properties?.capturedThreadNames); } catch {}
      if (Array.isArray(threads) ? threads.includes('Render Thread') : session.Properties?.captureRenderThread !== 'false') {
        await fetch('names', { thread: 'Render Thread' });
      }
    }
    return;
  }
  if (command === 'analyze') {
    const dir = path.resolve(required(o, 'dir')), cpu = await read(path.join(dir, 'cpu.json'));
    const manifest = await maybe(path.join(dir, 'manifest.json'));
    const entries = Array.isArray(manifest) ? manifest : manifest?.entries || [];
    const trends = [];
    for (const file of (await fs.readdir(dir)).filter(f => /^trend-.*\.json$/.test(f))) {
      const data = await read(path.join(dir, file));
      const entry = entries.find(e => e.filename === file || `${e.name}.json` === file);
      let thread = entry?.thread;
      if (!thread && entry?.url) { try { thread = new URL(entry.url).searchParams.get('threadName'); } catch {} }
      trends.push({ data, file, thread });
    }
    const result = analyze(cpu, trends, { ...range(o), window: num(o, 'window') ?? 1000 },
      await maybe(path.join(dir, 'session.json')), await maybe(path.join(dir, 'summary.json')));
    const output = path.resolve(o.output || path.join(dir, 'analysis-generated.json'));
    const protect = p => (process.platform === 'win32' ? p.toLowerCase() : p);
    const inputNames = ['cpu.json', 'session.json', 'summary.json', ...trends.map(t => t.file)];
    if (inputNames.some(f => protect(path.join(dir, f)) === protect(output))) throw new Error('Output must not overwrite a source dataset');
    await save(output, result);
    console.log(JSON.stringify({ output, scope: result.scope, ms: result.ms, warnings: result.warnings }));
    return;
  }
  if (command === 'inspect') {
    const input = path.resolve(required(o, 'input')), frame = num(o, 'frame');
    if (frame !== undefined && !Number.isSafeInteger(frame)) throw new Error('Invalid target UI frame');
    const parsed = parseFlame(await read(input), frame);
    const output = path.resolve(o.output || input.replace(/\.json$/i, '') + '.parsed.json');
    if (output === input) throw new Error('Output must not overwrite source flame');
    await save(output, parsed);
    const match = o.match ? new RegExp(o.match) : null;
    console.log(JSON.stringify({ output, profiles: parsed.map(p => ({ thread: p.thread, errors: p.errors,
      missingTarget: p.missingTarget, roots: p.roots.map(r => ({ name: r.name, frame: r.rootFrame, ms: r.totalMs })),
      top: p.nodes.filter(n => (frame === undefined || p.thread !== 'Main Thread' || n.rootFrame === frame) && (!match || match.test(n.name)))
        .sort((a, b) => b.selfMs - a.selfMs).slice(0, 10),
      metadata: match ? p.nodes.filter(n => n.meta && match.test(n.name)).slice(0, 16) : undefined })) }));
    return;
  }
  if (command === 'fluctuation') {
    const dir = path.resolve(required(o, 'dir'));
    const cpu = await read(path.join(dir, 'cpu.json')), wait = await read(required(o, 'wait-file'));
    const log = o['log-file'] ? await read(o['log-file']) : null;
    const result = fluctuations(cpu, wait, log, { ...range(o), lag: num(o, 'lag') ?? 1,
      waitMs: num(o, 'wait-ms') ?? 10, slowMs: num(o, 'slow-ms') ?? 40,
      maxFrameMs: num(o, 'max-frame-ms') ?? 100, maxLogMs: num(o, 'max-log-ms') ?? 1 });
    const output = path.resolve(o.output || path.join(dir, 'fluctuation-generated.json'));
    await save(output, result); console.log(JSON.stringify({ output, ...result, rows: undefined }));
    return;
  }
  throw new Error('Unknown command; run --help');
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch(error => { console.error(error.message); process.exitCode = 1; });
}
