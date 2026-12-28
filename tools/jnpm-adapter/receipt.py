"""Commit one bound Bot result locally. No Orca or JNPM connection is required."""
import argparse
import json
from pathlib import Path
import uuid

from adapter import transaction
from orca_host import local_receipt, unique_object, validate_receipt


def record(path, tag, chat, message, body):
    marker, _, payload = body.strip().partition(' ')
    if marker != tag or not path.is_file():
        raise ValueError('wrong receipt marker or missing host database')
    data = json.loads(payload, object_pairs_hook=unique_object)
    with transaction(path) as db:
        row = db.execute('SELECT active,data FROM handoffs WHERE tag=?', (tag,)).fetchone()
        run = json.loads(row['data']) if row else {}
        if (run.get('delivery') != 'local' or run.get('protocol') != '2.4'
                or not chat or not message or (run['tag'], run['chat'], run['message']) != (tag, chat, message)):
            raise ValueError('wrong handoff, chat or message')
        validate_receipt(data, run)
        existing = local_receipt(db, run)
        if existing:
            if any(existing.get(k) != v for k, v in data.items()):
                raise ValueError('conflicting completion receipts')
            return existing['receipt_id']
        if not row['active'] or run['status'] not in ('sending_goal', 'running'):
            raise ValueError('expected an active dispatched Goal')
        receipt_id = uuid.uuid4().hex
        db.execute('INSERT INTO receipts(tag,chat,message,id,payload) VALUES(?,?,?,?,?)',
                   (tag, chat, message, receipt_id, json.dumps(data)))
        return receipt_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--chat', required=True)
    parser.add_argument('--id', required=True)
    parser.add_argument('--body-file', type=Path, required=True)
    args = parser.parse_args(argv)
    path = Path.home() / '.unity-agent/jnpm-loop/orca-host.sqlite'
    receipt_id = record(path, args.tag, args.chat, args.id, args.body_file.read_text(encoding='utf-8-sig'))
    print(json.dumps(dict(status='stored', receipt_id=receipt_id)))


if __name__ == '__main__':
    main()
