"""Export a short source-time interval without changing the original video."""
import argparse
import json
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image, ImageDraw

p = argparse.ArgumentParser()
p.add_argument('video')
p.add_argument('--start', type=float, required=True)
p.add_argument('--end', type=float, required=True)
p.add_argument('--slowdown', type=float, default=4)
p.add_argument('--out', required=True)
a = p.parse_args()
if a.start < 0 or a.end <= a.start or a.slowdown <= 0:
    p.error('Require 0 <= start < end and slowdown > 0')
root = Path(a.out)
root.mkdir(exist_ok=True, parents=True)
if any(root.iterdir()):
    p.error('Use an empty evidence directory')
frames_dir = root/'frames'
frames_dir.mkdir()
rows, thumbnails = [], []
destination = stream = None
try:
    with av.open(a.video) as source:
        source.streams.video[0].thread_type = 'AUTO'
        # Sequential decode keeps original frame indices exact even with VFR and sparse keyframes.
        for index, frame in enumerate(source.decode(video=0)):
            t = float(frame.time)
            if t < a.start:
                continue
            if t > a.end:
                break
            if destination is None:
                destination = av.open(str(root/'review.mp4'), 'w')
                stream = destination.add_stream('libx264', rate=30)
                stream.width = min(1280, frame.width)//2*2
                stream.height = max(2, round(frame.height*stream.width/frame.width)//2*2)
                stream.pix_fmt = 'yuv420p'
                stream.options = {'preset':'veryfast','crf':'18','bf':'0'}
                stream.time_base = stream.codec_context.time_base = Fraction(1,1000000)
                first_time = t
            filename = f'frame-{index:06d}-{t:.6f}s.png'
            original = frame.to_image()
            original.save(frames_dir/filename)
            thumb = original.copy()
            thumb.thumbnail((480,270))
            thumbnails.append(thumb)
            rows.append({'index':index, 'source_time_s':t, 'file':str(Path('frames')/filename)})
            encoded = frame.reformat(width=stream.width, height=stream.height, format='yuv420p')
            encoded.pts = round((t-first_time)*a.slowdown*1e6)
            encoded.time_base = Fraction(1,1000000)
            for packet in stream.encode(encoded):
                destination.mux(packet)
finally:
    if destination is not None:
        try:
            for packet in stream.encode():
                destination.mux(packet)
        finally:
            destination.close()
if not rows:
    raise SystemExit('No frames in the requested interval')
for page in range((len(rows)+11)//12):
    selected = rows[page*12:page*12+12]
    sheet = Image.new('RGB', (1440,300*((len(selected)+2)//3)), '#161616')
    draw = ImageDraw.Draw(sheet)
    for k,row in enumerate(selected):
        x,y=k%3*480,k//3*300
        sheet.paste(thumbnails[page*12+k],(x,y+30))
        draw.text((x+5,y+5),f'{row["index"]} | {row["source_time_s"]:.6f}s',fill='white')
    sheet.save(root/f'contact-{page:02d}.jpg',quality=95)
metadata = {'source':str(Path(a.video).resolve()), 'requested_start':a.start, 'requested_end':a.end,
            'slowdown':a.slowdown, 'frames':rows}
(root/'evidence.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
print(json.dumps({'output':str(root.resolve()),'frames':len(rows),'clip':'review.mp4'}))
