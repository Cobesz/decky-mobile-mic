#!/usr/bin/env python3
"""Assemble a personal Decky ZIP from this kit and a separately downloaded AppImage."""

import argparse
import hashlib
import json
import os
import shutil
import stat
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = 'micyou-decky'
CLI = 'usr/bin/micyou-cli'
NATIVE = {
    CLI: 'bin/micyou-cli',
    **{f'usr/lib/micyou/resources/{rel}': f'lib/micyou/resources/{rel}' for rel in (
        'LICENSE-PureVox.txt', 'LICENSE-AEC7.txt', 'LICENSE-SteamAudio.txt',
        'alsa/micyou-pipewire.conf',
    )},
}
WRAPPER = ('main.py', 'plugin/main.py', 'plugin.json', 'package.json',
           'dist/index.js', 'dist/index.js.map', 'THIRD_PARTY_NOTICES.md', 'KIT-SOURCE.json',
           'docs/development.md', 'docs/user-guide.md')
NOTICES = ('decky-api-LGPL-2.1.txt', 'decky-template-BSD-3-Clause.txt', 'font-awesome-5.txt',
           'nayuki-qrcodegen-MIT.txt', 'qrcode-react-ISC.txt', 'react-icons-MIT.txt', 'micyou-v2.2.3.txt')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_file(root, name):
    path = root / name
    require(path.is_file() and all(not p.is_symlink() for p in (path, *path.parents) if root in p.parents),
            f'Expected a regular file: {name}')
    return path


def verify(path, expected, label):
    require(path.stat().st_size == expected['bytes'], f'Unexpected size: {label}')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    require(digest.hexdigest() == expected['sha256'], f'SHA-256 mismatch: {label}')


def image_offset(path):
    with path.open('rb') as stream:
        header = stream.read(64)
        require(len(header) == 64 and header[:6] == b'\x7fELF\x02\x01' and header[8:11] == b'AI\x02',
                'Expected a little-endian 64-bit Type 2 AppImage')
        section_offset, = struct.unpack_from('<Q', header, 40)
        section_size, section_count = struct.unpack_from('<HH', header, 58)
        offset = section_offset + section_size * section_count
        require(section_offset >= 64 and section_size == 64 and section_count > 0 and
                offset + 4 <= path.stat().st_size, 'Invalid AppImage ELF section table')
        stream.seek(offset)
        require(stream.read(4) == b'hsqs', 'SquashFS header not found')
        return offset


def write_zip(output, entries):
    require(not output.exists() and not output.is_symlink(), f'Destination already exists: {output}')
    with tempfile.NamedTemporaryFile(prefix=f'.{output.name}.', dir=output.parent) as tmp:
        with zipfile.ZipFile(tmp.name, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name, (payload, mode) in sorted(entries.items()):
                info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                info.create_system = 3  # Unix file modes, including when built on another host.
                info.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(tmp.name) as archive:
            require(set(archive.namelist()) == set(entries) and archive.testzip() is None, 'ZIP verification failed')
        os.link(tmp.name, output)  # Atomic, never replaces an existing path.


def assemble(root, image, output):
    require(os.geteuid() != 0, 'Run as your normal user, without sudo')
    require(not output.exists() and not output.is_symlink(), f'Destination already exists: {output}')
    lock = json.loads(checked_file(root, 'upstream/artifact-lock.json').read_bytes())
    asset = lock['appImageArtifact']
    files = lock['appImageExtractedFiles']
    require(set(files) == set(NATIVE), 'Artifact lock and local payload allowlist differ')
    metadata = json.loads(checked_file(root, 'KIT-SOURCE.json').read_bytes())
    wrapper_paths = (*WRAPPER, *(f'licenses/{notice}' for notice in NOTICES))
    if not metadata['private_preview'] or (root / 'LICENSE').is_file():
        wrapper_paths += ('LICENSE',)
    entries = {f'{PLUGIN}/{name}': (checked_file(root, name).read_bytes(), 0o644) for name in wrapper_paths}
    require(image.is_file() and image.stat().st_size == asset['bytes'], 'Not the pinned AppImage (incorrect size)')
    tool = shutil.which('unsquashfs')
    require(tool is not None, 'unsquashfs is required (squashfs-tools); see docs/development.md')
    with tempfile.TemporaryDirectory(prefix='micyou-alpha-') as tmp:
        staged, extracted = Path(tmp) / 'image', Path(tmp) / 'appdir'
        shutil.copyfile(image, staged)
        verify(staged, asset, 'MicYou AppImage')
        subprocess.run([tool, '-no-progress', '-no-xattrs', '-strict-errors', '-o', str(image_offset(staged)),
                        '-d', str(extracted), str(staged), *NATIVE], check=True)
        for upstream_name, dest in NATIVE.items():
            source = checked_file(extracted, upstream_name)
            verify(source, files[upstream_name], upstream_name)
            entries[f'{PLUGIN}/{dest}'] = (source.read_bytes(), 0o755 if upstream_name == CLI else 0o644)
    provenance = {'upstream': lock['upstream'], 'appimage': asset, 'extracted_files': files,
                  'note': 'Personal assembly; do not upload or redistribute this ZIP.'}
    entries[f'{PLUGIN}/SOURCE.json'] = (json.dumps(provenance, indent=2, sort_keys=True).encode() + b'\n', 0o644)
    write_zip(output, entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--appimage', required=True, type=Path, help='local official MicYou v2.2.3 AppImage')
    parser.add_argument('--output', required=True, type=Path, help='new personal Decky installation ZIP')
    args = parser.parse_args()
    try:
        assemble(ROOT, args.appimage, args.output)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Assembly failed: {error}\n')
    print(f'Created {args.output}. Install locally in Decky; do not redistribute this ZIP.')


if __name__ == '__main__':
    main()
