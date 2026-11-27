"""Single-file variant of the original DXGI/QPC recorder."""
import argparse, av, ctypes, json, time
from fractions import Fraction
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument('--seconds',type=float,default=60)
p.add_argument('--output',required=True)
p.add_argument('--output-index',type=int,default=0)
p.add_argument('--fps',type=int,default=120)
p.add_argument('--synthetic',action='store_true',help='Offline test pattern; no desktop capture')
a=p.parse_args()
if a.seconds<=0 or a.fps<=0 or a.output_index<0:
    p.error('seconds/fps must be positive and display index nonnegative')
out=Path(a.output)
out.parent.mkdir(parents=True,exist_ok=True)
if out.exists() or out.with_suffix('.stop').exists():
    p.error('Use a fresh output path without an existing video or stop marker')
kernel32=ctypes.WinDLL('kernel32',use_last_error=True)
freq=ctypes.c_longlong();kernel32.QueryPerformanceFrequency(ctypes.byref(freq))
def qpc():
    value=ctypes.c_longlong();kernel32.QueryPerformanceCounter(ctypes.byref(value));return value.value
source=(f'testsrc2=size=320x180:rate={a.fps}' if a.synthetic else
        f'ddagrab=output_idx={a.output_index}:framerate={a.fps}:draw_mouse=0:dup_frames=0,hwdownload,format=bgra')
inp=av.open(source,format='lavfi')
video=av.open(str(out),'w')
stream=video.add_stream('libx264' if a.synthetic else 'h264_nvenc',rate=a.fps)
stream.width=inp.streams.video[0].width;stream.height=inp.streams.video[0].height
stream.pix_fmt='yuv420p';stream.bit_rate=35000000
stream.options=({'preset':'ultrafast','bf':'0'} if a.synthetic else
                {'preset':'p1','tune':'ull','bf':'0','rc':'constqp','qp':'18'})
stream.time_base=stream.codec_context.time_base=Fraction(1,1000000)
n=0;pts0=None;previous=None;gaps=[];start=time.perf_counter();now=start;source_us=0
meta={'capture':'Synthetic test pattern' if a.synthetic else 'DXGI Desktop Duplication via FFmpeg ddagrab',
      'source':source,'width':stream.width,'height':stream.height,'poll_rate':a.fps,
      'duplicates_enabled':False,'qpc_frequency':freq.value,'requested_seconds':a.seconds,
      'timestamp_note':'Source timestamps preserved; no exact game frame IDs.','complete':False}
try:
    with out.with_suffix('.frames.jsonl').open('w',encoding='utf-8') as log:
        for frame in inp.decode(video=0):
            source_us=round(float(frame.pts*frame.time_base)*1e6)
            if pts0 is None:
                pts0=source_us;start=time.perf_counter()
                meta.update(utc_start_ns=time.time_ns(),qpc_anchor=qpc())
                frame.to_image().save(out.with_suffix('.first.jpg'))
                out.with_suffix('.meta.json').write_text(json.dumps(meta,indent=2))
                print('RECORDING_STARTED',str(out),flush=True)
            if a.synthetic:
                time.sleep(max(0,start+(source_us-pts0)/1e6-time.perf_counter()))
            now=time.perf_counter()
            if previous is not None:gaps.append((source_us-previous)/1000)
            previous=source_us
            log.write(json.dumps({'i':n,'utc_ns':time.time_ns(),'qpc':qpc(),'source_us':source_us,'relative_s':(source_us-pts0)/1e6})+'\n')
            frame=frame.reformat(format='yuv420p');frame.pts=source_us-pts0;frame.time_base=Fraction(1,1000000)
            for packet in stream.encode(frame):video.mux(packet)
            n+=1
            if now-start>=a.seconds or out.with_suffix('.stop').exists():break
finally:
    for packet in stream.encode():video.mux(packet)
    video.close();inp.close()
meta.update(frames=n,elapsed_seconds=now-start,source_duration_seconds=(source_us-pts0)/1e6 if pts0 is not None else 0,
            average_source_gap_ms=sum(gaps)/len(gaps) if gaps else 0,max_source_gap_ms=max(gaps,default=0),
            gaps_over_33ms=sum(x>33.34 for x in gaps),complete=True)
out.with_suffix('.meta.json').write_text(json.dumps(meta,indent=2))
print('RECORDING_FINISHED',json.dumps(meta),flush=True)
