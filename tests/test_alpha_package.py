import hashlib
import importlib
import json
import stat
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
alpha = importlib.import_module('assemble-alpha')
kit = importlib.import_module('package-alpha-kit')
sys.path.pop(0)


def descriptor(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


class AlphaAssemblyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / 'official.AppImage'
        self.output = self.root / 'personal.zip'
        header = bytearray(128)
        header[:6] = b'\x7fELF\x02\x01'
        header[8:11] = b'AI\x02'
        struct.pack_into('<Q', header, 40, 64)
        struct.pack_into('<HH', header, 58, 64, 1)
        payload = bytes(header) + b'hsqs'
        self.image.write_bytes(payload)
        self.native = {path: f'fixture:{path}'.encode() for path in alpha.NATIVE}
        lock = {'upstream': {'tag': 'fixture'}, 'appImageArtifact': descriptor(payload),
                'appImageExtractedFiles': {path: descriptor(data) for path, data in self.native.items()}}
        for path in alpha.WRAPPER + tuple(f'licenses/{notice}' for notice in alpha.NOTICES):
            self.write(path, b'wrapper fixture')
        self.write('KIT-SOURCE.json', b'{"private_preview":true}')
        self.write('upstream/artifact-lock.json', json.dumps(lock).encode())
        uid = patch.object(alpha.os, 'geteuid', return_value=1000)
        uid.start()
        self.addCleanup(uid.stop)
        tool = patch.object(alpha.shutil, 'which', return_value='/trusted/unsquashfs')
        tool.start()
        self.addCleanup(tool.stop)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def fake_extract(self, args, *, check):
        self.assertTrue(check)
        self.assertEqual(args[:7], ['/trusted/unsquashfs', '-no-progress', '-no-xattrs', '-strict-errors', '-o', '128', '-d'])
        self.assertEqual(args[9:], list(alpha.NATIVE))
        self.assertEqual(Path(args[8]).read_bytes(), self.image.read_bytes())
        self.assertNotEqual(Path(args[8]), self.image)
        for name, data in self.native.items():
            path = Path(args[7]) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def test_exact_allowlist_with_modes_and_notice_preservation(self):
        with patch.object(alpha.subprocess, 'run', side_effect=self.fake_extract) as run:
            alpha.assemble(self.root, self.image, self.output)
            run.assert_called_once()
        with zipfile.ZipFile(self.output) as archive:
            prefix = f'{alpha.PLUGIN}/'
            expected = (*alpha.WRAPPER, *alpha.NATIVE.values(), 'SOURCE.json',
                        *(f'licenses/{notice}' for notice in alpha.NOTICES))
            self.assertCountEqual(archive.namelist(), [prefix + path for path in expected])
            for name, dest in alpha.NATIVE.items():
                info = archive.getinfo(prefix + dest)
                self.assertEqual(archive.read(info), self.native[name])
                raw_mode = info.external_attr >> 16
                self.assertTrue(stat.S_ISREG(raw_mode))
                self.assertEqual(stat.S_IMODE(raw_mode), 0o755 if name == alpha.CLI else 0o644)

    def test_reject_same_size_wrong_image_before_extractor_runs(self):
        self.image.write_bytes(self.image.read_bytes()[:-1] + b'!')
        with patch.object(alpha.subprocess, 'run') as run, self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            alpha.assemble(self.root, self.image, self.output)
        run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_reject_wrong_extracted_cli_even_if_extractor_succeeds(self):
        self.native[alpha.CLI] = b'!' + self.native[alpha.CLI][1:]
        with patch.object(alpha.subprocess, 'run', side_effect=self.fake_extract), self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            alpha.assemble(self.root, self.image, self.output)
        self.assertFalse(self.output.exists())

    def test_reject_symlinked_resource_directory(self):
        def extract_with_symlink(args, *, check):
            self.fake_extract(args, check=check)
            resources = Path(args[7]) / 'usr/lib/micyou/resources'
            resources.rename(self.root / 'real-resources')
            resources.symlink_to(self.root / 'real-resources', target_is_directory=True)
        with patch.object(alpha.subprocess, 'run', side_effect=extract_with_symlink), self.assertRaisesRegex(ValueError, 'regular file'):
            alpha.assemble(self.root, self.image, self.output)
        self.assertFalse(self.output.exists())

    def test_refuse_root_and_existing_zip(self):
        with patch.object(alpha.os, 'geteuid', return_value=0), self.assertRaisesRegex(ValueError, 'without sudo'):
            alpha.assemble(self.root, self.image, self.output)
        self.output.write_bytes(b'keep')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            alpha.assemble(self.root, self.image, self.output)
        self.assertEqual(self.output.read_bytes(), b'keep')

    def test_release_kit_refuses_unlicensed_checkout(self):
        with patch.object(kit, 'git', return_value=b''), patch.object(kit.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'tracked wrapper LICENSE'):
                kit.build(self.root, self.root, self.root, self.output, preview=False)
        self.assertFalse(self.output.exists())
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
