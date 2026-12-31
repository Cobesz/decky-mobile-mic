#!/usr/bin/env python3
"""Build the wrapper-only alpha kit; never consume or include a MicYou executable."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
assembly = __import__('assemble-alpha')
ROOT = assembly.ROOT
KIT = 'decky-mobile-mic-alpha-kit'
API_REPO = 'https://github.com/SteamDeckHomebrew/loader-api'
DECKY_VERSION = '1.2.0'
DECKY_SOURCE_COMMIT = '4c004aa33ac5e244b6ef4bbfc71310797427d3b5'  # upstream v1.2.0 (npm @decky/api 1.2.0)
PNPM_VERSION = '10.34.9'  # Same frozen-install tool as CI.
KIT_INPUTS = ('.gitleaks.toml', 'main.py', 'plugin/main.py', 'plugin.json', 'package.json', 'dist/index.js', 'dist/index.js.map',
              'THIRD_PARTY_NOTICES.md', 'pnpm-lock.yaml', 'rollup.config.js', 'tsconfig.json', 'src/index.tsx',
              'README.md', 'docs/user-guide.md', 'CONTRIBUTING.md', 'SECURITY.md', 'docs/development.md', 'docs/releasing.md',
              'scripts/ci-run-python-tests.sh', 'upstream/artifact-lock.json',
              'scripts/assemble-alpha.py', 'scripts/package-alpha-kit.py', 'scripts/package-developer-zip.py',
              'tests/test_alpha_package.py', 'tests/test_entrypoint.py', 'tests/test_package_builder.py',
              'tests/test_rebrand_contract.py', 'tests/test_session_privacy.py', 'tests/test_supervisor.py',
              'tests/test_ui_contract.py')


def require(condition, message):
    assembly.require(condition, message)


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args])


def api_source(source):
    require(git(source, 'rev-parse', 'HEAD').decode().strip() == DECKY_SOURCE_COMMIT, 'Wrong Decky API source revision')
    require(git(source, 'rev-parse', f'refs/tags/v{DECKY_VERSION}^{{commit}}').decode().strip() == DECKY_SOURCE_COMMIT,
            'Decky API tag mismatch')
    tree = {}
    with tarfile.open(fileobj=io.BytesIO(git(source, 'archive', DECKY_SOURCE_COMMIT)), mode='r:') as archive:
        for member in archive:
            if member.isdir():
                continue
            require(member.isfile(), f'Unexpected Decky API source entry: {member.name}')
            tree[member.name] = archive.extractfile(member).read()
    return tree


def check_frontend(root, tree):
    installed_api = (root / 'node_modules/@decky/api').resolve(strict=True)
    require(json.loads(assembly.checked_file(installed_api, 'package.json').read_bytes())['version'] == DECKY_VERSION,
            'The installed Decky API dependency was not the locked release')
    for rel, content in tree.items():
        if rel.startswith('src/'):
            require(assembly.checked_file(installed_api, rel).read_bytes() == content,
                    f'Published Decky API source differs from pinned source: {rel}')
    mapping = json.loads(assembly.checked_file(root, 'dist/index.js.map').read_bytes())
    expected_tail = {
        '/qrcode.react/lib/esm/index.js', '/@decky/api/dist/index.js',
        '/react-icons/lib/iconContext.mjs', '/react-icons/lib/iconBase.mjs',
        '/react-icons/fa/index.mjs', '/src/index.tsx',
    }
    actual = mapping['sources']
    require(len(actual) == len(expected_tail) and all(sum(s.endswith(tail) for s in actual) == 1 for tail in expected_tail),
            'Bundled component inventory changed; audit map and notices before packaging')
    decky_js = next(i for i, src in enumerate(actual) if src.endswith('/@decky/api/dist/index.js'))
    require(mapping['sourcesContent'][decky_js].encode() == assembly.checked_file(installed_api, 'dist/index.js').read_bytes(),
            'Frontend sourcemap does not match the installed Decky API JavaScript')


def build(root, decky_source, micyou_source, output, preview):
    require(not output.exists() and not output.is_symlink(), f'Destination already exists: {output}')
    dirty = bool(git(root, 'status', '--porcelain', '--untracked-files=all'))
    if not preview:
        require(not dirty, 'Release kit requires a clean checkout')
        require(git(root, 'ls-files', '--', 'LICENSE').strip() == b'LICENSE', 'Release kit requires a tracked wrapper LICENSE')
        version = json.loads(assembly.checked_file(root, 'package.json').read_bytes())['version']
        require('-alpha.' in version, 'Release kit requires an alpha package version')
        require(git(root, 'rev-parse', f'refs/tags/v{version}^{{commit}}') == git(root, 'rev-parse', 'HEAD'),
                'Release kit requires the alpha tag at HEAD')
    lock = json.loads(assembly.checked_file(root, 'upstream/artifact-lock.json').read_bytes())
    upstream = lock['upstream']
    require(git(micyou_source, 'rev-parse', f"refs/tags/{upstream['tag']}^{{commit}}").decode().strip() == upstream['commit'],
            'Wrong MicYou source tag; required only for the exact license text')
    upstream_license = git(micyou_source, 'show', f"{upstream['commit']}:LICENSE")
    tree = api_source(decky_source)
    require(tree['LICENSE'] == assembly.checked_file(root, 'licenses/decky-api-LGPL-2.1.txt').read_bytes(),
            'Decky API license copy does not match the pinned original')
    pnpm_version = subprocess.check_output(['pnpm', '--version'], cwd=root, text=True).strip()
    require(pnpm_version == PNPM_VERSION, f'Use pnpm {PNPM_VERSION} for the frozen install (got {pnpm_version})')
    subprocess.run(['pnpm', 'install', '--frozen-lockfile', '--ignore-scripts'], cwd=root, check=True)
    subprocess.run(['pnpm', 'exec', 'tsc', '--noEmit'], cwd=root, check=True)
    subprocess.run(['pnpm', 'build'], cwd=root, check=True)
    check_frontend(root, tree)
    notices = tuple(f'licenses/{filename}' for filename in assembly.NOTICES if filename != 'micyou-v2.3.0.txt')
    wrapper_files = (*KIT_INPUTS, *notices)
    if not preview or (root / 'LICENSE').is_file():
        wrapper_files += ('LICENSE',)
    files = {path: assembly.checked_file(root, path).read_bytes() for path in wrapper_files}
    files['licenses/micyou-v2.3.0.txt'] = upstream_license
    files.update({f'vendor/decky-api/{name}': payload for name, payload in tree.items()})
    meta = {
        'private_preview': preview,
        'wrapper_commit': git(root, 'rev-parse', 'HEAD').decode().strip(),
        'wrapper_dirty': dirty,
        'decky_frontend_source': {'repo': API_REPO, 'version': DECKY_VERSION, 'revision': DECKY_SOURCE_COMMIT},
        'native_binaries_included': False,
        'files_sha256': {path: hashlib.sha256(payload).hexdigest() for path, payload in files.items()},
    }
    files['KIT-SOURCE.json'] = json.dumps(meta, indent=2, sort_keys=True).encode() + b'\n'
    files['START-HERE.txt'] = (b'PRIVATE PREVIEW - NOT FOR DISTRIBUTION\n\n' if preview else b'') + (
        b'This is an assembly kit, not a Decky installation ZIP.\n'
        b'Legacy developer tool only. Use scripts/package-plugin.py for the current plugin ZIP; see docs/development.md.\n'
    )
    assembly.write_zip(output, {f'{KIT}/{path}': (payload, 0o644) for path, payload in files.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--decky-api-source', required=True, type=Path, help=f'local Decky API checkout at v{DECKY_VERSION}')
    parser.add_argument('--micyou-source', required=True, type=Path, help='local MicYou git repo with locked tag')
    parser.add_argument('--output', required=True, type=Path, help='destination kit ZIP; must not exist')
    parser.add_argument('--private-preview', action='store_true', help='local-only build before release gates')
    args = parser.parse_args()
    try:
        build(ROOT, args.decky_api_source, args.micyou_source, args.output, args.private_preview)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Kit build failed: {error}\n')
    print(f'Created {args.output}. Contains no MicYou executable. Private preview: {args.private_preview}.')


if __name__ == '__main__':
    main()
