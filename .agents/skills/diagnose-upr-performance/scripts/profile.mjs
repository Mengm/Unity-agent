// Deterministic UPR analysis. No network and no credentials.
export function stats(values) {
  if (!values.length) return { n: 0, mean: null, min: null, p50: null, p90: null, p95: null, p99: null, max: null };
  if (values.some(v => !Number.isFinite(v))) throw new Error('Non-finite observation');
  const sorted = [...values].sort((a, b) => a - b);
  const q = p => sorted[Math.floor((sorted.length - 1) * p)];
  return { n: values.length, mean: values.reduce((a, b) => a + b, 0) / values.length,
    min: sorted[0], p50: q(.5), p90: q(.9), p95: q(.95), p99: q(.99), max: sorted.at(-1) };
}

export function validateCpu(cpu) {
  if (!Array.isArray(cpu.frameIndex) || !cpu.frameIndex.length) throw new Error('CPU frameIndex is missing or empty');
  const n = cpu.frameIndex.length;
  for (const key of ['id', 'frameTime']) {
    if (!Array.isArray(cpu[key]) || cpu[key].length !== n) throw new Error(`CPU ${key} length mismatch`);
  }
  for (const [key, value] of Object.entries(cpu)) {
    if (Array.isArray(value) && value.length !== n) throw new Error(`CPU ${key} length mismatch`);
    if (key.endsWith('Time') && Array.isArray(value) && value.some(v => !Number.isFinite(v) || v < 0)) {
      throw new Error(`Invalid CPU timing: ${key}`);
    }
  }
  const gaps = [];
  for (let i = 0; i < n; i++) {
    if (!Number.isSafeInteger(cpu.frameIndex[i])) throw new Error('Unsafe or invalid UI frame index');
    if (i && cpu.frameIndex[i] <= cpu.frameIndex[i - 1]) throw new Error('Duplicate or unordered UI frame index');
    if (i && cpu.frameIndex[i] !== cpu.frameIndex[i - 1] + 1) gaps.push([cpu.frameIndex[i - 1], cpu.frameIndex[i]]);
  }
  return { count: n, first: cpu.frameIndex[0], last: cpu.frameIndex.at(-1), gaps };
}

export function selectIndices(cpu, { first, start, end } = {}) {
  validateCpu(cpu);
  if (first !== undefined && (start !== undefined || end !== undefined)) throw new Error('Use --first OR --start/--end');
  if (first !== undefined && (!Number.isSafeInteger(first) || first <= 0 || first > cpu.frameIndex.length)) {
    throw new Error('Requested first-frame count is invalid or unavailable');
  }
  if (start !== undefined && !Number.isSafeInteger(start) || end !== undefined && !Number.isSafeInteger(end)) {
    throw new Error('Frame bounds must be integers');
  }
  if (start !== undefined && end !== undefined && start > end) throw new Error('Start exceeds end');
  const indices = cpu.frameIndex.map((_, i) => i).filter(i => first !== undefined ? i < first :
    (start === undefined || cpu.frameIndex[i] >= start) && (end === undefined || cpu.frameIndex[i] <= end));
  if (!indices.length) throw new Error('Selected frame range is empty');
  return indices;
}

export function frameRef(cpu, frame) {
  validateCpu(cpu);
  const position = cpu.frameIndex.indexOf(frame);
  if (position < 0) throw new Error(`UI frame ${frame} is absent`);
  const databaseId = cpu.id[position];
  if (typeof databaseId === 'number' ? !Number.isSafeInteger(databaseId) || databaseId < 0 :
    typeof databaseId !== 'string' || !/^\d+$/.test(databaseId)) {
    throw new Error('Invalid database frame id');
  }
  return { position, frame, databaseId };
}

export function validateTrend(cpu, trend) {
  for (const key of ['CPUTime', 'SelfCPUTime', 'Count', 'GCAlloc', 'SelfGCAlloc']) {
    if (key === 'CPUTime' || trend[key] !== undefined) {
      if (!Array.isArray(trend[key]) || trend[key].length !== cpu.frameIndex.length) throw new Error(`Trend ${key} length mismatch`);
      if (trend[key].some(v => !Number.isFinite(v) || v < 0)) throw new Error(`Invalid trend ${key}`);
    }
  }
}

