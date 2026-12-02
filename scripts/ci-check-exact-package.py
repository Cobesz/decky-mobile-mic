#!/usr/bin/env python3
"""Verify a real, lock-pinned developer ZIP locally; never run or upload it."""

import hashlib
import json
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'micyou-decky/'
CLI = 'usr/bin/micyou-cli'
WRAPPER_FILES = ('main.py', 'plugin/main.py', 'plugin.json', 'package.json', 'dist/index.js')


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def digest(stream):
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        sha.update(chunk)
    return sha.hexdigest()


def sha_file(path):
    with path.open('rb') as stream:
        return digest(stream)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs).stdout


def extract_appimage(image, appdir, files):
    with image.open('rb') as stream:
        header = stream.read(64)
        require(header[:6] == b'\x7fELF\x02\x01' and header[8:11] == b'AI\x02',
                'Expected a little-endian 64-bit Type 2 AppImage')
        section_offset, = struct.unpack_from('<Q', header, 40)
        section_size, section_count = struct.unpack_from('<HH', header, 58)
        offset = section_offset + section_size * section_count
        stream.seek(offset)
        require(section_offset > 0 and section_size > 0 and section_count > 0 and stream.read(4) == b'hsqs',
                'SquashFS header not found after the AppImage ELF section table')
    # Treat the AppImage as data and extract only the locked paths, never its executable stub.
    run('unsquashfs', '-no-progress', '-no-xattrs', '-strict-errors', '-o', str(offset),
        '-d', appdir, image, *files)
    for path, entry in files.items():
        extracted = appdir / path
        require(extracted.is_file() and not extracted.is_symlink() and
                extracted.stat().st_size == entry['bytes'] and sha_file(extracted) == entry['sha256'],
                f'Extracted input does not match artifact lock: {path}')


def check_zip(path, lock, source):
    upstream, asset, files = (lock[key] for key in ('upstream', 'appImageArtifact', 'appImageExtractedFiles'))
    resources = {name.removeprefix('usr/lib/micyou/resources/'): entry['sha256']
                 for name, entry in files.items() if name != CLI}
    expected = {name: sha_file(ROOT / name) for name in WRAPPER_FILES}
    expected.update({f'lib/micyou/resources/{name}': sha for name, sha in resources.items()})
    expected['bin/micyou-cli'] = files[CLI]['sha256']
    expected['LICENSE'] = sha_file(source / 'LICENSE')
    with zipfile.ZipFile(path) as archive:
        names = {PREFIX + name for name in (*expected, 'README.md', 'SOURCE.json')}
        require(set(archive.namelist()) == names and len(archive.namelist()) == len(names),
                'Unexpected or duplicate ZIP entries')
        for name, sha in expected.items():
            with archive.open(PREFIX + name) as stream:
                require(digest(stream) == sha, f'ZIP entry payload mismatch: {name}')
        mode = (archive.getinfo(PREFIX + 'bin/micyou-cli').external_attr >> 16) & 0o777
        require(mode == 0o755, 'Wrong CLI permissions in ZIP')
        manifest = json.loads(archive.read(PREFIX + 'SOURCE.json'))
        wrapper_files = {name: expected[name] for name in WRAPPER_FILES}
        wrapper_files['scripts/package-developer-zip.py'] = sha_file(ROOT / 'scripts/package-developer-zip.py')
        with archive.open(PREFIX + 'README.md') as readme:
            wrapper_files['generated/README.md'] = digest(readme)
        wrapper = manifest['wrapper_source']
        require(wrapper['git_commit'] == run('git', '-C', ROOT, 'rev-parse', 'HEAD', capture_output=True,
                                             text=True).strip() and wrapper['files_sha256'] == wrapper_files,
                'ZIP wrapper provenance mismatch')
        for key, value in {
            'upstream_repository': upstream['repository'], 'upstream_tag': upstream['tag'],
            'source_commit': upstream['commit'], 'appimage_url': asset['url'], 'appimage_sha256': asset['sha256'],
            'extracted_cli_sha256': files[CLI]['sha256'], 'resource_sha256': resources,
        }.items():
            require(manifest[key] == value, f'ZIP upstream provenance mismatch: {key}')


def main():
    require((ROOT / 'dist/index.js').is_file() and (ROOT / 'dist/index.js').stat().st_size > 0,
            'Build the frontend first (pnpm build)')
    lock = json.loads((ROOT / 'upstream/artifact-lock.json').read_text(encoding='utf-8'))
    upstream = lock['upstream']
    asset = lock['appImageArtifact']
    require(re.fullmatch(r'[0-9a-f]{40}', upstream['commit']), 'Invalid locked upstream commit')
    require(re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', upstream['tag']), 'Invalid locked upstream tag')
    require(upstream['repository'] == 'https://github.com/MicYou-Dev/MicYou' and
            asset['url'].startswith(upstream['repository'] + '/releases/download/' + upstream['tag'] + '/'),
            'Expected the locked MicYou GitHub repository and release asset')

    with tempfile.TemporaryDirectory(prefix='micyou-exact-package-') as tmp:
        temp = Path(tmp)
        image, appdir, source = (temp / name for name in ('MicYou.AppImage', 'appdir', 'source'))
        run('curl', '--fail', '--silent', '--show-error', '--location', '--proto', '=https', '--proto-redir', '=https',
            '--max-time', '180', '--retry', '2', '--max-filesize', str(asset['bytes']), '--output', image, asset['url'])
        require(image.stat().st_size == asset['bytes'] and sha_file(image) == asset['sha256'],
                'Downloaded AppImage does not match artifact lock')
        extract_appimage(image, appdir, lock['appImageExtractedFiles'])

        tag = 'refs/tags/' + upstream['tag']
        run('git', 'init', '--quiet', '--template=', source)
        run('git', '-C', source, '-c', 'protocol.allow=never', '-c', 'protocol.https.allow=always',
            'fetch', '--depth=1', '--no-tags', upstream['repository'], f'{tag}:{tag}', timeout=120)
        commit = run('git', '-C', source, 'rev-parse', f'{tag}^{{commit}}', capture_output=True, text=True).strip()
        require(commit == upstream['commit'], 'Upstream tag does not resolve to its locked commit')
        run('git', '-C', source, 'checkout', '--quiet', '--detach', commit)

        hashes = []
        for name in ('developer.zip', 'developer-repeat.zip'):
            output = temp / name
            run(sys.executable, ROOT / 'scripts/package-developer-zip.py', '--appdir', appdir,
                '--source-root', source, '--output', output)
            check_zip(output, lock, source)
            hashes.append(sha_file(output))
        require(hashes[0] == hashes[1], 'Two exact package builds produced different ZIP bytes')
        print(f'PASS: exact developer ZIP, two identical builds, SHA-256={hashes[0]} (temporary, not published)')


if __name__ == '__main__':
    main()
