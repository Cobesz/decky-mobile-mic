#!/usr/bin/env python3
"""Build a deterministic private Decky developer ZIP from locked local inputs."""
import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path

PLUGIN = 'micyou-decky'
REQUIRED_RESOURCES = (
    'LICENSE-PureVox.txt', 'LICENSE-AEC7.txt', 'LICENSE-SteamAudio.txt',
    'alsa/micyou-pipewire.conf',
)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_and_verify_lock(appdir, source_root, lock_path):
    lock = json.loads(Path(lock_path).read_text(encoding='utf-8'))
    upstream = lock['upstream']
    expected_commit = upstream['commit']
    tag = upstream['tag']
    actual_head = subprocess.check_output(
        ['git', '-C', str(source_root), 'rev-parse', 'HEAD'], text=True
    ).strip()
    if actual_head != expected_commit:
        raise ValueError(f'upstream HEAD mismatch: expected {expected_commit}, got {actual_head}')
    tag_commit = subprocess.check_output(
        ['git', '-C', str(source_root), 'rev-parse', f'refs/tags/{tag}^{{commit}}'], text=True
    ).strip()
    if tag_commit != expected_commit:
        raise ValueError(f'upstream tag {tag} does not resolve to locked commit')

    extracted = lock['appImageExtractedFiles']
    cli_rel = Path('usr/bin/micyou-cli')
    cli = Path(appdir) / cli_rel
    if not is_regular_input(cli, Path(appdir)) or sha(cli) != extracted[cli_rel.as_posix()]['sha256']:
        raise ValueError('AppImage-extracted CLI missing or digest mismatch')
    resources_rel = Path('usr/lib/micyou/resources')
    resources = Path(appdir) / resources_rel
    for rel in REQUIRED_RESOURCES:
        key = (resources_rel / rel).as_posix()
        expected = extracted.get(key)
        file_path = resources / rel
        if expected is None or not is_regular_input(file_path, Path(appdir)) or sha(file_path) != expected['sha256']:
            raise ValueError(f'AppImage resource missing or digest mismatch: {key}')
    return lock, cli, resources


def is_regular_input(path, root):
    return path.is_file() and all(not p.is_symlink() for p in (path, *path.parents) if p != root and root in p.parents)


