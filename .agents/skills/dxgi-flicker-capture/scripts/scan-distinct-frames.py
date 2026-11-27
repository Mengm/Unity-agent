import argparse,av,numpy as np,json,heapq
from collections import deque
from pathlib import Path
from PIL import Image,ImageDraw
p=argparse.ArgumentParser();p.add_argument('video');p.add_argument('--out',required=True);p.add_argument('--end',type=float,default=1e9);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=True,parents=True)
q=deque(maxlen=3);prevgray=None;heap=[];rows=[]
with av.open(a.video) as c:
 c.streams.video[0].thread_type='AUTO'
 for i,f in enumerate(c.decode(video=0)):
  t=float(f.time)
  if t>a.end:break
  rgb=f.reformat(width=640,height=360,format='rgb24').to_ndarray();gray=rgb.astype(np.float32).mean(2);sl=(slice(55,335),slice(20,620))
  if prevgray is not None and np.abs(gray[sl]-prevgray[sl]).mean()<.5:continue
  prevgray=gray;q.append((i,t,rgb,gray))
  if len(q)<3:continue
  b,n,e=q;ma=float(np.abs(n[3][sl]-b[3][sl]).mean());mb=float(np.abs(n[3][sl]-e[3][sl]).mean());ref=float(np.abs(b[3][sl]-e[3][sl]).mean());pulse=float(np.abs(n[3][sl]-(b[3][sl]+e[3][sl])*.5).mean());score=min(ma,mb)/(1+ref/5)
  row={'indices':[b[0],n[0],e[0]],'times':[b[1],n[1],e[1]],'before':ma,'after':mb,'neighbors':ref,'pulse':pulse,'score':score};rows.append(row)
  item=(score,n[0],row,tuple(x[2].copy() for x in q))
  if len(heap)<100:heapq.heappush(heap,item)
  elif score>heap[0][0]:heapq.heapreplace(heap,item)
selected=[]
for item in sorted(heap,reverse=True):
 if any(abs(item[2]['times'][1]-x[2]['times'][1])<.15 for x in selected):continue
 selected.append(item)
 if len(selected)==12:break
(out/'ranked.json').write_text(json.dumps([x[2] for x in selected],indent=2));(out/'metrics.json').write_text(json.dumps(rows))
for pg in range((len(selected)+3)//4):
 items=selected[pg*4:pg*4+4];sheet=Image.new('RGB',(1920,390*len(items)),'#111111');d=ImageDraw.Draw(sheet)
 for k,(_,idx,r,triplet) in enumerate(items):
  for j,im in enumerate(triplet):
   x=j*640;y=k*390;sheet.paste(Image.fromarray(im),(x,y+30));d.text((x+5,y+5),f'{r["indices"][j]} | {r["times"][j]:.6f}s | score {r["score"]:.2f}',fill='white')
 sheet.save(out/f'candidates-{pg}.jpg',quality=95)
print(json.dumps([x[2] for x in selected[:6]],indent=2))
