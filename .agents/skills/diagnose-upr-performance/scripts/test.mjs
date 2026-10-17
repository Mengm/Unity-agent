import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import https from 'node:https';
import { Readable } from 'node:stream';
import { EventEmitter } from 'node:events';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { stats, validateCpu, selectIndices, frameRef, parseFlame, unionMs, fluctuations, analyze } from './profile.mjs';
import { reportIdentity, normalizeCookie, endpoint, createClient, requestJSON, getCookie } from './upr.mjs';

const sid = '00000000-0000-4000-8000-000000000001';
const report = `https://example.invalid/report/${sid}#threads`;
const cpu = { frameIndex: [100, 101, 102], id: [7001, 7004, 7008], timestamp: [0, 20, 70], frameTime: [20000, 50000, 17000], scriptTime: [2000, 3000, 4000] };
const trend = { FunctionName: 'Wait', CPUTime: [15000, 0, 0], Count: [1, 0, 0] };

async function tempCase(fn) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'upr-skill-test-'));
  try { return await fn(dir); }
  finally {
    const resolved = path.resolve(dir);
    if (path.dirname(resolved) !== path.resolve(os.tmpdir()) || !path.basename(resolved).startsWith('upr-skill-test-')) {
      throw new Error('Refusing cleanup outside task-created temp directory');
    }
    await fs.rm(resolved, { recursive: true, force: true });
  }
}

test('quantiles have documented floor behavior and do not mutate input', () => {
  const input = [4, 1, 2, 3];
  assert.deepEqual([stats(input).mean, stats(input).p50, stats(input).p95], [2.5, 2, 3]);
  assert.deepEqual(input, [4, 1, 2, 3]);
  assert.equal(stats([]).mean, null);
});

test('first N means first observed samples, with independent database ids', () => {
  assert.deepEqual(selectIndices(cpu, { first: 2 }), [0, 1]);
  assert.deepEqual(selectIndices(cpu, { start: 101, end: 102 }), [1, 2]);
  assert.deepEqual(frameRef(cpu, 101), { position: 1, frame: 101, databaseId: 7004 });
  assert.throws(() => selectIndices(cpu, { first: 4 }), /unavailable/);
  assert.throws(() => selectIndices(cpu, { first: 1, start: 100 }), /OR/);
  assert.throws(() => frameRef(cpu, 99), /absent/);
});

test('invalid length, duplicates and unsafe numeric ids are rejected', () => {
  assert.throws(() => validateCpu({ ...cpu, scriptTime: [1] }), /length mismatch/);
  assert.throws(() => validateCpu({ ...cpu, frameIndex: [100, 100, 102] }), /Duplicate/);
  assert.throws(() => frameRef({ ...cpu, id: [Number.MAX_SAFE_INTEGER + 1, 4, 5] }, 100), /Invalid database/);
});

test('backend flame URL uses array position, actual UI index and database id separately', () => {
  const e = endpoint(reportIdentity(report), 'flame', { frame: '101' }, cpu);
  const url = new URL(e.url);
  assert.match(url.pathname, /\/7004$/);
  assert.equal(url.searchParams.get('UIIndex'), '1');
  assert.equal(url.searchParams.get('frameIndex'), '101');
  assert.equal(url.origin, 'https://example.invalid');
});

function flame() {
  return { shared: { frames: [{ name: 'Main Thread(Frame Index:101)' }, { name: 'Work' },
    { name: 'Version', meta: { requested: '9007199254740993', readyBeforeJoin: '0' } }] }, profiles: [
    { name: 'Main Thread', type: 'evented', unit: 'microseconds', events: [
      { type: 'O', frame: 0, at: 1000 }, { type: 'O', frame: 1, at: 1200 },
      { type: 'O', frame: 2, at: 1500 }, { type: 'C', frame: 2, at: 1500 },
      { type: 'C', frame: 1, at: 2200 }, { type: 'C', frame: 0, at: 3000 }] }] };
}

test('flame preserves zero-duration metadata, precise string ids and self/inclusive time', () => {
  const [p] = parseFlame(flame(), 101);
  assert.deepEqual(p.errors, []);
  assert.equal(p.nodes.find(n => n.name === 'Work').totalMs, 1);
  assert.equal(p.roots[0].selfMs, 1);
  assert.equal(p.nodes.find(n => n.name === 'Version').meta.requested, '9007199254740993');
  assert.equal(p.nodes.find(n => n.name === 'Version').totalMs, 0);
  assert.equal(unionMs(p.nodes), 2);
});