export function analyze(cpu, trends = [], options = {}, session = null, summary = null) {
  const validation = validateCpu(cpu), indices = selectIndices(cpu, options);
  const window = options.window ?? 1000;
  if (!Number.isSafeInteger(window) || window <= 0) throw new Error('Invalid window size');
  const timings = indices.map(i => cpu.frameTime[i] / 1000);
  const thresholds = [16.7, 20, 25, 1000 / 30, 50, 100, 200, 500, 1000];
  const warnings = [];
  if (validation.gaps.length) warnings.push('Frame index gaps exist; do not assume adjacent array positions are adjacent UI frames.');
  if (options.start !== undefined && options.start < validation.first || options.end !== undefined && options.end > validation.last) {
    warnings.push('Requested bounds extend outside this capture; actual scope is recorded.');
  }
  let elapsed = null;
  if (cpu.timestamp) {
    const times = indices.map(i => cpu.timestamp[i]);
    if (times.every((t, i) => Number.isFinite(t) && (!i || t >= times[i - 1]))) elapsed = (times.at(-1) - times[0]) / 1000;
    else warnings.push('Timestamps are invalid or non-monotonic; elapsed-rate calculation omitted.');
  }
  const trendStats = trends.map(({ data, thread, file }) => {
    validateTrend(cpu, data);
    return { file, thread: thread || data.ThreadName || 'unknown', function: data.FunctionName,
      ms: stats(indices.map(i => data.CPUTime[i] / 1000)),
      calls: data.Count ? indices.reduce((s, i) => s + data.Count[i], 0) : null };
  });
  const segments = [];
  for (let j = 0; j < indices.length; j += window) {
    const is = indices.slice(j, j + window);
    segments.push({ first: cpu.frameIndex[is[0]], last: cpu.frameIndex[is.at(-1)],
      ms: stats(is.map(i => cpu.frameTime[i] / 1000)), over16_7: is.filter(i => cpu.frameTime[i] > 16700).length });
  }
  return { scope: { requested: options, first: cpu.frameIndex[indices[0]], last: cpu.frameIndex[indices.at(-1)], count: indices.length,
      elapsedTimestampSec: elapsed }, validation, warnings, session, officialSummary: summary?.summary ?? summary,
    units: 'CPU/trend microseconds converted to milliseconds; timestamps in milliseconds',
    quantile: 'sorted[floor((n-1)*q)]', ms: stats(timings),
    fps: { inverseMeanFrameMs: 1000 / stats(timings).mean,
      observedIntervalsPerTimestampSecond: elapsed > 0 ? (indices.length - 1) / elapsed : null,
      note: 'Not interchangeable with arithmetic mean FPS or measured presentation rate.' },
    thresholds: thresholds.map(ms => { const count = timings.filter(t => t > ms).length; return { ms, count, percent: count * 100 / timings.length }; }),
    modules: Object.fromEntries(Object.entries(cpu).filter(([k, v]) => k.endsWith('Time') && Array.isArray(v))
      .map(([k, v]) => [k, stats(indices.map(i => v[i] / 1000))])),
    topFrames: [...indices].sort((a, b) => cpu.frameTime[b] - cpu.frameTime[a]).slice(0, 25)
      .map(i => ({ frame: cpu.frameIndex[i], databaseId: cpu.id[i], ms: cpu.frameTime[i] / 1000 })),
    segments, trends: trendStats };
}

