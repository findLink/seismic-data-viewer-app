"""Evidence collection must preserve notices and avoid inventing DLL provenance."""
import hashlib
import base64
import importlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch


def pe_fixture(marker=b'one', machine=0x8664):
    """Minimal PE/COFF header; no executable code or version resource."""
    data = bytearray(256)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<H', data, 0x84, machine)
    data[-len(marker):] = marker
    return bytes(data)


class WindowsRuntimeEvidenceTests(unittest.TestCase):
    def collector(self):
        module = Path(__file__).resolve().parents[1]/'scripts/release/windows_runtime.py'
        self.assertTrue(module.is_file(), 'Windows evidence collector has not been implemented')
        return importlib.import_module('scripts.release.windows_runtime')

    def fixture(self, root):
        root = root.resolve()
        python = root/'managed-python'
        stage = root/'app'
        output = root/'evidence'
        python.mkdir()
        stage.mkdir()
        (python/'LICENSE.txt').write_bytes(b'Python license\r\nMicrosoft Distributable Code\r\n')
        return python, stage, output

    def test_preserves_complete_actual_notices_and_reports_matching_dll_source(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            native = python/'licenses/openssl/NOTICE.txt'
            native.parent.mkdir(parents=True)
            native.write_bytes(b'Full native notice\x00\r\nlast line\xff')
            data = pe_fixture()
            (python/'vcruntime140.dll').write_bytes(data)
            (stage/'VCRUNTIME140.dll').write_bytes(data)
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            self.assertEqual((output/'notices/managed-python/LICENSE.txt').read_bytes(),
                             b'Python license\r\nMicrosoft Distributable Code\r\n')
            self.assertEqual((output/'notices/managed-python/licenses/openssl/NOTICE.txt').read_bytes(),
                             b'Full native notice\x00\r\nlast line\xff')
            dll = report['microsoft_runtime_dlls'][0]
            self.assertEqual(dll['path'], 'VCRUNTIME140.dll')
            self.assertEqual(dll['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(dll['pe']['architecture'], 'x64')
            self.assertEqual(dll['source_matches'][0]['path'], str(python/'vcruntime140.dll'))
            self.assertFalse(report['external_distribution_ready'])
            self.assertEqual(report['legal_clearance'], 'NOT_ASSESSED')
            self.assertTrue(any(row['code'] == 'redistribution_chain_unverified'
                                for row in report['unresolved']))
            self.assertEqual(json.loads((output/'windows-runtime-evidence.json').read_text()), report)

    def test_same_name_different_bytes_is_not_a_provenance_match(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            (python/'vcruntime140_1.dll').write_bytes(pe_fixture(b'wrong'))
            (stage/'vcruntime140_1.dll').write_bytes(pe_fixture(b'right'))
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            dll = report['microsoft_runtime_dlls'][0]
            self.assertEqual(dll['source_matches'], [])
            self.assertEqual(len(dll['source_candidates']), 1)
            self.assertFalse(dll['source_candidates'][0]['matches_sha256'])
            self.assertTrue(any(row['code'] == 'dll_source_unmatched' for row in report['unresolved']))

    def test_finds_wheel_copy_without_claiming_signature_proves_redistribution(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            packages = Path(tmp)/'site-packages'
            source = packages/'PySide6/msvcp140.dll'
            source.parent.mkdir(parents=True)
            source.write_bytes(pe_fixture(machine=0x14c))
            (stage/'msvcp140.dll').write_bytes(source.read_bytes())
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[packages])
            dll = report['microsoft_runtime_dlls'][0]
            self.assertEqual(dll['source_matches'][0]['source_root'], 'site-packages-0')
            self.assertEqual(dll['pe']['architecture'], 'x86')
            self.assertEqual(dll['redistribution_status'], 'requires_license_chain_review')

    def test_does_not_follow_notice_or_runtime_symlinks_outside_declared_roots(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            python, stage, output = self.fixture(root)
            external = root/'outside'
            external.mkdir()
            (external/'LICENSE-secret.txt').write_text('must not copy')
            (external/'vcruntime140.dll').write_bytes(pe_fixture())
            (python/'licenses').symlink_to(external, target_is_directory=True)
            (stage/'vcruntime140.dll').symlink_to(external/'vcruntime140.dll')
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            self.assertFalse(any('secret' in p.name for p in output.rglob('*')))
            self.assertEqual(report['microsoft_runtime_dlls'], [])
            self.assertTrue(any(row['code'] == 'symlink_skipped' for row in report['unresolved']))

    def test_reports_absent_windows_conditions_debug_crt_and_invalid_pe(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            (python/'LICENSE.txt').write_text('Generic Python license only')
            (stage/'vcruntime140d.dll').write_bytes(b'not a PE')
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            codes = {row['code'] for row in report['unresolved']}
            self.assertTrue({'windows_python_conditions_missing', 'debug_runtime',
                             'pe_metadata_unavailable'} <= codes)
            self.assertIsNone(report['microsoft_runtime_dlls'][0]['pe']['architecture'])

    def test_powershell_metadata_failure_is_explicit_and_does_not_clear_release(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            (stage/'vcruntime140.dll').write_bytes(pe_fixture())
            with patch.object(collector.sys, 'platform', 'win32'), \
                 patch.object(collector.shutil, 'which', return_value='powershell.exe'), \
                 patch.object(collector.subprocess, 'run', side_effect=subprocess.TimeoutExpired('powershell', 30)):
                report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                            source_roots=[])
            self.assertEqual(report['microsoft_runtime_dlls'][0]['windows_metadata']['status'], 'unavailable')
            self.assertTrue(any(row['code'] == 'windows_metadata_unavailable' for row in report['unresolved']))
            self.assertFalse(report['external_distribution_ready'])

    def test_powershell_result_retains_actual_version_signer_and_status(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            path = stage/'vcruntime140_1.dll'
            path.write_bytes(pe_fixture())
            result = {'path': str(path), 'status': 'collected', 'file_version': '14.44.35211.0',
                      'product_version': '14.44.35211.0', 'company': 'Microsoft Corporation',
                      'authenticode': {'status': 'Valid', 'status_message': 'Signature verified.',
                                       'signer_subject': 'CN=Microsoft Corporation',
                                       'signer_thumbprint': '012345', 'timestamp_subject': None}}
            def inspect_files(command, **kwargs):
                output_path = Path(kwargs['env']['SEISGEN_WINDOWS_RUNTIME_OUTPUT'])
                output_path.write_text(json.dumps([result]), encoding='utf-8-sig')
                return subprocess.CompletedProcess(command, 0, 'stdout is not the JSON transport', '')
            with patch.object(collector.sys, 'platform', 'win32'), \
                 patch.object(collector.shutil, 'which', return_value='powershell.exe'), \
                 patch.object(collector.subprocess, 'run', side_effect=inspect_files):
                report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                            source_roots=[])
            metadata = report['microsoft_runtime_dlls'][0]['windows_metadata']
            self.assertEqual(metadata['file_version'], '14.44.35211.0')
            self.assertEqual(metadata['authenticode']['signer_subject'], 'CN=Microsoft Corporation')
            self.assertEqual(metadata['authenticode']['status'], 'Valid')
            self.assertEqual(report['microsoft_runtime_dlls'][0]['redistribution_status'],
                             'requires_license_chain_review')

    def test_powershell_uses_pwsh_utf8_files_and_literal_paths_without_console_or_stdin(self):
        collector = self.collector()
        paths = [Path("C:/viewer 测试/[one]/it's $safe/vcruntime140.dll")]
        temporary_paths = []

        def inspect_files(command, **kwargs):
            self.assertEqual(command[0], 'pwsh.exe')
            self.assertNotIn('input', kwargs)
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            self.assertFalse(kwargs['check'])
            self.assertNotIn('-ExecutionPolicy', command)
            script = base64.b64decode(command[-1]).decode('utf-16le')
            self.assertNotIn('[Console]', script)
            self.assertNotIn('ReadToEnd', script)
            self.assertNotIn(str(paths[0]), script)
            self.assertIn('Get-Content -LiteralPath $env:SEISGEN_WINDOWS_RUNTIME_INPUT -Raw -Encoding UTF8', script)
            self.assertIn('Set-Content -LiteralPath $env:SEISGEN_WINDOWS_RUNTIME_OUTPUT -Encoding UTF8', script)
            input_path = Path(kwargs['env']['SEISGEN_WINDOWS_RUNTIME_INPUT'])
            output_path = Path(kwargs['env']['SEISGEN_WINDOWS_RUNTIME_OUTPUT'])
            temporary_paths.extend([input_path, output_path])
            self.assertEqual(json.loads(input_path.read_text(encoding='utf-8')), [str(paths[0])])
            output_path.write_text(json.dumps([{'path': str(paths[0]), 'status': 'collected'}]),
                                   encoding='utf-8-sig')
            return subprocess.CompletedProcess(command, 0, 'diagnostic stdout', '')

        with patch.object(collector.sys, 'platform', 'win32'), \
             patch.object(collector.shutil, 'which', side_effect=lambda name: 'pwsh.exe' if name == 'pwsh' else 'powershell.exe') as which, \
             patch.object(collector.subprocess, 'run', side_effect=inspect_files):
            rows, error = collector._windows_metadata(paths)
        self.assertIsNone(error)
        self.assertEqual(rows[str(paths[0])]['status'], 'collected')
        self.assertEqual(which.call_args_list[0].args, ('pwsh',))
        self.assertTrue(temporary_paths)
        self.assertTrue(all(not path.exists() for path in temporary_paths))

    def test_powershell_nonzero_diagnostics_are_bounded_and_do_not_dump_encoded_command(self):
        collector = self.collector()
        completed = subprocess.CompletedProcess([], 1, 'context from stdout', 'specific PowerShell failure')
        with patch.object(collector.sys, 'platform', 'win32'), \
             patch.object(collector.shutil, 'which', return_value='pwsh.exe'), \
             patch.object(collector.subprocess, 'run', return_value=completed):
            rows, error = collector._windows_metadata([Path('vcruntime140.dll')])
        self.assertEqual(rows, {})
        self.assertIn('exit=1', error)
        self.assertIn('context from stdout', error)
        self.assertIn('specific PowerShell failure', error)
        self.assertNotIn('EncodedCommand', error)
        self.assertLess(len(error), 4500)

    def test_falls_back_to_windows_powershell_and_reports_invalid_json_output(self):
        collector = self.collector()

        def invalid_output(command, **kwargs):
            self.assertEqual(command[0], 'powershell.exe')
            Path(kwargs['env']['SEISGEN_WINDOWS_RUNTIME_OUTPUT']).write_text('not JSON', encoding='utf-8-sig')
            return subprocess.CompletedProcess(command, 0, 'completed process', 'diagnostic context')

        with patch.object(collector.sys, 'platform', 'win32'), \
             patch.object(collector.shutil, 'which', side_effect=lambda name: None if name == 'pwsh' else 'powershell.exe'), \
             patch.object(collector.subprocess, 'run', side_effect=invalid_output):
            rows, error = collector._windows_metadata([Path('vcruntime140.dll')])
        self.assertEqual(rows, {})
        self.assertIn('invalid metadata output file', error)
        self.assertIn('diagnostic context', error)

    def test_powershell_timeout_and_missing_output_retain_diagnostics_without_command(self):
        collector = self.collector()
        for completed, expected in (
            (subprocess.TimeoutExpired(['pwsh', 'giant encoded command'], 45,
                                       output=b'partial stdout', stderr=b'partial stderr'), 'timeout=45'),
            (subprocess.CompletedProcess([], 0, 'output was not created', 'stderr context'), 'output file'),
        ):
            with self.subTest(expected=expected):
                run = {'side_effect': completed} if isinstance(completed, Exception) else {'return_value': completed}
                with patch.object(collector.sys, 'platform', 'win32'), \
                     patch.object(collector.shutil, 'which', return_value='pwsh.exe'), \
                     patch.object(collector.subprocess, 'run', **run):
                    rows, error = collector._windows_metadata([Path('vcruntime140.dll')])
                self.assertEqual(rows, {})
                self.assertIn(expected, error)
                self.assertIn('stderr', error)
                self.assertNotIn('giant encoded command', error)

    def test_preserves_managed_build_markers_and_exports_lossless_notice_json(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            (python/'BUILD').write_bytes(b'20261003\r\n')
            (python/'PYTHON.json').write_bytes(b'{"python_version": "3.12.15", "crt_features": ["vcruntime:140"]}\n')
            (python/'licenses').mkdir()
            (python/'licenses/LICENSE.binary.txt').write_bytes(b'non-UTF8\xff\x00')
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            self.assertIn('runtime_markers', report)
            markers = {row['source_relative']: row for row in report['runtime_markers']}
            self.assertEqual(markers['BUILD']['text'], '20261003\r\n')
            self.assertEqual((output/markers['BUILD']['copied_path']).read_bytes(), b'20261003\r\n')
            self.assertEqual(markers['PYTHON.json']['json']['python_version'], '3.12.15')
            exported = json.loads((output/'windows-runtime-notices.json').read_text())
            by_path = {row['source_relative']: row for row in exported['notices']}
            text = by_path['LICENSE.txt']
            self.assertEqual(text['text'], 'Python license\r\nMicrosoft Distributable Code\r\n')
            self.assertEqual(text['sha256'], hashlib.sha256(text['text'].encode('utf-8')).hexdigest())
            binary = by_path['licenses/LICENSE.binary.txt']
            self.assertIsNone(binary['text'])
            self.assertEqual(binary['encoding'], 'base64')
            self.assertEqual(binary['base64'], 'bm9uLVVURjj/AA==')

    def test_flags_debug_atomic_wait_runtime(self):
        collector = self.collector()
        with tempfile.TemporaryDirectory() as tmp:
            python, stage, output = self.fixture(Path(tmp))
            (stage/'msvcp140d_atomic_wait.dll').write_bytes(pe_fixture())
            report = collector.collect_windows_runtime(stage, output, python_root=python,
                                                        source_roots=[])
            self.assertTrue(any(row['code'] == 'debug_runtime' for row in report['unresolved']))


if __name__ == '__main__':
    unittest.main()
