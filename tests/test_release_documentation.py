"""Offline release documentation and package-input contracts."""
import importlib
import json
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
package = importlib.import_module('package-plugin')
sys.path.pop(0)


def anchors(text):
    seen, result = {}, set()
    for heading in re.findall(r'^#{1,6}\s+(.+)$', text, re.M):
        slug = re.sub(r'[^\w\- ]', '', heading.lower().replace('`', ''))
        slug = slug.replace(' ', '-')
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        result.add(f'{slug}-{count}' if count else slug)
    return result


class ReleaseDocumentationTests(unittest.TestCase):
    def test_internal_markdown_links_and_anchors(self):
        docs = list(ROOT.glob('*.md')) + list((ROOT / 'docs').glob('*.md'))
        for path in docs:
            text = path.read_text()
            for link in re.findall(r'!?\[[^\]]*\]\(([^\s)]+)\)', text):
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                target = path.parent / unquote(url.path) if url.path else path
                with self.subTest(document=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue(target.is_file(), f'Missing document: {link}')
                    if target.is_file() and url.fragment and target.suffix == '.md':
                        self.assertIn(unquote(url.fragment), anchors(target.read_text()))

    def test_regular_release_metadata_and_required_sources(self):
        version = json.loads((ROOT / 'package.json').read_text())['version']
        self.assertEqual(version, '0.1.1')
        self.assertIn('v0.1.0 — Initial public release', (ROOT / 'CHANGELOG.md').read_text())
        self.assertIn('v0.1.1 — Bazzite/Btrfs setup fix', (ROOT / 'CHANGELOG.md').read_text())
        self.assertEqual(package.validate_package_version(version, 'v0.1.1'), version)
        for name in ('README.md', 'docs/user-guide.md', 'docs/release-notes.md',
                     'docs/development.md', 'docs/releasing.md'):
            text = (ROOT / name).read_text()
            with self.subTest(document=name):
                self.assertIn(f'decky-mobile-mic-v{version}.zip', text)
                self.assertNotIn('decky-mobile-mic-v0.1.0.zip', text)
        compatibility = (ROOT / 'docs/compatibility.md').read_text()
        self.assertIn('## Acceptance of the exact 0.1.1 ZIP', compatibility)
        self.assertIn('not hardware\nacceptance of the 0.1.1 ZIP', compatibility)
        self.assertIn('The v0.1.0 release is excluded from historical deletion',
                      (ROOT / 'docs/releasing.md').read_text())
        for name in package.WRAPPER:
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertEqual(json.loads((ROOT / 'plugin.json').read_text())['name'], 'Decky Mobile Mic')

    def test_public_readme_is_explicit_about_ai_safety_and_install_asset(self):
        readme = (ROOT / 'README.md').read_text()
        for phrase in ('substantial AI assistance', 'OpenCode', 'Hermes Agent',
                       'not a quality guarantee', 'not authenticated', 'unencrypted',
                       'decky-mobile-mic-v0.1.1.zip', 'Source code (zip)', 'Bazzite desktop'):
            self.assertIn(phrase, readme)
        for path in (ROOT / 'README.md', ROOT / 'docs/user-guide.md', ROOT / 'docs/release-notes.md'):
            self.assertNotRegex(path.read_text(), r'(?i)experimental alpha|v0\.1\.0-alpha')


if __name__ == '__main__':
    unittest.main()