test('missing requested frame is not replaced by next available frame', () => {
  const [p] = parseFlame(flame(), 100);
  assert.equal(p.missingTarget, true);
  assert.equal(p.roots[0].rootFrame, 101);
});

test('malformed and unsupported flame formats are visible', () => {
  const d = flame(); d.profiles[0].events.pop();
  assert.match(parseFlame(d)[0].errors.join(), /unclosed/);
  d.profiles[0].unit = 'bytes';
  assert.throws(() => parseFlame(d), /Unsupported/);
});

test('lag uses UI frame identity, not adjacent array position across gaps', () => {
  const gapped = { ...cpu, frameIndex: [100, 102, 103] };
  const result = fluctuations(gapped, trend, null, { lag: 1, maxFrameMs: 100 });
  assert.equal(result.count, 1);
  assert.equal(result.rows[0].frame, 103);
  assert.equal(result.rows[0].sourceFrame, 102);
  assert.equal(result.missingLag, 2);
});

test('cohort filters and denominator are explicit and summary converts microseconds', () => {
  const r = fluctuations(cpu, trend, { CPUTime: [0, 0, 0] }, { start: 101, end: 102, lag: 1 });
  assert.equal(r.count, 2); assert.equal(r.slowWithWaitAboveThreshold, 1);
  assert.equal(r.waitAboveThreshold.mean, 50); assert.equal(r.waitZero.mean, 17);
  const a = analyze(cpu, [{ data: trend, thread: 'Main Thread' }], { first: 2, window: 1 });
  assert.equal(a.ms.mean, 35); assert.equal(a.scope.first, 100); assert.equal(a.trends[0].ms.mean, 7.5);
  assert.equal(a.segments.length, 2);
});

test('report URLs reject login paths, HTTP and embedded credentials', () => {
  assert.throws(() => reportIdentity('https://id.unity.cn/en/conversations/anything'), /Expected/);
  assert.throws(() => reportIdentity(report.replace('https:', 'http:')), /HTTPS/);
  assert.throws(() => reportIdentity(report.replace('https://', 'https://name:secret@')), /credentials/);
  assert.equal(reportIdentity(report).report, report.split('#')[0]);
  assert.equal(normalizeCookie('Cookie: sample=synthetic\n'), 'sample=synthetic');
  assert.throws(() => normalizeCookie('sample=x\r\nInjected: x'), /one non-empty/);
});

test('transport is pinned to origin, credentials never enter files, cache validates checksum', async () => tempCase(async dir => {
  const secret = 'SYNTHETIC_COOKIE_NOT_A_REAL_CREDENTIAL'; let calls = 0;
  const transport = async (url, headers) => {
    calls++; assert.equal(new URL(url).origin, 'https://example.invalid');
    assert.equal(headers.Cookie, secret); assert.equal(headers.Referer, report.split('#')[0]);
    const data = { frameIndex: [1], id: [40], frameTime: [1000] };
    return { bytes: Buffer.from(JSON.stringify(data)), data };
  };
  const c = await createClient({ report, out: dir, cookie: secret, transport });
  await c.get('cpu'); assert.equal((await c.get('cpu')).cached, true); assert.equal(calls, 1);
  await fs.writeFile(path.join(dir, 'cpu.json'), '{}');
  await c.get('cpu'); assert.equal(calls, 2);
  for (const f of await fs.readdir(dir)) assert.equal((await fs.readFile(path.join(dir, f), 'utf8')).includes(secret), false);
  await assert.rejects(createClient({ report: report.replace(sid, '00000000-0000-4000-8000-000000000002'), out: dir, cookie: secret, transport }), /different/);
}));

test('HTTP redirects are rejected without following them or exposing response text', async t => {
  let calls = 0;
  t.mock.method(https, 'get', (_url, _opts, callback) => {
    calls++;
    const request = new EventEmitter(); request.setTimeout = () => request;
    queueMicrotask(() => {
      const response = Readable.from(['SYNTHETIC_PRIVATE_RESPONSE']);
      response.statusCode = 302; response.headers = { location: 'https://another.invalid/' };
      callback(response);
    });
    return request;
  });
  await assert.rejects(requestJSON('https://example.invalid/', {}), e => /HTTP 302/.test(e.message) && !e.message.includes('PRIVATE'));
  assert.equal(calls, 1);
});

