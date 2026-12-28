"""Read-only evidence checks. A replay never launches Unity or validates today's checkout."""
import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

PREFIX = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z\|0x[0-9a-fA-F]+\|", re.M)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def native(parser, candidate, records, expected):
    require(parser.is_file() and parser.name=="parse_native_results.py", "need trusted parser")
    sys.path.insert(0, str(parser.resolve().parent))
    from parse_native_results import parse
    digest = sha(candidate.read_bytes())
    manifest = json.loads(candidate.read_text(encoding="utf-8-sig"))
    require(manifest.get("baseline") and manifest.get("files") and manifest.get("artifacts"), "incomplete candidate")
    require(expected and all(expected) and len(set(expected)) == len(expected), "invalid test list")
    seen, results = set(), []
    for record in records:
        info = json.loads(record.read_text(encoding="utf-8-sig"))
        require(info["candidate_sha256"] == digest, "candidate mismatch")
        require(info["editor"] in manifest["artifacts"], "editor outside manifest")
        require(info["expected"] and sorted(info["expected"]) == sorted(expected), "test plan mismatch")
        require(type(info["pid"]) is int and info["pid"] > 0 and type(info["exit_code"]) is int, "invalid PID or exit")
        log = record.parent / "console.log"
        require(Path(info["evidence"]).resolve() == log.resolve(), "raw log path mismatch")
        raw = log.read_bytes()
        require(sha(raw) == info["log_sha256"], "raw log hash changed")
        require(not seen.intersection([sha(raw), info["pid"]]), "reused run or PID, inspect separately")
        seen.update([sha(raw), info["pid"]])
        text, n = PREFIX.subn("", raw.decode("utf-8-sig"))
        cmd = info["command"]
        require(cmd[:3] == [info["editor"],"-runNativeTests",info["suite"]] and
                cmd[-2:] == ["-executioncount",str(info["repeat"])], "test command mismatch")
        if info["status"] == "INCONCLUSIVE":
            require(n and info["issues"] and set(info["issues"]) <= {
                "empty or unexpected execution count", "incomplete run", "required cases missing"
            }, "unresolved runner issue or candidate recheck failure")
        else:
            require(not info["issues"], "runner issues present")
        require(all("##utp:" not in line or line.strip().startswith("##utp:") for line in text.splitlines()),
                "unknown event prefix")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "normalized.log"
            path.write_text(text, encoding="utf-8")
            result = parse(path, info["exit_code"], info["suite"], info["repeat"], expected, info["pid"])
        require(result["status"] == "PASS" and set(result["counts"]) == set(expected),
                f"{record.parent.name}: {result}")
        require(info["status"] in ("PASS", "INCONCLUSIVE") and info["failed"] == 0, "runner reported failure")
        results.append(dict(pid=info["pid"], passed=result["passed"], prefix_lines=n, original=info["status"]))
    return dict(candidate=digest, runs=results)


def nunit(path, exit_code, expected):
    require(exit_code == 0, "nonzero process exit")
    root = ET.parse(path).getroot()
    cases = list(root.iter("test-case"))
    require(root.tag == "test-run" and root.get("result") == "Passed", "NUnit run did not pass")
    require(len(cases) > 0 and int(root.attrib["total"]) == int(root.attrib["passed"]) == len(cases),
            "zero or incomplete test set")
    for key in ("failed", "skipped", "inconclusive"):
        require(int(root.attrib[key]) == 0, key)
    require(all(x.get("result") == "Passed" for x in cases + list(root.iter("test-suite"))), "nonpassing case/suite")
    names = [x.attrib["fullname"] for x in cases]
    require(all(names) and all(expected) and len(set(expected))==len(expected) and set(expected) <= set(names), "required case absent")
    return dict(passed=len(cases), required=expected)


def preview(first, second, after):
    require(not first.samefile(second), "duplicate directory")
    shots = {"128","256","512","1024","reloaded"}
    required = shots | {x+"-first" for x in shots} | {"rotated","second","static"}
    configs, times, hashes = [], set(), []
    for folder in (first, second):
        lines = (folder/"run.log").read_text(encoding="utf-8-sig").splitlines()
        match = re.fullmatch(r"\S+ start=(\S+) (editor=.*)", lines[0])
        require(match and " VT=True " in lines[0], "missing VT context")
        configs.append(match[2])
        times.add(match[1])
        require(lines[-1].endswith(" END PASS") and sum(" END " in x for x in lines)==1, "missing or repeated end")
        require(lines[-3].endswith(" switches=100 withProxy=98 skipped=0") and
                lines[-2].endswith(" switch-100 tracked=0 live=0"), "coverage or cleanup mismatch")
        for stage, size in (("1024-first","128x128"),("1024","1024x1024")):
            for prop in ("BaseMap","MaskMap","NormalMap"):
                hits = [x for x in lines if x.split()[1:2]==[stage] and "/_"+prop+" " in x]
                require(len(hits)==1 and f" GPU={size} " in hits[0], f"unexpected {stage}/{prop}")
        images = {}
        for name in required:
            data = (folder/(name+".png")).read_bytes()
            require(data.startswith(b"\x89PNG\r\n\x1a\n") and len(data)>32, "invalid PNG")
            images[name] = sha(data)
        require(images["1024"] != images["1024-first"], "unchanged preview")
        hashes.append(images)
    require(len(times)==2 and configs[0]==configs[1] and hashes[0]==hashes[1], "run identity/config/image mismatch")
    tail = json.loads(after.read_text(encoding="utf-8-sig"))
    state = tail["data"]["result"].splitlines()
    require(tail["success"] is True and "preview textures alive=0" in state and
            any(s.endswith("Init.unity dirty=False") for s in state), "post-state unverified")
    return dict(matched_png=len(required), switches_per_run=100, gpu=["128x128","1024x1024"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode",required=True)
    n = sub.add_parser("native")
    n.add_argument("parser",type=Path,help="trusted unity-engine-test/scripts/parse_native_results.py")
    n.add_argument("candidate",type=Path)
    n.add_argument("records",type=Path,nargs="+")
    x = sub.add_parser("nunit")
    x.add_argument("path",type=Path)
    x.add_argument("--exit-code",required=True,type=int)
    for p in (n,x):
        p.add_argument("--expect",dest="expected",required=True,action="append")
    p = sub.add_parser("preview877525")
    for name in ("first","second","after"):
        p.add_argument(name,type=Path)
    args = vars(cli.parse_args())
    mode = args.pop("mode")
    try:
        result = {"native":native,"nunit":nunit,"preview877525":preview}[mode](**args)
        print(json.dumps(dict(status="REPLAY_OK",mode=mode,**result),ensure_ascii=False))
    except (OSError,ValueError,KeyError,TypeError,IndexError,ImportError,ET.ParseError) as e:
        print(json.dumps(dict(status="HOLD", reason=str(e)),ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
