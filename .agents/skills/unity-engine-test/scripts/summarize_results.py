"""Check test coverage for one frozen candidate. Review and approval remain separate."""
import argparse
import json
from pathlib import Path

from parse_native_results import parse
from verify_candidate import digest, verify


def summarize(plan, reports, candidate):
    if candidate != plan["candidate_sha256"]:
        raise ValueError("Plan and candidate differ")
    required = plan["required"]
    optional = plan.get("optional", [])
    if not isinstance(required, list) or not required or not isinstance(optional, list):
        raise ValueError("Plan needs a nonempty list of required cases")
    cases = required + optional
    if any(not isinstance(c, str) or not c.strip() for c in cases) or len(set(cases)) != len(cases):
        raise ValueError("Case IDs must be distinct and nonempty")
    results = dict.fromkeys(cases, "NOT_RUN")
    seen = set()
    for report in reports:
        case = report["case"]
        if case not in results or case in seen:
            raise ValueError(f"Duplicate or unplanned case: {case}")
        seen.add(case)
        status = report["status"]
        if status not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN", "INCONCLUSIVE"}:
            raise ValueError(f"Unknown status: {status}")
        if report["candidate_sha256"] != candidate:
            raise ValueError(f"Wrong candidate for {case}")
        if status == "PASS":
            evidence = Path(report["evidence"])
            if not evidence.is_absolute() or not evidence.is_file() or not evidence.stat().st_size:
                raise ValueError(f"Missing evidence for {case}")
            if "log_sha256" in report:
                if digest(evidence) != report["log_sha256"] or not report["expected"]:
                    raise ValueError(f"Changed or incomplete native evidence for {case}")
                replay = parse(evidence, report["exit_code"], report["suite"], report["repeat"],
                               report["expected"], report["pid"])
                if replay["status"] != "PASS" or replay["counts"] != report["counts"]:
                    raise ValueError(f"Cannot reproduce native result for {case}")
        results[case] = status
    return {"candidate_sha256": candidate, "cases": results,
            "required_pass": all(results[c] == "PASS" for c in required),
            "uncovered_optional": [c for c in optional if results[c] != "PASS"]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "manifest", "plan"):
        cli.add_argument(name, type=Path)
    cli.add_argument("reports", type=Path, nargs="*")
    args = cli.parse_args()
    candidate_id, _ = verify(args.root, args.manifest)
    result = summarize(json.loads(args.plan.read_bytes()),
                       [json.loads(path.read_bytes()) for path in args.reports], candidate_id)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result["required_pass"] else 1)