export function parseFlame(doc, targetFrame) {
  if (!Array.isArray(doc.shared?.frames) || !Array.isArray(doc.profiles)) throw new Error('Not an evented speedscope document');
  const factors = { seconds: 1000, milliseconds: 1, microseconds: .001, nanoseconds: .000001 };
  return doc.profiles.map(profile => {
    if (profile.type !== 'evented' || !factors[profile.unit]) throw new Error('Unsupported flame type or time unit');
    const factor = factors[profile.unit], stack = [], nodes = [], errors = [];
    for (const event of profile.events) {
      if (!Number.isFinite(event.at) || !Number.isSafeInteger(event.frame) || !doc.shared.frames[event.frame]) {
        errors.push('Invalid event reference/time'); continue;
      }
      if (event.type === 'O') {
        const shared = doc.shared.frames[event.frame];
        const match = !stack.length && /\(Frame Index:(\d+)\)$/.exec(shared.name);
        stack.push({ name: shared.name, meta: shared.meta, index: event.frame, start: event.at, childrenTime: 0,
          rootFrame: stack.length ? stack[0].rootFrame : match ? Number(match[1]) : null,
          path: stack.map(n => n.name).join(' > ') });
      } else if (event.type === 'C') {
        const node = stack.pop();
        if (!node || node.index !== event.frame) { errors.push('Unbalanced close event'); continue; }
        node.end = event.at;
        node.totalMs = (event.at - node.start) * factor;
        node.selfMs = (event.at - node.start - node.childrenTime) * factor;
        if (node.totalMs < 0 || node.selfMs < -.001) errors.push('Negative duration or overlapping children');
        delete node.childrenTime;
        nodes.push(node);
        if (stack.length) stack.at(-1).childrenTime += event.at - node.start;
      } else errors.push('Unknown event type');
    }
    if (stack.length) errors.push(`${stack.length} unclosed events`);
    const roots = nodes.filter(n => !n.path);
    return { thread: profile.name, unit: profile.unit, errors,
      targetFrame: targetFrame ?? null,
      missingTarget: targetFrame !== undefined && !roots.some(n => n.rootFrame === targetFrame), roots, nodes };
  });
}

export function unionMs(nodes, unit = 'microseconds') {
  const factor = { seconds: 1000, milliseconds: 1, microseconds: .001, nanoseconds: .000001 }[unit];
  if (!factor) throw new Error('Unsupported unit');
  const ranges = nodes.map(n => [n.start, n.end]).sort((a, b) => a[0] - b[0]);
  let end = -Infinity, total = 0;
  for (const [s, e] of ranges) { if (e < s) throw new Error('Negative interval'); if (e > end) { total += e - Math.max(s, end); end = e; } }
  return total * factor;
}

export function correlation(a, b) {
  if (!a.length || a.length !== b.length) return null;
  const am = stats(a).mean, bm = stats(b).mean;
  let xy = 0, xx = 0, yy = 0;
  for (let i = 0; i < a.length; i++) { const x = a[i] - am, y = b[i] - bm; xy += x * y; xx += x * x; yy += y * y; }
  return xx && yy ? xy / Math.sqrt(xx * yy) : null;
}

export function fluctuations(cpu, wait, log, options = {}) {
  validateTrend(cpu, wait); if (log) validateTrend(cpu, log);
  const { lag = 1, waitMs = 10, slowMs = 40, maxFrameMs = 100, maxLogMs = 1 } = options;
  if (!Number.isSafeInteger(lag) || lag < 0) throw new Error('lag must be a non-negative UI frame difference');
  for (const v of [waitMs, slowMs, maxFrameMs, maxLogMs]) if (!Number.isFinite(v) || v < 0) throw new Error('Invalid cohort threshold');
  const byFrame = new Map(cpu.frameIndex.map((f, i) => [f, i]));
  let missingLag = 0;
  const rows = [];
  for (const i of selectIndices(cpu, options)) {
    const frameMs = cpu.frameTime[i] / 1000, logMs = log ? log.CPUTime[i] / 1000 : null;
    if (frameMs >= maxFrameMs || log && logMs >= maxLogMs) continue;
    const previous = byFrame.get(cpu.frameIndex[i] - lag);
    if (previous === undefined) { missingLag++; continue; }
    rows.push({ frame: cpu.frameIndex[i], sourceFrame: cpu.frameIndex[previous], frameMs,
      waitMs: wait.CPUTime[previous] / 1000, logMs });
  }
  const slow = rows.filter(r => r.frameMs > slowMs);
  return { filters: { ...options, lag, waitMs, slowMs, maxFrameMs, maxLogMs, logFilterApplied: !!log },
    count: rows.length, missingLag, correlation: correlation(rows.map(r => r.frameMs), rows.map(r => r.waitMs)),
    slowCount: slow.length, slowWithWaitAboveThreshold: slow.filter(r => r.waitMs > waitMs).length,
    waitAboveThreshold: stats(rows.filter(r => r.waitMs > waitMs).map(r => r.frameMs)),
    waitZero: stats(rows.filter(r => r.waitMs === 0).map(r => r.frameMs)),
    warning: 'Association and filtered cohorts are not causal proof or measured optimization savings.', rows };
}
