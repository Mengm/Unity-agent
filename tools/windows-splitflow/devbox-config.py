"""Render a fresh service configuration without putting pairing data in argv or logs."""
import getpass
import json
import os
import re
import sys
import warnings


def config(password):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43,86}', password):
        raise ValueError('Use a new random 43-86 character URL-safe pairing key')
    return {
        'log': {'level': 'error', 'timestamp': True},
        'inbounds': [{'type': 'http', 'tag': 'local-only', 'listen': '127.0.0.1',
                      'listen_port': 17890, 'users': [{'username': 'splitflow', 'password': password}]}],
        'outbounds': [{'type': 'direct', 'tag': 'google-https'}],
        'route': {'rules': [
            {'network': 'tcp', 'port': 443,
             'domain_suffix': ['google.com', 'googleapis.com', 'gstatic.com',
                               'googleusercontent.com', 'antigravity.google',
                               'chatgpt.com', 'openai.com', 'oaistatic.com', 'oaiusercontent.com'],
             'action': 'route', 'outbound': 'google-https'},
            {'action': 'reject'}
        ]}
    }


if __name__ == '__main__':
    if len(sys.argv) != 2 or not sys.stdin.isatty():
        sys.exit('Run interactively from install-devbox.sh; no piped passwords.')
    warnings.simplefilter('error', getpass.GetPassWarning)
    key = getpass.getpass('New SplitFlow pairing key (NOT your account password): ')
    if key != getpass.getpass('Repeat pairing key: '):
        sys.exit('Key mismatch')
    value = config(key)
    os.umask(0o077)
    with open(sys.argv[1], 'x', encoding='utf-8') as f:
        json.dump(value, f, indent=2)
        f.write('\n')
