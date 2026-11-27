"""Launch without inheriting the calling shell's pipes (Windows only)."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument('--out-dir',required=True)
p.add_argument('--segment-seconds',default='60')
p.add_argument('--seconds',default='0')
p.add_argument('--output-index',default='0')
p.add_argument('--synthetic',action='store_true')
a=p.parse_args()
if sys.platform!='win32':p.error('Windows is required')
root=Path(a.out_dir).resolve()
command=[sys.executable,'-u',str(Path(__file__).with_name('record-dxgi-continuous.py')),
         '--out-dir',str(root),'--segment-seconds',a.segment_seconds,'--seconds',a.seconds,
         '--output-index',a.output_index]
if a.synthetic:command.append('--synthetic')
with (root/'record.log').open('xb') as stdout, (root/'error.log').open('xb') as stderr:
    child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,
        close_fds=True,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
print(json.dumps({'pid':child.pid}))
