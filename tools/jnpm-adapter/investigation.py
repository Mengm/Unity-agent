"""Bounded read-only investigation policy. The host, not SQLite, observes Agent completion."""

CATEGORIES = {
    "fix_recommended", "existing_fix", "possible_duplicate", "needs_reproduction",
    "missing_evidence", "unresolved", "out_of_scope",
}
MAX_ROUNDS = 4
MAX_REVIEWS = 2
SOFT_SECONDS = 1800


def text(value):
    return isinstance(value, str) and bool(value.strip())


def validate(event, action):
    if event.get("action") != action or event.get("children_complete") is not True:
        raise ValueError("wrong action or unfinished agents")
    common = {"issue", "batch", "key", "turn", "action", "children_complete"}
    fields = {"verdict", "notes"} if action == "review" else {
        "version", "hypothesis", "conclusion", "next_steps", "evidence", "contradictions",
        "gaps", "root_cause", "classification", "follow_up", "review_required",
    }
    if set(event) != common | fields:
        raise ValueError(f"unexpected or missing fields for {action}: {sorted(set(event) ^ (common | fields))}")
    if action == "review":
        if event.get("verdict") not in ("accept", "revise") or not text(event.get("notes")):
            raise ValueError("review requires verdict and notes")
        return
    for field in ("version", "hypothesis", "conclusion", "next_steps"):
        if not text(event.get(field)):
            raise ValueError(f"missing {field}")
    for field in ("evidence", "contradictions", "gaps"):
        if not isinstance(event.get(field), list) or not all(map(text, event[field])):
            raise ValueError(f"expected list of nonempty strings: {field}")
    if type(event.get("review_required")) is not bool:
        raise ValueError("review_required must be boolean")
    if "follow_up" not in event or (event["follow_up"] is not None and not text(event["follow_up"])):
        raise ValueError("follow_up must be an actionable check or null")
    root = event.get("root_cause")
    kind = event.get("classification")
    if root not in ("confirmed", "unconfirmed", "not_applicable") or kind not in CATEGORIES:
        raise ValueError("invalid root_cause or classification")
    if kind == "fix_recommended" and root != "confirmed":
        raise ValueError("fix_recommended requires a confirmed cause")
    if root == "confirmed" and (not event["evidence"] or event["contradictions"] or
                                event["follow_up"] or kind not in ("fix_recommended", "existing_fix")):
        raise ValueError("confirmed cause needs evidence and no unresolved contradiction or follow-up")
    if root == "unconfirmed" and not event["gaps"]:
        raise ValueError("unconfirmed cause needs explicit gaps")
    if not event["evidence"] and kind not in ("missing_evidence", "out_of_scope", "unresolved"):
        raise ValueError("classification needs evidence")


def decide(events, elapsed):
    """Return (next action, stop reason). Each investigation is a cumulative snapshot."""
    rounds = [e for e in events if e["action"] == "investigate"]
    reviews = [e for e in events if e["action"] == "review"]
    last = events[-1]
    if last.get("verdict") == "accept":
        return "done", "reviewed"
    seen = set()
    stale = 0
    for item in rounds:
        refs = {s.strip() for s in item["evidence"]}
        stale = 0 if refs - seen else stale + 1
        seen.update(refs)
    budget = None
    if elapsed >= SOFT_SECONDS:
        budget = "time_limit"
    elif len(rounds) >= MAX_ROUNDS:
        budget = "round_limit"
    elif stale >= 2:
        budget = "no_progress"
    if last.get("verdict") == "revise" or last.get("follow_up"):
        if len(reviews) >= MAX_REVIEWS:
            budget = "review_limit"
        return ("done", budget) if budget else ("investigate", None)
    if reviews or any(r["review_required"] or r["contradictions"] or
                      r["root_cause"] == "confirmed" for r in rounds):
        if elapsed >= SOFT_SECONDS:
            return "done", "time_limit"
        return "review", None
    return "done", "reported"


def result(events, reason):
    rounds = [e for e in events if e["action"] == "investigate"]
    reviews = [e for e in events if e["action"] == "review"]
    last = rounds[-1]
    report = {k: last[k] for k in ("version", "conclusion", "hypothesis", "evidence", "gaps",
                                  "contradictions", "next_steps", "root_cause", "classification")}
    report.update(rounds=len(rounds), reviews=reviews, stop_reason=reason)
    if reason not in ("reviewed", "reported"):
        report.update(root_cause="unconfirmed", classification="unresolved",
                      conclusion=f"调查未收敛（{reason}），上一轮判断未验收。")
        report["gaps"] = last["gaps"] + [last["follow_up"] or events[-1].get("notes") or "未完成必要复核"]
    return report
