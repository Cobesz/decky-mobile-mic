import hashlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/package-developer-zip.py'
spec = importlib.util.spec_from_file_location('package_zip', SCRIPT)
package_zip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_zip)

CLI = 'usr/bin/micyou-cli'
RESOURCES = 'usr/lib/micyou/resources'
APPDIR_FILES = {
    CLI: b'fixture CLI, not an executable',
    f'{RESOURCES}/alsa/micyou-pipewire.conf': b'fixture config',
    f'{RESOURCES}/LICENSE-PureVox.txt': b'fixture PureVox notice',
    f'{RESOURCES}/LICENSE-AEC7.txt': b'fixture AEC7 notice',
    f'{RESOURCES}/LICENSE-SteamAudio.txt': b'fixture SteamAudio notice',
}
WRAPPER_FILES = {
    'main.py': b'# wrapper fixture\n',
    'plugin/main.py': b'# plugin fixture\n',
    'plugin.json': b'{"name":"fixture"}\n',
    'package.json': b'{"name":"fixture"}\n',
    'dist/index.js': b'// build fixture\n',
    'scripts/package-developer-zip.py': SCRIPT.read_bytes(),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_files(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class PackageBuilderFixtureTests(unittest.TestCase):
    """Offline contract tests; these do not verify or run a real MicYou binary."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        temp = Path(temporary.name)
        self.appdir = temp / 'appdir'
        self.source = temp / 'upstream'
        self.root = temp / 'wrapper'
        self.output = temp / 'out.zip'
        self.lock_path = self.root / 'upstream/artifact-lock.json'
        self.license = b'fixture upstream license\n'
        write_files(self.appdir, APPDIR_FILES)
        write_files(self.source, {'LICENSE': self.license})
        write_files(self.root, WRAPPER_FILES)
        self.source_commit = self.init_repo(self.source)
        self.git(self.source, 'tag', 'v0.0.0-fixture')
        self.lock = {
            'upstream': {
                'repository': 'https://example.invalid/fixture',
                'commit': self.source_commit,
                'tag': 'v0.0.0-fixture',
            },
            'appImageArtifact': {
                'url': 'https://example.invalid/fixture.AppImage',
                'sha256': digest(b'fixture AppImage'),
            },
            'appImageExtractedFiles': {
                name: {'bytes': len(data), 'sha256': digest(data)}
                for name, data in APPDIR_FILES.items()
            },
        }
        write_files(self.root, {'upstream/artifact-lock.json': json.dumps(self.lock).encode()})
        self.wrapper_commit = self.init_repo(self.root)

    def git(self, root, *args):
        env = {
            **os.environ,
            'GIT_CONFIG_GLOBAL': os.devnull,
            'GIT_CONFIG_NOSYSTEM': '1',
            'GIT_DEFAULT_HASH': 'sha1',
            'GIT_AUTHOR_NAME': 'Fixture',
            'GIT_AUTHOR_EMAIL': 'fixture@example.invalid',
            'GIT_AUTHOR_DATE': '2020-01-01T00:00:00Z',
            'GIT_COMMITTER_NAME': 'Fixture',
            'GIT_COMMITTER_EMAIL': 'fixture@example.invalid',
            'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z',
        }
        return subprocess.check_output(
            ['git', '-C', str(root), '-c', 'user.name=Fixture',
             '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgSign=false', *args],
            text=True, env=env,
        ).strip()

    def init_repo(self, root):
        self.git(root, 'init', '--quiet', '--template=')
        self.git(root, 'add', '--all')
        self.git(root, 'commit', '--quiet', '-m', 'Fixture inputs')
        return self.git(root, 'rev-parse', 'HEAD')

    def verify_inputs(self):
        return package_zip.load_and_verify_lock(self.appdir, self.source, self.lock_path)

    def build(self, output=None, **kwargs):
        package_zip.build(self.root, self.appdir, self.source, output or self.output, **kwargs)

    def test_locked_fixture_inputs_validate_and_paths_are_explicit(self):
        self.assertEqual(self.verify_inputs(), (self.lock, self.appdir / CLI, self.appdir / RESOURCES))

    def test_modified_cli_is_rejected(self):
        (self.appdir / CLI).write_bytes(b'changed CLI')
        with self.assertRaisesRegex(ValueError, 'CLI.*digest mismatch'):
            self.build()
        self.assertFalse(self.output.exists())

    def test_missing_resource_is_rejected(self):
        (self.appdir / RESOURCES / 'LICENSE-AEC7.txt').unlink()
        with self.assertRaisesRegex(ValueError, 'resource.*LICENSE-AEC7.txt'):
            self.build()
        self.assertFalse(self.output.exists())

    def test_unlisted_resource_is_not_packaged(self):
        write_files(self.appdir, {f'{RESOURCES}/extra.txt': b'not part of the package'})
        self.build()
        with zipfile.ZipFile(self.output) as archive:
            self.assertFalse(any(name.endswith('/extra.txt') for name in archive.namelist()))

    def test_required_resource_symlink_is_rejected_even_with_matching_bytes(self):
        resource = self.appdir / RESOURCES / 'LICENSE-AEC7.txt'
        copy = self.appdir / 'outside-resources.txt'
        copy.write_bytes(resource.read_bytes())
        resource.unlink()
        resource.symlink_to(copy)
        with self.assertRaisesRegex(ValueError, 'resource.*LICENSE-AEC7.txt'):
            self.build()
        self.assertFalse(self.output.exists())

    def test_source_head_mismatch_is_rejected(self):
        self.git(self.source, 'commit', '--quiet', '--allow-empty', '-m', 'Different HEAD')
        with self.assertRaisesRegex(ValueError, 'upstream HEAD mismatch'):
            self.verify_inputs()

    def test_tag_pointing_to_another_commit_is_rejected(self):
        self.git(self.source, 'commit', '--quiet', '--allow-empty', '-m', 'Different tag target')
        self.git(self.source, 'tag', '--force', 'v0.0.0-fixture')
        self.git(self.source, 'checkout', '--quiet', '--detach', self.source_commit)
        with self.assertRaisesRegex(ValueError, 'tag .* does not resolve to locked commit'):
            self.verify_inputs()

    def test_existing_output_refused_and_explicit_overwrite_is_atomic(self):
        self.output.write_bytes(b'preserve-me')
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(self.output.read_bytes(), b'preserve-me')
        # The old inode still has the original bytes after atomic replacement.
        with self.output.open('rb') as previous:
            self.build(overwrite=True)
            self.assertEqual(previous.read(), b'preserve-me')
        self.assertTrue(zipfile.is_zipfile(self.output))

    def test_fixture_zip_layout_provenance_and_determinism(self):
        self.build()
        rebuilt = self.output.with_name('rebuilt.zip')
        self.build(output=rebuilt)
        self.assertEqual(self.output.read_bytes(), rebuilt.read_bytes())

        expected = {name: data for name, data in WRAPPER_FILES.items() if not name.startswith('scripts/')}
        expected['LICENSE'] = self.license
        expected['bin/micyou-cli'] = APPDIR_FILES[CLI]
        expected.update({name.removeprefix('usr/'): data for name, data in APPDIR_FILES.items() if name != CLI})
        prefix = 'micyou-decky/'
        with zipfile.ZipFile(self.output) as archive:
            self.assertCountEqual(archive.namelist(), [prefix + name for name in (*expected, 'README.md', 'SOURCE.json')])
            for name, data in expected.items():
                self.assertEqual(archive.read(prefix + name), data, name)
            mode = (archive.getinfo(prefix + 'bin/micyou-cli').external_attr >> 16) & 0o777
            self.assertEqual(mode, 0o755)
            manifest = json.loads(archive.read(prefix + 'SOURCE.json'))
            self.assertEqual(manifest['source_commit'], self.source_commit)
            self.assertEqual(manifest['extracted_cli_sha256'], digest(APPDIR_FILES[CLI]))
            self.assertEqual(manifest['wrapper_source'], {
                'git_commit': self.wrapper_commit,
                'working_tree_dirty': False,
                'files_sha256': {
                    **{name: digest(data) for name, data in WRAPPER_FILES.items()},
                    'generated/README.md': digest(archive.read(prefix + 'README.md')),
                },
            })


if __name__ == '__main__':
    unittest.main()
