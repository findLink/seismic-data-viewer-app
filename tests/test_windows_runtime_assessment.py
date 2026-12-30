"""The reviewed Windows runtime assessment must fail closed on new evidence."""
import copy
import importlib
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
LICENSE_SHA = '886a0ead2d89030ee62dbff52b04e47ab91998341295bb9c56fb952b4e081c7a'
CRT_SHA = 'd5e4d9a3e835fa679450145d6a7d94e36573a509317111904d9b3712c30d9066'


class WindowsRuntimeAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module('scripts.release.windows_runtime')
        self.catalog = {
            'schema_version': 1, 'catalog_id': 'test-reviewed-runtime',
            'architecture': 'x64',
            'python_license': {'source_relative': 'LICENSE.txt', 'bytes': 25066,
                               'sha256': LICENSE_SHA},
            'required_staged_paths': ['_internal/VCRUNTIME140.dll'],
            'runtime_files': [{
                'staged_path': '_internal/VCRUNTIME140.dll', 'sha256': CRT_SHA,
                'source_kind': 'managed-python', 'source_relative': 'vcruntime140.dll',
                'file_version': '14.44.35211.0',
                'provenance_urls': ['https://github.com/astral-sh/python-build-standalone/releases/tag/20261003'],
            }],
        }
        self.evidence = {
            'schema_version': 1, 'platform': 'win32',
            'source_roots': [{'label': 'managed-python', 'path': r'C:\managed-python'}],
            'notices': [{'source_relative': 'LICENSE.txt', 'bytes': 25066,
                         'sha256': LICENSE_SHA, 'copied_path': 'notices/managed-python/LICENSE.txt'}],
            'microsoft_runtime_dlls': [{
                'path': '_internal/VCRUNTIME140.dll', 'sha256': CRT_SHA,
                'source_matches': [{
                    'path': r'C:\managed-python\vcruntime140.dll',
                    'source_root': 'managed-python', 'source_relative': 'vcruntime140.dll',
                    'sha256': CRT_SHA, 'matches_sha256': True,
                }],
                'pe': {'architecture': 'x64', 'file_version': '14.44.35211.0'},
                'windows_metadata': {
                    'status': 'collected', 'file_version': '14.44.35211.0',
                    'product_version': '14.44.35211.0',
                    'authenticode': {'status': 'Valid', 'signer_subject': 'CN=Microsoft Corporation',
                                     'signer_thumbprint': '1234'},
                },
            }],
            'unresolved': [{'code': 'redistribution_chain_unverified',
                            'path': '_internal/VCRUNTIME140.dll'}],
        }
        self.terms = (ROOT/'release/legal/APPLICATION-TERMS.txt').read_text()

    def assess(self):
        return self.module.assess_windows_runtime(self.evidence, self.catalog, self.terms)

    def codes(self, result):
        return {row['code'] for row in result['errors']}

    def test_accepts_reviewed_bytes_and_component_scoped_terms_without_release_claim(self):
        result = self.assess()
        self.assertTrue(result['passed'], result['errors'])
        self.assertEqual(result['errors'], [])
        self.assertEqual(len(result['runtime_files']), 1)
        self.assertIn('conditional', result['scope'].lower())
        self.assertEqual(result['legal_clearance'], 'NOT_ASSESSED')
        self.assertNotIn('external_distribution_ready', result)
        self.assertIn('terms_sha256', result)
        self.assertEqual(self.evidence['unresolved'][0]['code'], 'redistribution_chain_unverified')

    def test_rejects_incomplete_changed_or_missing_actual_python_license(self):
        for change in ({'bytes': 100}, {'sha256': '0'*64}, {'text': 'generic license'}):
            with self.subTest(change=change):
                original = copy.deepcopy(self.evidence['notices'])
                self.evidence['notices'][0].update(change)
                self.assertIn('python_license_unreviewed', self.codes(self.assess()))
                self.evidence['notices'] = original
        self.evidence['notices'] = []
        self.assertIn('python_license_missing', self.codes(self.assess()))

    def test_rejects_unknown_digest_or_wrong_staged_path(self):
        dll = self.evidence['microsoft_runtime_dlls'][0]
        dll['sha256'] = '0'*64
        self.assertIn('runtime_not_reviewed', self.codes(self.assess()))
        dll['sha256'] = CRT_SHA
        dll['path'] = '_internal/other/VCRUNTIME140.dll'
        self.assertIn('runtime_not_reviewed', self.codes(self.assess()))

    def test_rejects_missing_false_or_wrong_family_source_match(self):
        dll = self.evidence['microsoft_runtime_dlls'][0]
        original = copy.deepcopy(dll['source_matches'])
        variants = [[], [{**original[0], 'sha256': '0'*64}],
                    [{**original[0], 'matches_sha256': False}],
                    [{**original[0], 'source_relative': 'PySide6/vcruntime140.dll'}],
                    [{**original[0], 'source_root': 'system-directory'}],
                    [{**original[0], 'path': r'C:\Windows\System32\vcruntime140.dll'}]]
        for matches in variants:
            with self.subTest(matches=matches):
                dll['source_matches'] = matches
                self.assertIn('reviewed_source_match_missing', self.codes(self.assess()))

    def test_accepts_matching_official_wheel_source_family(self):
        row = self.catalog['runtime_files'][0]
        row.update(staged_path='_internal/PySide6/VCRUNTIME140.dll',
                   source_kind='site-packages', source_relative='PySide6/VCRUNTIME140.dll')
        self.catalog['required_staged_paths'] = [row['staged_path']]
        self.evidence['source_roots'].append({'label': 'site-packages-0',
                                             'path': r'C:\venv\Lib\site-packages'})
        dll = self.evidence['microsoft_runtime_dlls'][0]
        dll['path'] = row['staged_path'].upper().replace('/', '\\')
        dll['source_matches'] = [{
            'path': r'C:\venv\Lib\site-packages\PySide6\VCRUNTIME140.dll',
            'source_root': 'site-packages-0', 'source_relative': 'PySide6/VCRUNTIME140.dll',
            'sha256': CRT_SHA, 'matches_sha256': True,
        }]
        self.assertTrue(self.assess()['passed'])

    def test_requires_actual_windows_architecture_version_and_signature_metadata(self):
        dll = self.evidence['microsoft_runtime_dlls'][0]
        for field, replacement, code in (
            ('pe', {'architecture': 'x86'}, 'architecture_mismatch'),
            ('windows_metadata', {'status': 'unavailable'}, 'windows_metadata_missing'),
            ('windows_metadata', {'status': 'collected'}, 'version_metadata_missing'),
        ):
            with self.subTest(field=field, replacement=replacement):
                original = dll[field]
                dll[field] = replacement
                self.assertIn(code, self.codes(self.assess()))
                dll[field] = original
        dll['windows_metadata']['file_version'] = '14.0.0.0'
        self.assertIn('version_mismatch', self.codes(self.assess()))
        dll['windows_metadata']['file_version'] = '14.44.35211.0'
        dll['windows_metadata']['authenticode'] = {}
        self.assertIn('signature_metadata_missing', self.codes(self.assess()))

    def test_unsigned_upstream_copy_warns_but_bad_signatures_fail(self):
        sig = self.evidence['microsoft_runtime_dlls'][0]['windows_metadata']['authenticode']
        sig.update(status='NotSigned', signer_subject=None, signer_thumbprint=None)
        result = self.assess()
        self.assertTrue(result['passed'], result['errors'])
        self.assertIn('upstream_runtime_unsigned', {row['code'] for row in result['warnings']})
        for status in ('HashMismatch', 'NotTrusted'):
            with self.subTest(status=status):
                sig['status'] = status
                self.assertIn('signature_integrity_or_trust_failure', self.codes(self.assess()))

    def test_rejects_ucrt_debug_missing_required_runtime_and_duplicate_paths(self):
        original = copy.deepcopy(self.evidence['microsoft_runtime_dlls'])
        for name, code in (('ucrtbase.dll', 'local_ucrt_forbidden'),
                           ('api-ms-win-crt-stdio-l1-1-0.dll', 'local_ucrt_forbidden'),
                           ('msvcp140d_atomic_wait.dll', 'debug_runtime_forbidden')):
            with self.subTest(name=name):
                self.evidence['microsoft_runtime_dlls'] = copy.deepcopy(original)
                self.evidence['microsoft_runtime_dlls'][0]['path'] = '_internal/'+name
                self.assertIn(code, self.codes(self.assess()))
        self.evidence['microsoft_runtime_dlls'] = []
        self.assertIn('required_runtime_missing', self.codes(self.assess()))
        self.evidence['microsoft_runtime_dlls'] = original+copy.deepcopy(original)
        self.assertIn('duplicate_runtime_path', self.codes(self.assess()))

    def test_rejects_incomplete_or_globally_restrictive_terms(self):
        for text in ('', self.terms.replace('For Microsoft Distributable Code only,', 'For this application,'),
                     self.terms.replace('applicable law or an applicable third-party license', 'Microsoft'),
                     self.terms.replace('LGPL modification, replacement, relinking or debugging rights', 'runtime rights')):
            with self.subTest(text=text[:30]):
                self.assertFalse(self.module.assess_windows_runtime(
                    self.evidence, self.catalog, text)['passed'])

    def test_collector_gaps_are_not_hidden_by_reviewed_hashes(self):
        self.evidence['unresolved'].append({'code': 'symlink_skipped',
                                             'path': r'C:\app\vcruntime140.dll'})
        self.assertIn('collector_evidence_gap', self.codes(self.assess()))

    def test_repository_catalog_covers_exact_ci1_families_and_official_python_license(self):
        path = ROOT/'release/legal/licenses/windows-runtime/REVIEWED-RUNTIME-CATALOG.json'
        self.assertTrue(path.is_file(), 'Reviewed runtime catalog must ship with the legal material')
        catalog = json.loads(path.read_text())
        self.assertEqual(catalog['python_license']['sha256'], LICENSE_SHA)
        self.assertEqual(catalog['python_license']['bytes'], 25066)
        self.assertEqual(len(catalog['runtime_files']), 12)
        self.assertEqual({row['source_kind'] for row in catalog['runtime_files']},
                         {'managed-python', 'site-packages'})
        self.assertTrue(all(row['provenance_urls'] for row in catalog['runtime_files']))
        self.assertIn('conditional', catalog['assessment_basis'].lower())
        self.assertFalse(catalog['legal_certification'])
        self.assertFalse(catalog['publisher_visual_studio_entitlement_asserted'])


if __name__ == '__main__':
    unittest.main()
