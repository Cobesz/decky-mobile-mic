"""Offline contracts for timeless product documentation and release inputs."""
import ast
import importlib
import json
import re
import struct
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
package = importlib.import_module('package-plugin')
sys.path.pop(0)
LATEST = 'https://github.com/Cobesz/decky-mobile-mic/releases/latest'


def anchors(text):
    seen, result = {}, set()
    for heading in re.findall(r'^#{1,6}\s+(.+)$', text, re.M):
        slug = re.sub(r'[^\w\- ]', '', heading.lower().replace('`', ''))
        slug = slug.replace(' ', '-')
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        result.add(f'{slug}-{count}' if count else slug)
    return result


def documents():
    return (list(ROOT.glob('*.md')) + list((ROOT / 'docs').rglob('*.md'))
            + list((ROOT / '.github').rglob('*.md')))


class ReleaseDocumentationTests(unittest.TestCase):
    def test_internal_markdown_links_and_anchors(self):
        for path in documents():
            for link in re.findall(r'!?\[[^\]]*\]\(([^\s)]+)\)', path.read_text()):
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
        self.assertRegex(version, r'^\d+\.\d+\.\d+$')
        self.assertEqual(package.validate_package_version(version, f'v{version}'), version)
        changelog = (ROOT / 'CHANGELOG.md').read_text()
        self.assertIn(f'v{version}', changelog)
        self.assertIn('v0.1.0 — Initial public release', changelog)
        self.assertIn('v0.1.1 — Bazzite/Btrfs setup fix', changelog)
        for name in package.WRAPPER:
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertEqual(json.loads((ROOT / 'plugin.json').read_text())['name'], 'Decky Mobile Mic')

    def test_general_documentation_is_timeless_and_uses_the_published_release(self):
        for path in documents():
            if path.name in ('CHANGELOG.md', 'release-notes.md', 'THIRD_PARTY_NOTICES.md'):
                continue
            with self.subTest(document=str(path.relative_to(ROOT))):
                text = path.read_text()
                self.assertNotRegex(text, r'\bv?0\.\d+\.\d+(?:-alpha[^\s]*)?\b')
                self.assertNotRegex(text, r'decky-mobile-mic-v\d[^\s`)]*\.zip')
                self.assertNotRegex(text, r'(?i)maintainer reports|isolated.*diagnostic|new.*ZIP.*(?:has not|not yet).*acceptance')
        for name in ('README.md', 'docs/user-guide.md'):
            text = (ROOT / name).read_text()
            self.assertIn(LATEST, text)
            self.assertIn('Assets', text)
            self.assertIn('Source code', text)
        readme = (ROOT / 'README.md').read_text()
        self.assertIn('Developer mode', readme)
        self.assertIn('Ready', readme)
        self.assertRegex(readme, r'(?i)not.*Decky Store')

    def test_primary_presentation_has_no_compatibility_section_or_internal_reports(self):
        for name in ('README.md', 'docs/release-notes.md'):
            text = (ROOT / name).read_text()
            with self.subTest(document=name):
                self.assertNotRegex(text, r'(?im)^#{1,6}\s+Compatibility\b')
                self.assertNotRegex(text, r'(?i)hardware acceptance|inode|directory handle|internal gate|audit result')

    def test_readme_keeps_explicit_ai_responsibility_credits_and_safety(self):
        text = (ROOT / 'README.md').read_text()
        for phrase in ('AI assistance', 'OpenCode', 'maintainer', 'MicYou', 'SteamDeckHomebrew',
                       'LICENSE', 'THIRD_PARTY_NOTICES.md', 'SECURITY.md'):
            self.assertIn(phrase, text)
        self.assertRegex(text.lower(), r'substantial.*ai assistance')
        self.assertIn('unencrypted', text)
        self.assertRegex(text, r'not authenticated|no.*authentication')

    def test_central_guide_preserves_network_privacy_and_real_requirements(self):
        text = (ROOT / 'docs/user-guide.md').read_text().lower()
        for phrase in ('trusted', 'authenticat', 'unencrypted', 'self-signed', 'internet',
                       'history', 'off by default', 'record', 'microphone'):
            self.assertIn(phrase, text)
        requirements = text + (ROOT / 'docs/compatibility.md').read_text().lower()
        for phrase in ('glibc', '2.43', 'x86-64', 'pipewire', 'pulse', 'alsa'):
            self.assertIn(phrase, requirements)
        self.assertIn('private', (ROOT / 'SECURITY.md').read_text().lower())

    def test_public_connection_labels_and_generated_readme_are_consistent(self):
        paths = documents() + [ROOT / 'src/index.tsx', ROOT / '.github/ISSUE_TEMPLATE/bug_report.yml']
        for path in paths:
            if path.name == 'CHANGELOG.md':  # Historical entries stay historical.
                continue
            with self.subTest(document=str(path.relative_to(ROOT))):
                self.assertNotRegex(path.read_text(), r'MicYou app\s*/\s*Wi-Fi|Phone browser\s*/\s*Web')
        source = (ROOT / 'src/index.tsx').read_text()
        for label in ('MicYou app', 'Phone browser',
                      'Use only on trusted local networks. Connections are not authenticated.'):
            self.assertIn(label, source)
        issue = (ROOT / '.github/ISSUE_TEMPLATE/bug_report.yml').read_text()
        self.assertIn('- MicYou app\n', issue)
        self.assertIn('- Phone browser\n', issue)
        tree = ast.parse((ROOT / 'scripts/package-developer-zip.py').read_text())
        generated = next(node.value.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == 'readme' for t in node.targets))
        self.assertIn('MicYou app or Phone browser', generated)
        self.assertNotRegex(generated, r'Wi-Fi mode|Web \(mobile browser\)|Wi-Fi \(MicYou app\)')

    def test_patch_notes_are_short_and_do_not_duplicate_the_release_title(self):
        text = (ROOT / 'docs/release-notes.md').read_text()
        self.assertGreaterEqual(len(text.split()), 50)
        self.assertLessEqual(len(text.split()), 150)
        self.assertNotRegex(text, r'(?m)^#\s')
        for phrase in ('MicYou app', 'Phone browser', 'Assets', 'Decky Loader'):
            self.assertIn(phrase, text)

    def test_readme_has_feature_screenshots(self):
        readme = (ROOT / 'README.md').read_text()
        for name in ('phone-browser.png', 'micyou-app.png', 'ready.png'):
            path = ROOT / 'docs' / 'images' / name
            with self.subTest(image=name):
                self.assertIn(f'docs/images/{name}', readme)
                self.assertTrue(path.is_file(), name)
                self.assertGreater(path.stat().st_size, 10_000, name)
                data = path.read_bytes()
                self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n', name)
                self.assertEqual(struct.unpack('>II', data[16:24]), (760, 960), name)

    def test_readme_stays_concise_and_keeps_highlight_limit(self):
        readme = (ROOT / 'README.md').read_text()
        self.assertLessEqual(len(readme.split()), 800)
        highlights = readme.split('## Highlights', 1)[1].split('\n## ', 1)[0]
        self.assertLessEqual(len(re.findall(r'^- ', highlights, re.M)), 6)
        self.assertIn('synthetic', readme.lower())

    def test_security_workflows_and_dependency_automation_are_configured(self):
        workflows = ROOT / '.github' / 'workflows'
        codeql = (workflows / 'codeql.yml').read_text()
        for phrase in (
            'codeql-action/init@',
            'codeql-action/analyze@',
            'language: python',
            'language: javascript-typescript',
            'security-events: write',
            'schedule:',
            'pull_request:',
            'persist-credentials: false',
            "dependabot[bot]",
        ):
            with self.subTest(document='codeql.yml', phrase=phrase):
                self.assertIn(phrase, codeql)
        dependabot = (ROOT / '.github' / 'dependabot.yml').read_text()
        for phrase in (
            'package-ecosystem: "npm"',
            'package-ecosystem: "github-actions"',
            'directory: "/tests/e2e"',
            'npm-production-minor-patch',
            'npm-development-minor-patch',
            'e2e-development-minor-patch',
            'github-actions:',
        ):
            with self.subTest(document='dependabot.yml', phrase=phrase):
                self.assertIn(phrase, dependabot)
        automation = (workflows / 'dependabot.yml').read_text()
        for phrase in (
            'dependabot/fetch-metadata@',
            'security-release',
            'release-pending',
            'maintenance-release',
            'AUTOMATION_TOKEN',
            'pnpm-lock.yaml',
            'tests/e2e/package.json',
        ):
            with self.subTest(document='workflows/dependabot.yml', phrase=phrase):
                self.assertIn(phrase, automation)
        ci = (workflows / 'ci.yml').read_text()
        for phrase in (
            'scripts/check_release_scope.py',
            'fetch-depth: 0',
            'Validate release has plugin changes',
        ):
            with self.subTest(document='ci.yml', phrase=phrase):
                self.assertIn(phrase, ci)
        releasing = (ROOT / 'docs' / 'releasing.md').read_text()
        for phrase in (
            'AUTOMATION_TOKEN',
            'Secret scanning',
            'push protection',
            'Dependabot alerts',
            'Dependabot security updates',
            'Protection for `main`',
            'Unit tests, packaged browser E2E and release ZIP',
            'Allow auto-merge',
        ):
            with self.subTest(document='releasing.md', phrase=phrase):
                self.assertIn(phrase, releasing)
        development = (ROOT / 'docs' / 'development.md').read_text()
        for phrase in ('CodeQL', 'Dependabot', 'AUTOMATION_TOKEN', 'check_release_scope.py'):
            with self.subTest(document='development.md', phrase=phrase):
                self.assertIn(phrase, development)
        security = (ROOT / 'SECURITY.md').read_text().lower()
        for phrase in ('private', 'do not put vulnerability details', 'qr codes', 'ip addresses'):
            with self.subTest(document='SECURITY.md', phrase=phrase):
                self.assertIn(phrase, security)

    def test_workflow_actions_are_pinned_and_least_privilege(self):
        for path in (ROOT / '.github' / 'workflows').glob('*.yml'):
            text = path.read_text()
            with self.subTest(workflow=path.name):
                self.assertIn('permissions:', text)
                self.assertNotIn('pull_request_target', text)
                for line in text.splitlines():
                    match = re.match(r'^\s*uses:\s*(\S+)', line)
                    if match and not match.group(1).startswith('./'):
                        self.assertRegex(match.group(1), r'^[^@]+@[0-9a-f]{40}$')
                if 'actions/checkout@' in text:
                    self.assertIn('persist-credentials: false', text)

    def test_no_public_agent_instructions(self):
        for name in ('AGENTS.md', 'CLAUDE.md', 'GEMINI.md', '.cursorrules',
                     '.github/copilot-instructions.md', '.claude', '.cursor/rules'):
            self.assertFalse((ROOT / name).exists(), name)


if __name__ == '__main__':
    unittest.main()
