#!/usr/bin/env python3
"""Build the native-free Decky plugin ZIP from a reviewed release checkout."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = 'micyou-decky'
METADATA = 'SOURCE.json'
FRONTEND = ('dist/index.js', 'dist/index.js.map')
NOTICES = ('decky-api-LGPL-2.1.txt', 'decky-template-BSD-3-Clause.txt', 'font-awesome-5.txt',
           'nayuki-qrcodegen-MIT.txt', 'qrcode-react-ISC.txt', 'react-icons-MIT.txt')
WRAPPER = (
    'main.py', 'plugin/main.py', 'plugin/dependency.py', 'plugin/server_guardian.py', 'plugin.json', 'package.json',
    'upstream/artifact-lock.json', 'src/index.tsx', 'pnpm-lock.yaml', 'rollup.config.js',
    'tsconfig.json', 'scripts/package-plugin.py', 'LICENSE', 'THIRD_PARTY_NOTICES.md',
    'README.md', 'CHANGELOG.md', 'CONTRIBUTING.md', 'SECURITY.md',
    'docs/user-guide.md', 'docs/compatibility.md', 'docs/development.md', 'docs/releasing.md',
    'docs/release-notes.md',
    *(f'licenses/{notice}' for notice in NOTICES),
)
UPSTREAM_LICENSE = 'licenses/micyou-v2.3.0.txt'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args])


def validate_release_tag(tag):
    if tag is not None:
        require(re.fullmatch(r'v[0-9A-Za-z.+_-]{1,63}', tag), 'Invalid release tag')
    return tag


def validate_package_version(version, release_tag=None):
    # Regular releases and historical alpha builds use the same source-only ZIP.
    number = r'(?:0|[1-9][0-9]*)'
    pattern = rf'{number}\.{number}\.{number}(?:-alpha\.{number}(?:\.rc\.{number})?)?'
    require(isinstance(version, str) and re.fullmatch(pattern, version),
            'Plugin packaging requires a regular or historical alpha version')
    validate_release_tag(release_tag)
    require(release_tag is None or release_tag == f'v{version}',
            'Release tag must match the package version')
    return version


def clean_wrapper(root, commit):
    require(re.fullmatch(r'[0-9a-f]{40}', commit), 'Pass the full reviewed Git commit SHA')
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == commit,
            'Reviewed commit must match checkout HEAD')
    require(not git(root, 'status', '--porcelain', '--untracked-files=all', '--ignore-submodules=none'),
            'Plugin packaging requires a clean checkout')
    # Never build from the worktree or its ignored dist, node_modules or settings.
    tree = {}
    for record in git(root, 'ls-tree', '-rz', commit, '--', *WRAPPER).split(b'\0'):
        if not record:
            continue
        attrs, raw_name = record.split(b'\t', 1)
        mode, kind, oid = attrs.split()
        name = raw_name.decode()
        require(name in WRAPPER and kind == b'blob' and mode in (b'100644', b'100755'),
                f'Expected a committed regular file: {name}')
        tree[name] = git(root, 'cat-file', 'blob', oid.decode())
    require(set(tree) == set(WRAPPER), f'Missing committed inputs: {sorted(set(WRAPPER) - tree.keys())}')
    return tree


def read_frontend(dist):
    require(dist.is_dir() and not dist.is_symlink(), 'Expected a regular dist directory')
    result = {}
    for name in FRONTEND:
        path = dist / Path(name).name
        require(path.is_file() and not path.is_symlink(), f'Expected a regular frontend file: {name}')
        result[name] = path.read_bytes()
        require(result[name], f'Empty frontend file: {name}')
    mapping = json.loads(result[FRONTEND[1]])
    require(not mapping.get('sourceRoot') and mapping.get('file') == 'index.js', 'Unexpected frontend sourcemap location')
    for source in mapping['sources']:
        # Decky Rollup uses a logical debugger URI, not a local filesystem path.
        prefix = 'decky://decky/plugin/Decky%20Mobile%20Mic/'
        if source.startswith(prefix):
            source = source[len(prefix):]
        require(source and not source.startswith('/') and '\\' not in source and ':' not in source,
                'Frontend sourcemap contains an absolute or nonportable path')
    return result


def member_name(name):
    parts = PurePosixPath(name).parts
    require(parts and all(part not in ('.', '..', 'AGENTS.md') for part in parts) and
            not name.startswith('/') and '/'.join(parts) == name and '\\' not in name and ':' not in name,
            f'Unexpected archive path: {name}')
    return f'{PLUGIN}/{name}'


def validate_members(files):
    required = set(WRAPPER) | set(FRONTEND) | {UPSTREAM_LICENSE, 'vendor/decky-api/LICENSE'}
    require(required <= files.keys(), 'Missing required plugin/source files')
    for name, payload in files.items():
        member_name(name)
        require(name in required or name.startswith('vendor/decky-api/'), f'Unexpected plugin file: {name}')
        require(not name.lower().endswith(('.appimage', '.so', '.dylib', '.dll', '.exe')) and
                not payload.startswith((b'\x7fELF', b'!<arch>\n', b'MZ', b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf')),
                f'Unexpected native payload: {name}')


def provenance(files):
    return {name: hashlib.sha256(payload).hexdigest() for name, payload in sorted(files.items())}


def write_plugin(output, files, meta):
    require(not output.exists() and not output.is_symlink(), f'Destination already exists: {output}')
    validate_members(files)
    files = {**files, METADATA: json.dumps({**meta, 'files_sha256': provenance(files)},
                                           indent=2, sort_keys=True).encode() + b'\n'}
    with tempfile.NamedTemporaryFile(prefix=f'.{output.name}.', dir=output.parent) as tmp:
        with zipfile.ZipFile(tmp.name, 'w') as archive:
            for name, payload in sorted(files.items()):
                info = zipfile.ZipInfo(member_name(name), (2020, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(tmp.name) as archive:
            require(len(archive.infolist()) == len(files) and all(archive.read(member_name(name)) == payload
                    for name, payload in files.items()), 'ZIP verification failed')
        os.link(tmp.name, output)  # Atomic and refuses an existing target.


def build_tree(wrapper, commit, decky_source, micyou_source, output, release_tag=None):
    validate_release_tag(release_tag)
    version = json.loads(wrapper['package.json'])['version']
    validate_package_version(version, release_tag)
    # Reuse the audited npm/source pin and bundle inventory checks. This import
    # is intentionally build-only: the shipped relinker does not need the kit.
    kit = __import__('package-alpha-kit')
    lock = json.loads(wrapper['upstream/artifact-lock.json'])
    upstream = lock['upstream']
    require(git(micyou_source, 'rev-parse', f"refs/tags/{upstream['tag']}^{{commit}}").decode().strip() == upstream['commit'],
            'Wrong MicYou source tag; required only for its exact license text')
    upstream_license = git(micyou_source, 'show', f"{upstream['commit']}:LICENSE")
    tree = kit.api_source(decky_source)
    require(tree['LICENSE'] == wrapper['licenses/decky-api-LGPL-2.1.txt'],
            'Decky API license copy does not match the pinned original')
    with tempfile.TemporaryDirectory(prefix='decky-mobile-mic-build-') as temporary:
        checkout = Path(temporary)
        for name, payload in wrapper.items():
            target = checkout / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
        pnpm = subprocess.check_output(['pnpm', '--version'], cwd=checkout, text=True).strip()
        require(pnpm == kit.PNPM_VERSION, f'Use pnpm {kit.PNPM_VERSION} for the frozen install (got {pnpm})')
        node = subprocess.check_output(['node', '--version'], cwd=checkout, text=True).strip()
        subprocess.run(['pnpm', 'install', '--frozen-lockfile', '--ignore-scripts'], cwd=checkout, check=True)
        subprocess.run(['pnpm', 'exec', 'tsc', '--noEmit'], cwd=checkout, check=True)
        subprocess.run(['pnpm', 'build'], cwd=checkout, check=True)
        kit.check_frontend(checkout, tree)
        bundle = read_frontend(checkout / 'dist')
    files = {**wrapper, **bundle, UPSTREAM_LICENSE: upstream_license,
             **{f'vendor/decky-api/{name}': payload for name, payload in tree.items()}}
    metadata = {
        'schema_version': 1,
        'wrapper_commit': commit,
        'wrapper_version': version,
        'locally_relinked': False,
        'build_tools': {'pnpm': pnpm, 'node': node},
        'decky_frontend_source': {'repo': kit.API_REPO, 'version': kit.DECKY_VERSION, 'revision': kit.DECKY_SOURCE_COMMIT},
        'native_binaries_included': False,
        'runtime_dependency': {'upstream': upstream, 'artifact': lock['appImageArtifact'],
                               'lock': 'upstream/artifact-lock.json'},
    }
    if release_tag is not None:
        metadata['release_tag'] = release_tag
    write_plugin(output, files, metadata)


def build(root, commit, decky_source, micyou_source, output, release_tag=None):
    validate_release_tag(release_tag)
    require(not output.exists() and not output.is_symlink(), f'Destination already exists: {output}')
    build_tree(clean_wrapper(root, commit), commit, decky_source, micyou_source, output, release_tag)


def relink(original, dist, output):
    """Use a trusted original ZIP; replace only its two frontend files."""
    with zipfile.ZipFile(original) as archive:
        infos = archive.infolist()
        prefix = f'{PLUGIN}/'
        require(len(infos) == len({info.filename for info in infos}) and all(
            info.filename.startswith(prefix) and not info.is_dir() and
            stat.S_ISREG(info.external_attr >> 16) for info in infos), 'Unexpected original ZIP layout')
        files = {info.filename[len(prefix):]: archive.read(info) for info in infos}
    meta = json.loads(files.pop(METADATA))
    require(meta.get('schema_version') == 1 and meta.get('native_binaries_included') is False and
            not meta.get('locally_relinked') and meta.pop('files_sha256') == provenance(files),
            'Original ZIP does not match its provenance')
    validate_members(files)
    write_plugin(output, {**files, **read_frontend(dist)}, {
        **meta, 'locally_relinked': True, 'original_dist_sha256': hashlib.sha256(files[FRONTEND[0]]).hexdigest(),
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', help='full reviewed wrapper commit SHA, at clean HEAD')
    parser.add_argument('--decky-api-source', type=Path, help='local Decky loader-api checkout at the pinned version')
    parser.add_argument('--micyou-source', type=Path, help='local MicYou Git repo with v2.3.0 (license only)')
    parser.add_argument('--release-tag', help='release tag; recorded in SOURCE.json')
    parser.add_argument('--relink-from', type=Path, help='trusted original wrapper ZIP to repack for local use')
    parser.add_argument('--relinked-dist', type=Path, help='rebuilt dist directory; required with --relink-from')
    parser.add_argument('--output', type=Path, required=True, help='new ZIP in an existing output directory')
    args = parser.parse_args()
    try:
        validate_release_tag(args.release_tag)
        if args.relink_from:
            if not args.relinked_dist or any((args.source_commit, args.decky_api_source, args.micyou_source)):
                parser.error('--relink-from needs --relinked-dist, not the release-build inputs')
            relink(args.relink_from, args.relinked_dist, args.output)
        else:
            if args.relinked_dist or not all((args.source_commit, args.decky_api_source, args.micyou_source)):
                parser.error('building requires --source-commit, --decky-api-source and --micyou-source')
            build(ROOT, args.source_commit, args.decky_api_source, args.micyou_source, args.output,
                  args.release_tag)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Plugin ZIP build failed: {error}\n')
    print(f'Created {args.output}. Contains no MicYou executable or native payload.')


if __name__ == '__main__':
    main()
