import argparse, av, ctypes, json, os, time, traceback
from pathlib import Path
from fractions import Fraction

p = argparse.ArgumentParser()
p.add_argument('--out-dir', required=True)
p.add_argument('--segment-seconds', type=float, default=60)
p.add_argument('--seconds', type=float, default=0, help='Total duration; 0 means until STOP')
p.add_argument('--output-index', type=int, default=0)
p.add_argument('--fps', type=int, default=120)
p.add_argument('--synthetic', action='store_true', help='Offline test pattern, CPU encoder; no desktop capture')
a = p.parse_args()
if a.segment_seconds <= 0 or a.seconds < 0 or a.fps <= 0 or a.output_index < 0:
    p.error('Durations/fps must be positive (total seconds may be zero), display index nonnegative')
root = Path(a.out_dir)
root.mkdir(parents=True, exist_ok=True)
if (root/'STOP').exists() or list(root.glob('segment-*')) or (root/'status.json').exists():
    p.error('Use a fresh output directory, without old segments, status or STOP')
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
freq = ctypes.c_longlong()
kernel32.QueryPerformanceFrequency(ctypes.byref(freq))
def qpc():
    value = ctypes.c_longlong()
    kernel32.QueryPerformanceCounter(ctypes.byref(value))
    return value.value
def save_json(path, obj):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2), encoding='utf-8')
    tmp.replace(path)

source = (f'testsrc2=size=320x180:rate={a.fps}' if a.synthetic else
          f'ddagrab=output_idx={a.output_index}:framerate={a.fps}:draw_mouse=0:dup_frames=0,hwdownload,format=bgra')
capture = av.open(source, format='lavfi')
video = log = None
segment = total = 0
n = 0
capture_start = time.perf_counter()
synthetic_first = None
previous_source = None
status = {'pid': os.getpid(), 'capture': 'Synthetic test pattern' if a.synthetic else 'DXGI Desktop Duplication via FFmpeg ddagrab',
          'source': source, 'segment_seconds': a.segment_seconds,
          'stop_file': str(root / 'STOP'), 'started_utc_ns': time.time_ns()}
def close_segment():
    global video, log
    if video is None:
        return
    for packet in stream.encode():
        video.mux(packet)
    video.close()
    video = None
    log.close()
    log = None
    meta.update(frames=n, source_duration_seconds=(last_source-first_source)/1e6,
                elapsed_seconds=time.perf_counter()-start, complete=True,
                max_source_gap_ms=max_gap, gaps_over_33ms=gap_count,
                utc_end_ns=time.time_ns())
    save_json(out.with_suffix('.meta.json'), meta)
    print('SEGMENT_COMPLETE', segment, n, str(out), flush=True)

try:
    for frame in capture.decode(video=0):
        source_us = round(float(frame.pts * frame.time_base) * 1e6)
        if a.synthetic:
            if synthetic_first is None:
                synthetic_first = source_us
            time.sleep(max(0, capture_start+(source_us-synthetic_first)/1e6-time.perf_counter()))
        acquired_qpc = qpc()
        acquired_utc = time.time_ns()
        now = time.perf_counter()
        if (root / 'STOP').exists() or (a.seconds and now-capture_start >= a.seconds):
            break
        if video is not None and now-start >= a.segment_seconds:
            close_segment()
        if video is None:
            segment += 1
            out = root / f'segment-{segment:05d}.mp4'
            if out.exists():
                raise FileExistsError(out)
            video = av.open(str(out), 'w')
            stream = video.add_stream('libx264' if a.synthetic else 'h264_nvenc', rate=a.fps)
            stream.width, stream.height = frame.width, frame.height
            stream.pix_fmt = 'yuv420p'
            stream.bit_rate = 35000000
            stream.options = ({'preset':'ultrafast','bf':'0'} if a.synthetic else
                              {'preset':'p1','tune':'ull','bf':'0','rc':'constqp','qp':'18'})
            stream.time_base = stream.codec_context.time_base = Fraction(1,1000000)
            log = out.with_suffix('.frames.jsonl').open('w', encoding='utf-8')
            n = max_gap = gap_count = 0
            start = now
            first_source = last_source = source_us
            meta = dict(capture=status['capture'], source=source, width=frame.width,
                        height=frame.height, poll_rate=a.fps, duplicates_enabled=False,
                        utc_start_ns=acquired_utc, qpc_anchor=acquired_qpc,
                        qpc_frequency=freq.value, requested_seconds=a.segment_seconds,
                        previous_segment_gap_ms=None if previous_source is None else (source_us-previous_source)/1000,
                        timestamp_note='Source timestamps preserved; no exact game frame IDs.', complete=False)
            save_json(out.with_suffix('.meta.json'), meta)
            frame.to_image().save(out.with_suffix('.first.jpg'))
            print('SEGMENT_STARTED', segment, time.strftime('%H:%M:%S'), str(out), flush=True)
            heartbeat = 0
        gap = 0 if previous_source is None else (source_us-previous_source)/1000
        max_gap = max(max_gap, gap)
        gap_count += int(gap > 33.34)
        previous_source = last_source = source_us
        log.write(json.dumps({'i':n, 'global_i':total, 'utc_ns':acquired_utc, 'qpc':acquired_qpc,
                              'source_us':source_us, 'relative_s':(source_us-first_source)/1e6})+'\n')
        frame = frame.reformat(format='yuv420p')
        frame.pts, frame.time_base = source_us-first_source, Fraction(1,1000000)
        for packet in stream.encode(frame):
            video.mux(packet)
        n += 1
        total += 1
        if now-heartbeat >= 2:
            log.flush()
            status.update(state='recording', current_segment=segment, current_file=str(out),
                          total_frames=total, segment_frames=n, heartbeat_utc_ns=time.time_ns())
            save_json(root/'status.json', status)
            heartbeat = now
    status['state'] = 'stopped'
except BaseException:
    status.update(state='error', error=traceback.format_exc())
    raise
finally:
    try:
        close_segment()
    except BaseException:
        status.update(state='error', error=traceback.format_exc())
        raise
    finally:
        capture.close()
        status.update(total_frames=total, segment_frames=n, ended_utc_ns=time.time_ns())
        save_json(root/'status.json', status)
