"""Check T3 QA route captures against originals. Needs Pillow and numpy."""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from io import BytesIO
from PIL import Image
import numpy as np


def need(value,reason):
    if not value:
        raise ValueError(reason)


def read(folder, scene, total):
    env=json.loads((folder/"run_environment.json").read_text(encoding="utf-8-sig"))
    root=folder/"scene_artifacts"
    files={p.name for p in root.glob("*.png")}
    points,nav,shapes,seen={},[],{},set()
    with (folder/"pixels.csv").open(encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            name=row["file"]
            need(name in files and name not in seen,"duplicate or unlisted PNG")
            seen.add(name)
            m=re.fullmatch(r"(\d+)_(\d+)_LOCAL_(-?\d+_-?\d+_-?\d+)_WORLD_-?\d+_-?\d+_-?\d+(_nav_failed)?\.png",name)
            pt=int(row["pt"])
            need(m and m[1]==scene and int(m[2])==pt and 1<=pt<=total,"route mismatch")
            need(str(bool(m[4]))==row["nav"],"navigation label mismatch")
            data=(root/name).read_bytes()
            need(hashlib.sha256(data).hexdigest()==row["sha"].lower(),"PNG hash mismatch")
            if m[4]:
                nav.append(pt)
                continue
            need(pt not in points,"duplicate ordinary point")
            with Image.open(BytesIO(data)) as im:
                need(im.size==(int(row["width"]),int(row["height"])),"wrong size")
                shapes[pt]=(m[3],im.size)
                rgb=np.asarray(im.convert("RGB"))
                fraction=float(np.mean((rgb[:,:,0]>=230)&(rgb[:,:,1]>=230)&(rgb[:,:,2]>=230)))
                need(abs(fraction-float(row["white"]))<0.000002,"pixel count inconsistent")
                points[pt]=fraction
    need(files==seen and points,"missing index or no ordinary frames")
    return env,points,shapes,dict(engine=env["engine_version"],ordinary=len(points),
         near_white=sum(x>=.9 for x in points.values()),navigation_failures=nav,
         missing=sorted(set(range(1,total+1))-points.keys()))


def compare(a,b,scene,total):
    x,p,s,before=read(a,scene,total)
    y,q,t,after=read(b,scene,total)
    need(x["test_time"]!=y["test_time"] and not a.samefile(b),"same run")
    for k in ("p4_version","package_version","quality_level","graphics_device_type","graphics_device_name","preview"):
        need(x[k]==y[k],k+" mismatch")
    common=p.keys() & q.keys()
    need(common and all(s[i]==t[i] for i in common),"no shared points or route/resolution changed")
    risk=any(v["missing"] or v["navigation_failures"] for v in (before,after)) or after["near_white"]
    return dict(status="CHECK" if risk else "SCREEN_CLEAR",before=before,after=after,
                paired=len(common),paired_white=[sum(u[i]>=.9 for i in common) for u in (p,q)],
                first_point=[round(u[1],5) if 1 in u else None for u in (p,q)])


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before",type=Path)
    cli.add_argument("after",type=Path)
    cli.add_argument("--scene",required=True)
    cli.add_argument("--total",type=int,required=True)
    args=cli.parse_args()
    try:
        result=compare(args.before,args.after,args.scene,args.total)
        print(json.dumps(result,ensure_ascii=False))
        sys.exit(int(result["status"]=="CHECK"))
    except (OSError,KeyError,TypeError,ValueError) as e:
        print(json.dumps(dict(status="INVALID",reason=str(e)),ensure_ascii=False))
        sys.exit(2)
