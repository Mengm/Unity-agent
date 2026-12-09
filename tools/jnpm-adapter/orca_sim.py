"""Real local Orca transport for two built-in, synthetic investigations only."""
import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

from adapter import Queue, Receipt, final_format, transaction
from receipts import PREFIX, reconcile, single

COORD = "Unity任务协调官"
CASES = {
    1: ("SIM-A", "半开区间 [2,8) 和 [5,11) 的并集，错误程序把长度直接相加得12。求正确总长度和原因。", 9),
    2: ("SIM-B", "每页10件共20件，错误程序用整除加1算出3页。求正确页数和原因。", 2),
}


def fixtures():
    return dict(assignee=90000001, revision=1, total=len(CASES), entities=[
        dict(id=i, project={"id": 5029}, type={"id": 19}, state={"id": 14},
             assignee={"id": 90000001}, priority=i, revertTimes=0) for i in CASES])


def subject(key, issue):
    if not re.fullmatch("[0-9a-f]{32}", key) or issue not in CASES:
        raise ValueError("invalid synthetic case")
    return f"{CASES[issue][0]}-{key}"


def instructions(key, issue):
    tag = subject(key, issue)
    return (f"隔离演练 {tag}。仅计算虚构算术题 {CASES[issue][1]}。"
            "自行决定协作方式，所有参与者只用题面，仅允许本机 Orca 消息。"
            "不访问项目、文件、网络或工单，不改代码，不外发。全部结束后回复原始 handoff，"
            "conclusion 只写答案的十进制整数字符串，evidence 写理由。"
            + final_format(tag))


class LocalCLI:
    def __init__(self, exe):
        self.exe = exe

    def __call__(self, *args):
        result = subprocess.run([self.exe, *args, "--environment", "local", "--json"],
                                capture_output=True, encoding="utf-8", timeout=40)
        response = json.loads(result.stdout)
        if result.returncode or response.get("ok") is not True:
            raise RuntimeError(f"Orca {args[:2]} request={response.get('id')} "
                               f"{response.get('error', {}).get('message', 'failed')}")
        return response["result"]


class Mailbox:
    def __init__(self, call, sender):
        self.call, self.sender = call, sender

    def wait(self, seconds):
        # A wake-up is a hint only. Never consume mail from the sender or a Bot.
        return self.call("orchestration", "check", "--terminal", self.sender,
                         "--peek", "--wait", "--timeout-ms", str(max(1, int(seconds * 1000))))["messages"]

    def messages(self, handle=None):
        scope = ["--terminal", handle] if handle else []
        rows = self.call("orchestration", "inbox", *scope, "--limit", "200", "--full")["messages"]
        return rows

    def ended(self, handle):
        result = self.call("agent", "read", handle, "--limit", "5")
        return PREFIX + result["orcaSessionId"] == handle and result.get("state") == "done"