def build(root, appdir, source_root, output, overwrite=False):
    root = Path(root).resolve()
    appdir = Path(appdir).resolve()
    source_root = Path(source_root).resolve()
    output = Path(output).expanduser().resolve()
    lock_path = root / 'upstream/artifact-lock.json'
    lock, cli, resources = load_and_verify_lock(appdir, source_root, lock_path)
    required_repo = ('main.py', 'plugin/main.py', 'plugin.json', 'package.json', 'dist/index.js')
    missing_repo = [name for name in required_repo if not (root / name).is_file()]
    if missing_repo:
        raise ValueError(f'repository package inputs missing: {missing_repo}')
    license_file = source_root / 'LICENSE'
    if not license_file.is_file():
        raise ValueError(f'upstream license missing at {license_file}')
    if output.exists() and not overwrite:
        raise FileExistsError(f'{output} exists; pass --overwrite to replace it')
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='micyou-decky-package-') as temporary:
        plugin = Path(temporary) / PLUGIN
        (plugin / 'plugin').mkdir(parents=True)
        (plugin / 'dist').mkdir()
        (plugin / 'bin').mkdir()
        (plugin / 'lib/micyou').mkdir(parents=True)
        for name in required_repo:
            shutil.copy2(root / name, plugin / name)
        shutil.copy2(license_file, plugin / 'LICENSE')
        shutil.copy2(cli, plugin / 'bin/micyou-cli')
        (plugin / 'bin/micyou-cli').chmod(0o755)
        for rel in REQUIRED_RESOURCES:
            target = plugin / 'lib/micyou/resources' / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resources / rel, target)
        readme = '''# Decky Mobile Mic (private developer package)\n\nInstalls the Decky wrapper and existing MicYou CLI; no separate MicYou desktop app or Desktop Mode setup is needed. In Decky, enable Developer Mode and install this ZIP as a local plugin package.\n\nOpen the plugin, choose MicYou app or Phone browser, and start the server. MicYou app shows LAN connection details; Phone browser shows an HTTPS URL/QR for the browser client. A running process does not prove a phone is connected or audio is audible.\n\n## Privacy and network\n\nMicYou app exposes the upstream LAN service; this wrapper adds no authentication or encryption. Use only on a trusted LAN. Phone browser uses upstream HTTPS; browser certificate trust and microphone permission are device/browser decisions. This wrapper adds no telemetry.\n\n## Provenance\n\nSee `SOURCE.json` for the upstream tag/commit, official AppImage URL/digest, extracted CLI/resource hashes, and the wrapper source commit and file hashes. The full desktop AppImage is not included.\n'''
        (plugin / 'README.md').write_text(readme, encoding='utf-8')
        extracted = lock['appImageExtractedFiles']
        wrapper_files = {name: sha(root / name) for name in (*required_repo, 'scripts/package-developer-zip.py')}
        wrapper_files['generated/README.md'] = hashlib.sha256(readme.encode('utf-8')).hexdigest()
        wrapper_source = {
            'git_commit': subprocess.check_output(
                ['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True
            ).strip(),
            'working_tree_dirty': bool(subprocess.check_output(
                ['git', '-C', str(root), 'status', '--porcelain', '--untracked-files=no'], text=True
            ).strip()),
            'files_sha256': wrapper_files,
        }
        manifest = {
            'upstream_repository': lock['upstream']['repository'],
            'upstream_tag': lock['upstream']['tag'],
            'source_commit': lock['upstream']['commit'],
            'appimage_url': lock['appImageArtifact']['url'],
            'appimage_sha256': lock['appImageArtifact']['sha256'],
            'extracted_cli_sha256': extracted['usr/bin/micyou-cli']['sha256'],
            'upstream_license_sha256': sha(license_file),
            'resource_sha256': {rel: extracted[f'usr/lib/micyou/resources/{rel}']['sha256']
                                for rel in REQUIRED_RESOURCES},
            'wrapper_source': wrapper_source,
            'note': 'CLI/resources extracted from official AppImage; full GUI AppImage excluded.',
        }
        (plugin / 'SOURCE.json').write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n', encoding='utf-8')

        # Write beside target, then atomically publish. Hard-link refuses races/overwrite.
        fd, temporary_zip = tempfile.mkstemp(prefix=f'.{output.name}.', suffix='.tmp', dir=output.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(temporary_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                for path in sorted(plugin.rglob('*')):
                    if path.is_file():
                        name = f'{PLUGIN}/{path.relative_to(plugin).as_posix()}'
                        info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                        info.compress_type = zipfile.ZIP_DEFLATED
                        mode = 0o755 if path.name == 'micyou-cli' else 0o644
                        info.external_attr = ((stat.S_IFREG | mode) << 16)
                        archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            with zipfile.ZipFile(temporary_zip) as archive:
                names = archive.namelist()
                roots = {name.split('/', 1)[0] for name in names}
                required = {f'{PLUGIN}/{name}' for name in (
                    'main.py', 'plugin/main.py', 'plugin.json', 'package.json', 'README.md', 'LICENSE',
                    'SOURCE.json', 'dist/index.js', 'bin/micyou-cli',
                    'lib/micyou/resources/alsa/micyou-pipewire.conf',
                    'lib/micyou/resources/LICENSE-PureVox.txt',
                    'lib/micyou/resources/LICENSE-AEC7.txt',
                    'lib/micyou/resources/LICENSE-SteamAudio.txt')}
                if roots != {PLUGIN} or required != set(names) or len(names) != len(required):
                    raise ValueError('bad archive layout: expected exactly the allowlisted files')
                checksums = {**{name: wrapper_files[name] for name in required_repo},
                             'README.md': wrapper_files['generated/README.md'],
                             'LICENSE': manifest['upstream_license_sha256'],
                             'bin/micyou-cli': manifest['extracted_cli_sha256'],
                             **{f'lib/micyou/resources/{rel}': digest
                                for rel, digest in manifest['resource_sha256'].items()}}
                for name, digest in checksums.items():
                    if hashlib.sha256(archive.read(f'{PLUGIN}/{name}')).hexdigest() != digest:
                        raise ValueError(f'archive digest mismatch: {name}')
                mode = (archive.getinfo(f'{PLUGIN}/bin/micyou-cli').external_attr >> 16) & 0o777
                if not mode & 0o111:
                    raise ValueError(f'CLI not executable in ZIP: {oct(mode)}')
                if any('AppImage' in name or 'node_modules/' in name for name in names):
                    raise ValueError('unexpected AppImage or node_modules content')
            if overwrite:
                os.replace(temporary_zip, output)
            else:
                os.link(temporary_zip, output)
            print(f'ZIP={output}\nSHA256={sha(output)}\nBYTES={output.stat().st_size}')
            print(f'ROOTS={[PLUGIN]} ENTRY_COUNT={len(names)} CLI_MODE={oct(mode)} LAYOUT=PASS')
            print('FILES=' + ','.join(names))
        finally:
            Path(temporary_zip).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--appdir', required=True, help='AppImage extracted root (contains usr/bin and usr/lib)')
    parser.add_argument('--source-root', required=True, help='local upstream source checkout pinned by artifact lock')
    parser.add_argument('--output', required=True, help='destination ZIP path')
    parser.add_argument('--overwrite', action='store_true', help='atomically replace an existing output ZIP')
    args = parser.parse_args()
    build(Path(__file__).resolve().parents[1], args.appdir, args.source_root, args.output, args.overwrite)

if __name__ == '__main__':
    main()
