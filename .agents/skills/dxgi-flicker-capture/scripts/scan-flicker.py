import av, numpy as np, json, argparse, heapq
from pathlib import Path
from collections import deque
from PIL import Image,ImageDraw
p=argparse.ArgumentParser();p.add_argument('video');p.add_argument('--out');a=p.parse_args();path=Path(a.video);out=Path(a.out) if a.out else path.parent/(path.stem+'-analysis');out.mkdir(exist_ok=True,parents=True)
q=deque(maxlen=3);rows=[];heap=[];overview=[];next_t=0
i=-1;t=0
with av.open(str(path)) as c:
 c.streams.video[0].thread_type='AUTO'
 for i,f in enumerate(c.decode(video=0)):
  rgb=f.reformat(width=640,height=360,format='rgb24').to_ndarray();t=float(f.time);gray=rgb.astype(np.float32).mean(2)
  if t>=next_t:overview.append((i,t,rgb));next_t+=5
  q.append((i,t,rgb,gray))
  if len(q)<3:continue
  prev,cur,nxt=q;before=np.abs(cur[3]-prev[3]);after=np.abs(cur[3]-nxt[3]);neighbors=np.abs(prev[3]-nxt[3]);residual=np.abs(cur[3]-(prev[3]+nxt[3])*.5)
  sl=(slice(55,335),slice(20,620));mae=float(before[sl].mean());back=float(neighbors[sl].mean());pulse=float(residual[sl].mean());score=pulse/(1+back/5)
  r={'index':cur[0],'t':cur[1],'mae_before':mae,'mae_after':float(after[sl].mean()),'neighbors_mae':back,'pulse':pulse,'score':score,'fraction_gt20':float((before[sl]>20).mean())};rows.append(r)
  r['triplet_times']=[x[1] for x in q]
  rank=max(score,mae*.4);item=(rank,cur[0],r,tuple(x[2].copy() for x in q))
  if len(heap)<100:heapq.heappush(heap,item)
  elif rank>heap[0][0]:heapq.heapreplace(heap,item)
decoded_count=i+1
end_time=t
chosen=[]
for item in sorted(heap,reverse=True):
 if any(abs(item[2]['t']-v[2]['t'])<.25 for v in chosen):continue
 chosen.append(item)
 if len(chosen)>=12:break
(out/'metrics.json').write_text(json.dumps(rows));(out/'top.json').write_text(json.dumps([x[2] for x in chosen],indent=2))
sheet=Image.new('RGB',(1280,385*max(1,(len(overview)+1)//2)),'#151515');d=ImageDraw.Draw(sheet)
for k,(i,t,rgb) in enumerate(overview):
 x=(k%2)*640;y=(k//2)*385;sheet.paste(Image.fromarray(rgb),(x,y+25));d.text((x+5,y+5),f'{i} | {t:.6f}s',fill='white')
sheet.save(out/'overview.jpg')
for page in range((len(chosen)+3)//4):
 sheet=Image.new('RGB',(1920,390*min(4,len(chosen)-page*4)),'#151515');d=ImageDraw.Draw(sheet)
 for k,item in enumerate(chosen[page*4:page*4+4]):
  _,idx,r,triplet=item
  for j,rgb in enumerate(triplet):
   x=j*640;y=k*390;sheet.paste(Image.fromarray(rgb),(x,y+30));d.text((x+5,y+5),f'{idx+j-1} | {r["triplet_times"][j]:.6f}s | {("before","candidate","after")[j]} | score {r["score"]:.2f}',fill='white')
 sheet.save(out/f'candidates-{page}.jpg',quality=95)
print(json.dumps({'frames':decoded_count,'duration':end_time,'top':[x[2] for x in chosen]},indent=2))