class Simulation(Mailbox):
    def __init__(self, call, sender, path):
        if not re.fullmatch(r"term_[a-zA-Z0-9-]+", sender):
            raise ValueError("expected the dedicated terminal handle")
        super().__init__(call, sender)
        self.path = path
        self.channel = "orca-sim-v1:" + sender
        with transaction(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS proofs(
                key TEXT PRIMARY KEY, evidence TEXT NOT NULL)""")

    def send(self, key, issue, prompt):
        # Never forward the normal JNPM prompt or any caller-provided contents.
        tag = subject(key, issue)
        self.call("orchestration", "send", "--from", self.sender, "--to", "bot:" + COORD,
                  "--type", "handoff", "--chat", "new", "--subject", tag,
                  "--body", instructions(key, issue))
        return self.recover(key, issue, prompt)

    def recover(self, key, issue, prompt):
        return self.verify(key, issue, None)

    def read(self, key, chat):
        with transaction(self.path) as db:
            row = db.execute("SELECT issue FROM jobs WHERE key=? AND chat=?", (key, chat)).fetchone()
        if not row:
            raise ValueError("unknown chat")
        return self.verify(key, row["issue"], chat)

    def verify(self, key, issue, chat):
        _, chat, evidence = reconcile(self, subject(key, issue), instructions(key, issue),
                                      chat, dedicated=False)
        if not chat:
            return None
        if not evidence:
            return Receipt(key, issue, chat)
        if evidence["result_data"]["conclusion"] != str(CASES[issue][2]):
            raise ValueError("wrong synthetic answer")
        with transaction(self.path) as db:
            db.execute("INSERT OR IGNORE INTO proofs VALUES(?,?)",
                       (key, json.dumps(evidence, ensure_ascii=False)))
            saved = db.execute("SELECT evidence FROM proofs WHERE key=?", (key,)).fetchone()
            if json.loads(saved[0]) != evidence:
                raise ValueError("conflicting evidence for original handoff")
        return Receipt(key, issue, chat, evidence["report"], True)

    def audit(self, jobs):
        """Reconcile the whole test against Orca without sending any message."""
        if [j["issue"] for j in jobs] != list(CASES) or any(j["state"] != "done" for j in jobs):
            raise ValueError("both simulations must be complete")
        last = 0
        for job in jobs:
            receipt = self.recover(job["key"], job["issue"], "")
            if (not receipt or not receipt.settled or receipt.chat != job["chat"]
                    or receipt.report != job["report"]):
                raise ValueError("missing or changed live evidence")
            with transaction(self.path) as db:
                proof = json.loads(db.execute("SELECT evidence FROM proofs WHERE key=?",
                                              (job["key"],)).fetchone()[0])
            first, final = proof["messages"][0], proof["messages"][-1]
            if first["sequence"] <= last:
                raise ValueError("overlapping investigations")
            last = final["sequence"]
        return "verified"


def log(event, **fields):
    print(json.dumps(dict(at=time.time(), event=event, **fields), ensure_ascii=False),
          file=sys.stderr, flush=True)


def run_queue(queue, bot, timeout, *, clock=time.monotonic, sleep=time.sleep):
    """Drain this fixture batch. A notification never releases the active slot."""
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    queue.scan(fixtures())
    previous = None
    observed = set()
    while True:
        jobs = queue.jobs()
        if [j["issue"] for j in jobs] != list(CASES):
            raise ValueError("unexpected simulation queue")
        active = next((j for j in jobs if j["state"] != "done"), None)
        if active is None:
            return bot.audit(jobs)
        if active["key"] != previous:
            previous = active["key"]
            deadline = clock() + timeout
            log("start" if active["state"] == "pending" else "resume",
                case=CASES[active["issue"]][0], key=previous)
        if clock() >= deadline:
            raise TimeoutError(f"receipt timeout for {previous}, resume with the same state")
        try:
            result = queue.step(bot)
        except subprocess.TimeoutExpired:
            # The claim was committed before send. The next step can only reconcile it.
            result = "blocked"
        log("transition", key=previous, state=result)
        if result in ("done", "idle"):
            continue
        remaining = deadline - clock()
        if remaining <= 0:
            continue
        try:
            messages = bot.wait(min(20, remaining))
        except subprocess.TimeoutExpired:
            messages = []
        fresh = {m["id"] for m in messages} - observed
        if fresh:
            log("mail", ids=sorted(fresh))
            observed.update(fresh)
        # Peek can immediately return an old unread batch. Back off in that case
        # and allow a final reply's still-running chat to settle before verifying.
        if messages:
            sleep(max(0, min(2 if fresh else 5, deadline - clock())))


def sender_for(path, call, supplied, command):
    """Persist the dedicated reply address before the first handoff."""
    with transaction(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS sim_terminal(
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), handle TEXT NOT NULL,
            title TEXT, incarnation TEXT, closed INTEGER NOT NULL DEFAULT 0)""")
        saved = db.execute("SELECT handle FROM sim_terminal").fetchone()
        binding = db.execute("SELECT channel FROM binding").fetchone()
        original = saved[0] if saved else (binding[0].removeprefix("orca-sim-v1:") if binding else None)
        if original and supplied and original != supplied:
            raise ValueError("sender mismatch, reuse the original simulation terminal")
        if original:
            return original
        if supplied:
            if not re.fullmatch(r"term_[a-zA-Z0-9-]+", supplied):
                raise ValueError("invalid terminal")
            db.execute("INSERT INTO sim_terminal(singleton,handle) VALUES(1,?)", (supplied,))
            return supplied
        if command != "run":
            raise ValueError("first use requires run or --sender")
        title = "Adapter-SIM-" + uuid.uuid4().hex[:12]
        term = call("terminal", "create", "--worktree", "path:" + str(Path.home()),
                    "--title", title)["terminal"]
        db.execute("INSERT INTO sim_terminal VALUES(1,?,?,?,0)",
                   (term["handle"], title, term["incarnationId"]))
        return term["handle"]


def close_terminal(call, row):
    terminals = call("terminal", "list", "--worktree", "path:" + str(Path.home()))["terminals"]
    match = single([t for t in terminals if t["handle"] == row["handle"]], "terminal")
    if not match or (match.get("title"), match.get("incarnationId")) != (
            row["title"], row["incarnation"]):
        raise ValueError("cannot verify dedicated terminal, left untouched")
    call("terminal", "close", "--terminal", row["handle"])


def close_owned(path, call):
    with transaction(path) as db:
        row = db.execute("SELECT * FROM sim_terminal WHERE title IS NOT NULL AND closed=0").fetchone()
        if not row:
            return
        close_terminal(call, row)
        db.execute("UPDATE sim_terminal SET closed=1")


def main():
    parser = argparse.ArgumentParser(description="本机真实 Orca 演练，仅内置 SIM-A / SIM-B")
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--orca", default="orca")
    parser.add_argument("--sender", help="已有的专用终端，省略时 run 自动创建")
    parser.add_argument("--timeout", type=int, default=1800, help="每单等待秒数，默认 1800")
    parser.add_argument("command", choices=("init", "step", "status", "audit", "run"))
    args = parser.parse_args()
    args.state.mkdir(parents=True, exist_ok=True)
    path = args.state / "orca-sim.sqlite"
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.command not in ("init", "run") and not path.is_file():
        parser.error("missing simulation state, use run or init first")
    queue = Queue(path)
    call = LocalCLI(args.orca)
    sender = sender_for(path, call, args.sender, args.command)
    bot = Simulation(call, sender, path)
    result = {"sender": sender}
    if args.command == "run":
        result["result"] = run_queue(queue, bot, args.timeout)
        close_owned(path, call)
    elif args.command == "init":
        result["added"] = queue.scan(fixtures())
    elif args.command == "step":
        result["result"] = queue.step(bot)
    elif args.command == "audit":
        result["result"] = bot.audit(queue.jobs())
    with transaction(path) as db:
        result["events"] = [list(r) for r in db.execute("SELECT job,state,at FROM events ORDER BY seq")]
        result["proofs"] = [json.loads(r[0]) for r in db.execute("SELECT evidence FROM proofs ORDER BY rowid")]
    result["jobs"] = queue.jobs()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, sqlite3.Error, ValueError,
            RuntimeError, KeyError, TypeError) as exc:
        raise SystemExit(f"Orca simulation stopped: {exc}") from exc
