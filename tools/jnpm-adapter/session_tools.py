"""Local capabilities for Unity Squad. No queue, prompts, model calls or stage scheduling."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())


def git(repo, *args):
    return subprocess.check_output(['git', '--no-optional-locks', '-C', str(repo), *args],
                                   timeout=60, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE).decode('utf-8')


def tracked(repo, name):
    if not isinstance(name, str) or not re.fullmatch(r'[\w-][\w./-]*', name) or any(
            not part or part.startswith('.') for part in name.split('/')):
        raise ValueError('expected a repository-relative source path')
    path = repo / name
    if (path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1 or
            not git(repo, 'ls-files', '--stage', '--', name).startswith('100')):
        raise ValueError('requires an existing regular tracked file without links')
    return path


def scope_for(root, config):
    """Resolve a local operator-provided capability manifest, never a model-provided command."""
    if config is None:
        return None
    spec = json.loads(config.read_text(encoding='utf-8-sig'))
    required = {'repo', 'files', 'verifier', 'required'}
    if (set(spec) - {'worktree'} not in (required, required | {'generator', 'products'}) or
            spec['repo'] not in ('jnunity', 'jnunity-packages')):
        raise ValueError('invalid scope manifest')
    repo = (root / spec['repo']).resolve(strict=True)
    if 'worktree' in spec:
        selected = Path(spec['worktree'])
        if not selected.is_absolute():
            raise ValueError('worktree must be absolute')
        selected = selected.resolve(strict=True)
        registered = git(repo, 'worktree', 'list', '--porcelain', '-z').split('\0')
        paths = [Path(s[9:]).resolve() for s in registered if s.startswith('worktree ')]
        if selected == repo or selected not in paths[1:]:
            raise ValueError('expected a separate registered worktree of the selected repository')
        repo = selected
    if Path(git(repo, 'rev-parse', '--show-toplevel').strip()).resolve() != repo:
        raise ValueError('not a Git root')
    branch = git(repo, 'symbolic-ref', '--short', 'HEAD').strip()
    if not branch.startswith(('fix/', 'bugfix/')):
        raise ValueError('use an isolated fix/ or bugfix/ branch')
    scope = dict(spec, root=str(repo), branch=branch, base=git(repo, 'rev-parse', 'HEAD').strip())
    for tool in ('verifier', 'generator'):
        if tool not in spec:
            continue
        script = Path(spec[tool])
        if (not script.is_absolute() or not script.is_file() or script.suffix != '.py' or
                script.resolve().is_relative_to(repo)):
            raise ValueError(f'expected a trusted external Python {tool}')
        scope[tool] = str(script.resolve())
        scope[tool + '_sha'] = sha(script.read_bytes())
    for names in (spec[key] for key in ('files', 'required', 'products') if key in spec):
        if not isinstance(names, list) or not names or not all(isinstance(s, str) and s.strip() for s in names):
            raise ValueError('expected nonempty lists of files and required checks')
        if len(set(map(str.casefold, names))) != len(names):
            raise ValueError('duplicate files or checks')
    for name in spec['files']:
        if tracked(repo, name).suffix.lower() not in {'.cs', '.cpp', '.h', '.cginc', '.shader', '.hlsl', '.compute'}:
            raise ValueError('only tracked source files are editable')
    scope.setdefault('products', [])
    for name in scope['products']:
        if tracked(repo, name).suffix.lower() != '.zip':
            raise ValueError('only tracked resource archives may be generated')
    scope['baseline'] = snapshot(scope, clean=True)
    return scope


def snapshot(scope, clean=False):
    repo = Path(scope['root'])
    if (git(repo, 'rev-parse', 'HEAD').strip() != scope['base'] or
            git(repo, 'symbolic-ref', '--short', 'HEAD').strip() != scope['branch'] or
            any(sha(Path(scope[k]).read_bytes()) != scope[k + '_sha'] for k in ('verifier', 'generator') if k in scope)):
        raise ValueError('base, branch or trusted tool changed')
    files = scope['files'] + scope['products']
    changes = git(repo, 'status', '--porcelain=v1', '-z', '--untracked-files=all').split('\0')
    for change in filter(None, changes):
        if clean or change[:3] != ' M ' or change[3:] not in files:
            raise ValueError('unexpected workspace changes')
    return fingerprint([scope['base'], {name: sha(tracked(repo, name).read_bytes()) for name in files}])


def generate(scope, expected, folder):
    if not scope['products'] or snapshot(scope) != expected:
        raise ValueError('unapproved or stale generation request')
    repo = Path(scope['root'])
    source = {n: tracked(repo, n).read_bytes() for n in scope['files']}
    subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', scope['generator'], expected],
                   cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, timeout=900, check=True)
    actual = snapshot(scope)
    if any(tracked(repo, n).read_bytes() != data for n, data in source.items()):
        raise ValueError('generator changed source files')
    (folder / 'generated').write_text(actual, encoding='ascii')
    return actual


def replace_source(scope, name, old, new, expected):
    if name not in scope['files'] or not old or old == new or snapshot(scope) != expected:
        raise ValueError('out of scope, empty edit or stale candidate')
    repo = Path(scope['root'])
    path = tracked(repo, name)
    before = path.read_bytes()
    newline = b'\r\n' if b'\r\n' in before else b'\n'
    old, new = (s.replace('\r\n', '\n').encode().replace(b'\n', newline) for s in (old, new))
    if before.count(old) != 1 or b'\x00' in new:
        raise ValueError('expected a single literal match')
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(temp.name)
    try:
        with temp:
            temp.write(before.replace(old, new, 1))
        tmp.chmod(path.stat().st_mode)
        if tracked(repo, name).read_bytes() != before:
            raise ValueError('source changed during edit')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return snapshot(scope)


def verify(scope, expected, folder):
    if snapshot(scope) != expected:
        raise ValueError('stale verification request')
    proof = folder / f'{expected}.json'
    if proof.exists():
        proof.unlink()  # a failed or interrupted rerun must not inherit an old pass
    run = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', scope['verifier'], expected],
                         cwd=scope['root'], stdin=subprocess.DEVNULL, capture_output=True, timeout=900, check=True)
    evidence = json.loads(run.stdout.decode('utf-8-sig'))
    if (snapshot(scope) != expected or evidence.get('candidate') != expected or
            not all(isinstance(evidence.get(k), str) and evidence[k].strip() for k in ('build', 'evidence')) or
            not isinstance(evidence.get('checks'), dict) or
            any(evidence['checks'].get(k) not in ('PASS', 'FAIL', 'BLOCKED', 'NOT_RUN', 'INCONCLUSIVE')
                for k in scope['required'])):
        raise ValueError('incomplete evidence or changed candidate')
    # Keep the last observation per candidate. A failing rerun invalidates an earlier pass.
    (folder / f'{expected}.json').write_text(json.dumps(evidence, ensure_ascii=False), encoding='utf-8')
    return evidence


def serve(config_path):
    from mcp.server.fastmcp import FastMCP
    server = FastMCP('squad')
    config = json.loads(config_path.read_text(encoding='utf-8'))
    scope = config.get('scope')

    def require_grant():
        if not scope or not config_path.is_file():
            raise ValueError('inactive tool grant')

    @server.tool()
    def history(repo: str, keyword: str) -> str:
        """Read recent matching commit subjects on all local refs (literal text)."""
        if repo not in config['repos'] or not keyword.strip():
            raise ValueError('invalid repository or keyword')
        return git(config['repos'][repo], 'log', '--all', '-25', '--format=%H %s', '-i',
                   '--fixed-strings', '--grep=' + keyword, '--')[:6000]

    @server.tool()
    def commit(repo: str, revision: str) -> str:
        """Show a local commit and its source diff. No network, external diff or text filters."""
        if repo not in config['repos'] or not re.fullmatch('[0-9a-f]{7,40}', revision):
            raise ValueError('expected local commit hash')
        return git(config['repos'][repo], 'show', '--no-ext-diff', '--no-textconv', '--format=short',
                   '--stat', '--patch', revision, '--')[:24000]

    if scope:
        @server.tool()
        def candidate() -> dict:
            """Read approved checkout's candidate ID and actual source changes."""
            return dict(candidate=snapshot(scope), diff=git(scope['root'], 'diff', '--no-ext-diff',
                                                         '--no-textconv', 'HEAD', '--', *scope['files'],
                                                         *scope['products'])[:48000])

        @server.tool()
        def edit_source(name: str, old: str, new: str, expected: str) -> str:
            """Developer only: replace a unique literal in an approved file; returns new candidate ID."""
            require_grant()
            return replace_source(scope, name, old, new, expected)

        if scope['products']:
            @server.tool()
            def generate_resources(expected: str) -> str:
                """Run only the approved resource builder and return the resulting candidate ID."""
                require_grant()
                return generate(scope, expected, Path(config['folder']))

        @server.tool()
        def run_checks(expected: str) -> dict:
            """Run the exact operator-approved project verifier for this candidate."""
            require_grant()
            return verify(scope, expected, Path(config['folder']))

    server.run(transport='stdio')


if __name__ == '__main__':
    serve(Path(sys.argv[1]))