test('UPR HTTP 400 invalid-login response is classified without leaking server content', async t => {
  t.mock.method(https, 'get', (_url, _opts, callback) => {
    const request = new EventEmitter(); request.setTimeout = () => request;
    queueMicrotask(() => {
      const response = Readable.from([Buffer.from(JSON.stringify({ errorMessage: 'invalid login state SYNTHETIC_PRIVATE_RESPONSE' }))]);
      response.statusCode = 400; callback(response);
    });
    return request;
  });
  await assert.rejects(requestJSON('https://example.invalid/', {}), e => /Authentication expired/.test(e.message) && /F12/.test(e.message) && !e.message.includes('PRIVATE'));
});

test('collect without credentials shows acquisition steps before creating output or making a request', async () => tempCase(async dir => {
  const out = path.join(dir, 'not-created');
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !['UPR_COOKIE', 'UPR_COOKIE_FILE'].includes(k)));
  const child = spawnSync(process.execPath, [fileURLToPath(new URL('./upr.mjs', import.meta.url)), 'collect', '--report', report, '--out', out],
    { env, encoding: 'utf8', timeout: 5000 });
  assert.equal(child.status, 1);
  assert.equal(child.stdout, '');
  assert.match(child.stderr, /Authentication required/);
  assert.match(child.stderr, /F12/);
  assert.match(child.stderr, /Request Headers/);
  assert.match(child.stderr, /upr-cookie\.txt/);
  await assert.rejects(fs.access(out), { code: 'ENOENT' });
}));

test('missing, empty and malformed Cookie files receive guidance without leaking values', async () => tempCase(async dir => {
  const file = path.join(dir, 'cookie.txt');
  const options = { report, 'cookie-file': file };
  await assert.rejects(getCookie(options, {}), e => /Cookie/.test(e.message) && /F12/.test(e.message));
  await fs.writeFile(file, '   \n');
  await assert.rejects(getCookie(options, {}), /Authentication required/);
  await fs.writeFile(file, 'SYNTHETIC_SECRET\r\nInjected: x');
  await assert.rejects(getCookie(options, {}), e => /格式无效/.test(e.message) && !e.message.includes('SYNTHETIC_SECRET'));
}));

test('configured Cookie source is reused with explicit file precedence', async () => tempCase(async dir => {
  const file = path.join(dir, 'cookie.txt');
  await fs.writeFile(file, 'Cookie: sample=synthetic-file\n');
  assert.equal(await getCookie({ report, 'cookie-file': file }, { UPR_COOKIE: 'sample=synthetic-env' }), 'sample=synthetic-file');
  assert.equal(await getCookie({ report }, { UPR_COOKIE_FILE: file }), 'sample=synthetic-file');
  assert.equal(await getCookie({ report }, { UPR_COOKIE: 'sample=synthetic-env' }), 'sample=synthetic-env');
}));

test('offline analyze succeeds without a Cookie', async () => tempCase(async dir => {
  await fs.writeFile(path.join(dir, 'cpu.json'), JSON.stringify(cpu));
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !['UPR_COOKIE', 'UPR_COOKIE_FILE'].includes(k)));
  const child = spawnSync(process.execPath, [fileURLToPath(new URL('./upr.mjs', import.meta.url)), 'analyze', '--dir', dir],
    { env, encoding: 'utf8', timeout: 5000 });
  assert.equal(child.status, 0, child.stderr);
  const result = JSON.parse(await fs.readFile(path.join(dir, 'analysis-generated.json'), 'utf8'));
  assert.equal(result.scope.count, 3);
}));

test('403 guidance includes report permission checks and hides response contents', async t => {
  t.mock.method(https, 'get', (_url, _opts, callback) => {
    const request = new EventEmitter(); request.setTimeout = () => request;
    queueMicrotask(() => {
      const response = Readable.from(['SYNTHETIC_PRIVATE_RESPONSE']);
      response.statusCode = 403; callback(response);
    });
    return request;
  });
  await assert.rejects(requestJSON('https://example.invalid/', { Referer: report }), e => /HTTP 403/.test(e.message) && /权限/.test(e.message) && !e.message.includes('PRIVATE'));
});
