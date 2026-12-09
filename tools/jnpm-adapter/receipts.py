"""Reconcile a local handoff without prescribing the coordinator's workflow."""
import json

PREFIX = "orca_session_id:"
REQUESTS = {"handoff", "question", "dispatch"}


def single(rows, label):
    if len(rows) > 1:
        raise ValueError("ambiguous " + label)
    return rows[0] if rows else None


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate final field")
    return result


def report_payload(text):
    data = json.loads(text, object_pairs_hook=unique_object)
    if (not isinstance(data, dict) or data.get("children_complete") is not True
            or data.get("root_cause") not in ("confirmed", "unconfirmed", "not_applicable")
            or any(not isinstance(data.get(k), str) or not data[k].strip()
                   for k in ("conclusion", "evidence", "limitations", "next_steps"))):
        raise ValueError("invalid final report or unsettled tasks")
    return data


def reconcile(box, tag, prompt, chat, *, dedicated):
    # The single-use sender binds the original destination. Simulations reuse a
    # sender and must additionally scope requests by their synthetic subject.
    rows = sorted(box.messages(), key=lambda m: m["sequence"])
    root = single([m for m in rows if m["from_handle"] == box.sender
                   and m["type"] in REQUESTS and (dedicated or m["subject"] == tag)], "handoff")
    if not root:
        return "unknown", chat, None
    coord = root["to_handle"]
    if (root["type"] != "handoff" or root["subject"] != tag or root["body"] != prompt
            or not coord.startswith(PREFIX) or not coord[len(PREFIX):]
            or (chat and coord != PREFIX + chat)):
        raise ValueError("wrong original handoff or chat")
    chat = coord[len(PREFIX):]
    marker = "FINAL-" + tag
    final = single([m for m in rows if m["type"] == "status"
                    and m["from_handle"] == coord and m["to_handle"] == box.sender
                    and m.get("thread_id") == root["id"] and m["sequence"] > root["sequence"]
                    and m["body"].split(maxsplit=1)[:1] == [marker]], "final report")
    if not final:
        return "running", chat, None
    text = final["body"].strip()[len(marker):].strip()
    if not text:
        raise ValueError("empty final report")
    # A pre-upgrade, already-sent prompt cannot be changed or resent.
    legacy = dedicated and "以下两次派工严格串行" in prompt and "回执协议 v2" not in prompt
    payload = None if legacy else report_payload(text)

    # Follow outgoing work recursively, including reused chats and follow-ups.
    # No role, subject, count, order or intermediate response format is required.
    participants = {coord}
    chain = [root]
    for msg in rows:
        if msg["sequence"] <= root["sequence"] or msg["from_handle"] not in participants:
            continue
        if msg["type"] in REQUESTS:
            target = msg["to_handle"]
            if not target.startswith(PREFIX) or not target[len(PREFIX):]:
                raise ValueError("cannot verify non-chat participant")
            participants.add(target)
        elif msg["to_handle"] not in participants:
            continue
        if msg["sequence"] >= final["sequence"]:
            raise ValueError("activity after final report")
        chain.append(msg)
    if not all(box.ended(handle) for handle in sorted(participants)):
        return "reporting", chat, None
    # A chat can dispatch more work while its state is being read. Recheck
    # the inbox after all participants appear idle, before releasing the lane.
    latest = box.messages()
    if not any(m["id"] == root["id"] for m in latest):
        return "reporting", chat, None
    if any(m["sequence"] > final["sequence"]
           and (m["from_handle"] in participants
                or (m["from_handle"] == box.sender and (dedicated or m["subject"] == tag)))
           for m in latest):
        raise ValueError("new activity during final verification")
    chain.append(final)
    fields = ("id", "sequence", "created_at", "from_handle", "to_handle", "thread_id", "type")
    proof = dict(participants=sorted(participants),
                 messages=[{k: m.get(k) for k in fields} for m in chain],
                 report=final["body"].strip(), result_data=payload)
    return "done", chat, proof
