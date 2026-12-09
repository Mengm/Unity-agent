"""Durable, offline stand-in for a coordinator. No Orca runtime required."""
from pathlib import Path

from adapter import Receipt, transaction


class MockBot:
    channel = "mock"

    def __init__(self, path):
        self.path = Path(path)
        with transaction(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chats(
                key TEXT PRIMARY KEY, issue INTEGER NOT NULL, prompt TEXT NOT NULL,
                phase INTEGER NOT NULL DEFAULT 0 CHECK(phase BETWEEN 0 AND 4))""")

    @staticmethod
    def receipt(row):
        phase = row["phase"]
        return Receipt(row["key"], row["issue"], "mock-" + row["key"],
                       f"模拟调查 #{row['issue']} 已汇报" if phase >= 3 else "",
                       phase == 4)

    def send(self, key, issue, prompt):
        with transaction(self.path) as db:
            db.execute("INSERT INTO chats(key,issue,prompt) VALUES(?,?,?) ON CONFLICT(key) DO NOTHING",
                       (key, issue, prompt))
            row = db.execute("SELECT * FROM chats WHERE key=?", (key,)).fetchone()
            if (row["issue"], row["prompt"]) != (issue, prompt):
                raise ValueError("conflicting handoff")
            return self.receipt(row)

    # Only the mock can atomically get-or-create by key. A real transport must
    # look up the original request and return None when delivery is uncertain.
    recover = send

    def read(self, key, chat):
        with transaction(self.path) as db:
            row = db.execute("SELECT * FROM chats WHERE key=?", (key,)).fetchone()
            if not row or chat != "mock-" + key:
                return None
            db.execute("UPDATE chats SET phase=min(4,phase+1) WHERE key=?", (key,))
            return self.receipt(db.execute("SELECT * FROM chats WHERE key=?", (key,)).fetchone())
