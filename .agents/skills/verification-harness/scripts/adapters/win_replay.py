"""Rebuild a local isolated #868635 Win32 pump test; never check out into the source repository."""
from pathlib import Path
import hashlib,json,shutil,subprocess,re,os
src="PlatformDependent/WinPlayer/WinMain.cpp"
repo=Path("jnunity").resolve()
base="7d09fd64b586188816f653cb22c6240da4c4091c"
fix="9378a32587e37e7a7427b6fc46a932aee67773f0"
def git(*args):
    return subprocess.check_output(["git","-C",str(repo),*args])
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def build(d):
    root=d.parent
    (root/"compile.bat").write_text('@echo off\ncall "%ProgramFiles%\\Microsoft Visual Studio\\2022\\Community\\Common7\\Tools\\VsDevCmd.bat" -arch=x64 -no_logo\nif errorlevel 1 exit /b 2\ncl.exe /nologo /EHsc /utf-8 /O2 /I"%T3_REPLAY_ENGINE%" harness.cpp /Fe:pump.exe user32.lib winmm.lib\nexit /b %errorlevel%\n', encoding="ascii")
    s=(d/"WinMain.cpp").read_text(encoding="utf-8-sig")
    sections=[]
    state=re.search(r"(?ms)^static bool s_InPlayerTick.*?^static HWND s_PendingCloseWindow = nullptr;",s)
    if state:
        sections.append(state[0])
    for name in "DoQuit ClosePlayerWindowNow DrainPendingClose RunPlayerTick PerformMainLoopBody PerformMainLoop TitleBarTimerUpdateCallback InitializeMainLoopTiming MainMessageLoop".split():
        h=re.search(r"(?ms)^(?:static )?(?:bool|int|void)(?: CALLBACK)? "+name+r"\([^\r\n]*\)\n\{.*?^\}",s)
        if h:
            sections.append(h[0])
    cases=re.search(r"(?ms)^        case WM_CLOSE:.*?(?=^        case WM_NCMBUTTONDOWN:)",s)[0]
    (d/"cases.inl").write_text(cases.replace("case WM_DESTROY:", "case WM_DESTROY: ++destroys;"),encoding="utf-8")
    (d/"functions.inl").write_text("\n".join(sections),encoding="utf-8")
    shutil.copyfile(root/"harness.cpp",d/"harness.cpp")
    with (d/"compiler.log").open("wb") as f:
        subprocess.run(["cmd.exe","/d","/c",str(root/"compile.bat")],cwd=d,stdout=f,stderr=subprocess.STDOUT,
                       timeout=120,check=True,env=dict(os.environ,T3_REPLAY_ENGINE=str(repo)),creationflags=subprocess.CREATE_NO_WINDOW)
def run(d,modes):
    rows=[]
    for mode in modes:
        p=subprocess.run([str(d/"pump.exe"),str(mode)],cwd=d,capture_output=True,encoding="utf8",timeout=10)
        row={"mode":mode,"line":p.stdout.strip(),"exit":p.returncode}
        rows.append(row)

    return dict(cases=rows,source=sha(d/"WinMain.cpp"),fixture=sha(d/"harness.cpp"),exe=sha(d/"pump.exe"))
def reproduce_and_repair(root):
    a=root/"A"
    b=root/"B"
    a.mkdir(exist_ok=True)
    b.mkdir(exist_ok=True)
    shutil.copyfile(os.environ["T3_WIN_REPLAY_FIXTURE"],root/"harness.cpp")
    (a/"WinMain.cpp").write_bytes(git("show",base+":"+src))
    patch=root/"repair.patch"
    patch.write_bytes(git("diff","--binary",base,fix,"--",src))
    expected={"harness.cpp":"b5968fe48cc1ed206d283b6b7109567ad143e6976cbc784ef37b71b5e6473ab9",
              "repair.patch":"8309d1f83e222fbeFbc429a697270dcd7eab9c93f0650c00f7585b996a5c8d94",
              "A/WinMain.cpp":"54532f009c9811f65b72b6778b86daa34924262179bb6cca3d045053449992be",
              str(repo/"Runtime/Utilities/RecursionLimit.h"):"da117aa2a1071122084dffaabf7d1b36220d65e571b832ba3cc606c0d034e7ad"}
    for name,hash_value in expected.items():
        if sha(root/name)!=hash_value.lower():
            raise ValueError("replay input differs from recorded source: "+name)
    build(a)
    red=run(a,[7])
    (root/"before.json").write_text(json.dumps(red,indent=2))
    if not (red["cases"][0]["exit"]==1 and "unsafe=1" in red["cases"][0]["line"]):
        raise ValueError("expected a specific reentrant cleanup failure, not applying patch")
    shutil.copyfile(a/"WinMain.cpp",b/"WinMain.cpp")
    for flags in [["--check"],[]]:
        subprocess.run(["git","-c","core.autocrlf=false","apply","-p3",*flags,str(patch)],cwd=b,check=True)
    if (b/"WinMain.cpp").read_bytes()!=git("show",fix+":"+src):
        raise ValueError("repaired source differs from original fix")
    build(b)
    green=run(b,range(19))
    green["patch"]=sha(patch)
    (root/"after.json").write_text(json.dumps(green,indent=2))

    if any(c["exit"]!=0 for c in green["cases"]):
        raise ValueError("regression")
