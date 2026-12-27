"""Regression tests for the fail-closed packaged-browser report gate."""

import runpy
import unittest
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/ci-verify-browser-report.py'))['verify']


def project(name, actual='passed', outcome='expected', expected='passed'):
    return {'projectName': name, 'status': outcome, 'expectedStatus': expected,
            'results': [{'status': actual}]}


def report(*tests, errors=()):
    return {'errors': list(errors), 'suites': [{'suites': [{'specs': [{'title': 'scan QR', 'tests': tests}]}]}]}


class BrowserReportTests(unittest.TestCase):
    def test_requires_both_browsers_to_run_and_pass(self):
        self.assertEqual(verify(report(project('chromium'), project('mobile-webkit'))),
                         ['chromium', 'mobile-webkit'])
        for tests in [[], [project('chromium')], [project('chromium'), project('other')]]:
            with self.subTest(tests=tests), self.assertRaisesRegex(ValueError, 'Required projects did not run'):
                verify(report(*tests))

    def test_rejects_skipped_failed_expected_failure_retried_and_global_error(self):
        chromium = project('chromium')
        retry = project('mobile-webkit', outcome='flaky')
        retry['results'].insert(0, {'status': 'failed'})
        for test in [project('mobile-webkit', 'skipped', 'skipped', 'skipped'),
                     project('mobile-webkit', 'failed', 'unexpected'),
                     project('mobile-webkit', 'failed', 'expected', 'failed'), retry]:
            with self.subTest(test=test), self.assertRaisesRegex(ValueError, 'did not pass'):
                verify(report(chromium, test))
        with self.assertRaisesRegex(ValueError, 'global errors'):
            verify(report(chromium, project('mobile-webkit'), errors=[{'message': 'fixture failed'}]))
