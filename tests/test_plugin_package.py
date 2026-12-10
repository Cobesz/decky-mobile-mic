import hashlib
import importlib
import json
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
package = importlib.import_module('package-plugin')
sys.path.pop(0)


class PluginPackageTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.zip = self.root / 'alpha.zip'
        self.commit = '1' * 40
        self.files = {name: name.encode() for name in package.WRAPPER}
        self.files.update({
            'plugin.json': b'{"name":"Decky Mobile Mic","api_version":1}',
            'vendor/decky-api/LICENSE': b'LGPL fixture',
            'vendor/decky-api/src/index.ts': b'typescript fixture',
            'vendor/decky-api/package.json': b'{"version":"1.1.3"}',
            'vendor/decky-api/pnpm-lock.yaml': b'lock fixture',
            'scripts/package-plugin.py': (ROOT / 'scripts/package-plugin.py').read_bytes(),
            package.UPSTREAM_LICENSE: b'GPL fixture',
            'dist/index.js': b'export default "original";',
            'dist/index.js.map': self.sourcemap('src/index.tsx'),
        })
        self.meta = {'schema_version': 1, 'wrapper_commit': self.commit,
                     'native_binaries_included': False, 'locally_relinked': False}

    def sourcemap(self, *sources):
        return json.dumps({'file': 'index.js', 'sources': sources}).encode()

    def archive_files(self, path):
        with zipfile.ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            files = {}
            for info in archive.infolist():
                root, name = info.filename.split('/', 1)
                self.assertEqual(root, 'micyou-decky')
                self.assertNotIn(name, files)
                self.assertTrue(stat.S_ISREG(info.external_attr >> 16))
                self.assertEqual(stat.S_IMODE(info.external_attr >> 16), 0o644)
                files[name] = archive.read(info)
        metadata = json.loads(files.pop(package.METADATA))
        self.assertEqual(metadata['files_sha256'], {name: hashlib.sha256(payload).hexdigest()
                                                    for name, payload in files.items()})
        return files, metadata

    def test_exact_native_free_layout_and_deterministic_zip(self):
        package.write_plugin(self.zip, self.files, self.meta)
        repeat = self.root / 'repeat.zip'
        package.write_plugin(repeat, dict(reversed(list(self.files.items()))), self.meta)
        self.assertEqual(repeat.read_bytes(), self.zip.read_bytes())
        files, meta = self.archive_files(self.zip)
        self.assertEqual(files, self.files)
        self.assertEqual(meta['wrapper_commit'], self.commit)
        self.assertFalse(meta['native_binaries_included'])
        for required in ('main.py', 'plugin/main.py', 'plugin/dependency.py', 'plugin/server_guardian.py', 'plugin.json', 'LICENSE',
                         'upstream/artifact-lock.json', 'src/index.tsx', 'tsconfig.json', 'rollup.config.js',
                         'pnpm-lock.yaml', 'docs/development.md', 'docs/user-guide.md', 'docs/compatibility.md',
                         'docs/releasing.md', 'CHANGELOG.md', 'THIRD_PARTY_NOTICES.md',
                         'CONTRIBUTING.md', 'SECURITY.md'):
            self.assertIn(required, files)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            package.write_plugin(self.zip, self.files, self.meta)
        self.assertEqual(repeat.read_bytes(), self.zip.read_bytes())

    def test_deckyhub_repository_identity_survives_packaging(self):
        expected = 'https://github.com/Cobesz/decky-mobile-mic'
        self.assertIn('package.json', package.WRAPPER)
        self.files['package.json'] = (ROOT / 'package.json').read_bytes()
        package.write_plugin(self.zip, self.files, self.meta)
        files, _ = self.archive_files(self.zip)
        metadata = json.loads(files['package.json'])
        self.assertEqual(metadata.get('repository'), expected)
        self.assertEqual(metadata['version'], json.loads((ROOT / 'package.json').read_text())['version'])

    def test_disallow_native_paths_and_unsafe_members(self):
        for name, payload in (('bin/micyou-cli', b'\x7fELF'),
                              ('vendor/decky-api/payload', b'\x7fELF'),
                              ('vendor/decky-api/runtime.AppImage', b'binary'),
                              ('vendor/decky-api/AGENTS.md', b'private'),
                              ('vendor/decky-api/../../private.json', b'private'),
                              ('/absolute', b'private')):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unexpected'):
                package.write_plugin(self.zip, {**self.files, name: payload}, self.meta)
            self.assertFalse(self.zip.exists())

    def test_only_committed_regular_files_and_no_ignored_inputs(self):
        (self.root / 'plugin').mkdir()
        (self.root / 'plugin/main.py').write_bytes(b'local untrusted file')
        (self.root / 'dist').mkdir()
        (self.root / 'dist/index.js').write_bytes(b'ignored stale build')
        (self.root / 'AGENTS.md').write_bytes(b'local instructions')
        ids = {f'{i:040x}': name for i, name in enumerate(package.WRAPPER, 1)}

        def git_fixture(root, command, *args):
            self.assertEqual(root, self.root)
            if command == 'rev-parse':
                return (self.commit + '\n').encode()
            if command == 'status':
                return b''
            if command == 'ls-tree':
                self.assertEqual(args, ('-rz', self.commit, '--', *package.WRAPPER))
                return b''.join(f'100644 blob {oid}\t{name}\0'.encode() for oid, name in ids.items())
            if command == 'cat-file':
                return self.files[ids[args[1]]]
            self.fail(f'unexpected git command: {command}')

        with patch.object(package, 'git', side_effect=git_fixture):
            tree = package.clean_wrapper(self.root, self.commit)
        self.assertEqual(tree, {name: self.files[name] for name in package.WRAPPER})
        with patch.object(package, 'git', side_effect=[self.commit.encode(), b' M README.md']):
            with self.assertRaisesRegex(ValueError, 'clean checkout'):
                package.clean_wrapper(self.root, self.commit)
        with patch.object(package, 'git', return_value=b'0' * 40):
            with self.assertRaisesRegex(ValueError, 'match checkout HEAD'):
                package.clean_wrapper(self.root, self.commit)
        with patch.object(package, 'git') as git:
            with self.assertRaisesRegex(ValueError, 'full reviewed Git commit'):
                package.clean_wrapper(self.root, 'HEAD')
            git.assert_not_called()
        with patch.object(package, 'git', side_effect=[self.commit.encode(), b'', b'']):
            with self.assertRaisesRegex(ValueError, 'Missing committed inputs'):
                package.clean_wrapper(self.root, self.commit)
        symlink = b'120000 blob ' + (b'0' * 40) + b'\tplugin/main.py\0'
        with patch.object(package, 'git', side_effect=[self.commit.encode(), b'', symlink]):
            with self.assertRaisesRegex(ValueError, 'committed regular file'):
                package.clean_wrapper(self.root, self.commit)

    def test_regular_release_and_tag_version_match(self):
        for version in ('0.1.0', '1.2.3', '0.1.0-alpha.7'):
            self.assertEqual(package.validate_package_version(version, f'v{version}'), version)
        for version in ('01.1.0', '0.1', '0.1.0 ', 'v0.1.0', '0.1.0/../x', None):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'requires a regular'):
                package.validate_package_version(version)
        with self.assertRaisesRegex(ValueError, 'match the package version'):
            package.validate_package_version('0.1.0', 'v0.1.1')
        # Reject a mismatched tag before upstream reads or any npm build.
        with patch.object(package, 'git') as git, patch.object(package.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'match the package version'):
                package.build_tree({'package.json': b'{"version":"0.1.0"}'},
                                   self.commit, self.root, self.root, self.zip, 'v0.1.1')
            git.assert_not_called()
            run.assert_not_called()
        self.assertFalse(self.zip.exists())

    def test_release_tag_validation_and_provenance(self):
        for tag in ('v0.1.0-alpha.7', 'v1.2.3', 'v0.1.0-alpha.7.rc.1'):
            self.assertEqual(package.validate_release_tag(tag), tag)
        for tag in ('0.1.0-alpha.7', 'v0.1.0 alpha.7', 'v' + 'a' * 64, 'v/../../x'):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, 'Invalid release tag'):
                package.validate_release_tag(tag)
        meta = {**self.meta, 'release_tag': 'v0.1.0-alpha.7'}
        package.write_plugin(self.zip, self.files, meta)
        _, archived = self.archive_files(self.zip)
        self.assertEqual(archived['release_tag'], 'v0.1.0-alpha.7')

    def test_relink_cli_from_extracted_zip_uses_only_new_frontend(self):
        package.write_plugin(self.zip, self.files, self.meta)
        with zipfile.ZipFile(self.zip) as archive:
            archive.extractall(self.root / 'unpacked')
        source = self.root / 'unpacked' / package.PLUGIN

        new_frontend = b'export default "modified library marker";'
        new_map = self.sourcemap('decky://decky/plugin/Decky%20Mobile%20Mic/vendor/decky-api/dist/index.js')
        (source / 'dist/index.js').write_bytes(new_frontend)
        (source / 'dist/index.js.map').write_bytes(new_map)
        (source / 'upstream/artifact-lock.json').write_bytes(b'untrusted local mutation')
        output = self.root / 'relinked.zip'
        subprocess.run([sys.executable, str(source / 'scripts/package-plugin.py'), '--relink-from', str(self.zip),
                        '--relinked-dist', 'dist', '--output', str(output)], cwd=source, check=True, capture_output=True)
        files, meta = self.archive_files(output)
        self.assertEqual(files, {**self.files, 'dist/index.js': new_frontend, 'dist/index.js.map': new_map})
        self.assertTrue(meta['locally_relinked'])
        self.assertEqual(meta['original_dist_sha256'], hashlib.sha256(self.files['dist/index.js']).hexdigest())

    def test_relink_rejects_tampered_original_or_local_paths(self):
        dist = self.root / 'dist'
        dist.mkdir()
        (dist / 'index.js').write_bytes(b'compiled bundle')
        (dist / 'index.js.map').write_bytes(self.sourcemap('/host/private/index.tsx'))
        package.write_plugin(self.zip, self.files, self.meta)
        with self.assertRaisesRegex(ValueError, 'absolute or nonportable'):
            package.relink(self.zip, dist, self.root / 'relinked.zip')
        with zipfile.ZipFile(self.zip, 'a') as archive:
            archive.writestr('other-root/settings.json', b'invalid file')
        with self.assertRaisesRegex(ValueError, 'layout'):
            package.relink(self.zip, dist, self.root / 'relinked.zip')


if __name__ == '__main__':
    unittest.main()
