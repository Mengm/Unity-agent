"""Failure classification, diagnostic hints, and retry limits for both entry points."""
import subprocess

from selector import gate_diagnostics


def failure(k, item, dest, exc):
    text = str(exc)
    why = "environment" if isinstance(exc, (OSError, subprocess.SubprocessError)) or any(
        token in text for token in ("busy", "no Unity CLI", "wrong project", "process changed")) else (
        "coverage" if any(token in text for token in ("incomplete", "missing", "coverage", "partial")) else "failure")
    sig = f"{k}/{why}"
    item.update(state="replan" if item.get("symptom") == sig else "failed", symptom=sig)
    item.pop("files", None)
    next_action = {
        "environment": "repair environment, re-probe",
        "coverage": "repair collection, replay",
        "failure": "localize failure, fix, refresh and rerun",
    }[why]
    record = dict(state=item["state"], path=str(dest), error=text[:900], symptom=sig,
                  next="pivot" if item["state"] == "replan" else next_action)
    diagnostics = gate_diagnostics(k)
    if diagnostics:
        record["diagnostics"] = diagnostics
    return record


def record_attempt(h, ok, queue, jobs):
    if not ok:
        h["failures"] += 1
    elif set(queue) == set(jobs):
        h["failures"] = 0
    if h["cross"] and h["failures"] >= 3:
        h["stopped"] = True
