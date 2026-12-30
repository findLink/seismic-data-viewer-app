"""Collect Windows runtime evidence; byte provenance never means legal clearance.

Run after freezing and before the final file SBOM/installer. The output contains
the actual managed Python notices and windows-runtime-evidence.json. No binary
is executed, modified or downloaded. PowerShell reads file-version/signature
metadata on Windows; certificate validation follows that host's trust policy.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import site
import struct
import subprocess
import sys
import sysconfig
import tempfile


MICROSOFT_RUNTIME = re.compile(
    r'^(?:vcruntime\d+[^/]*|msvcp\d+[^/]*|msvcr\d+[^/]*|concrt\d+[^/]*|'
    r'vcomp\d+[^/]*|vcamp\d+[^/]*|vccorlib\d+[^/]*|mfc[m]?\d+[^/]*|'
    r'ucrtbase[^/]*|api-ms-win-crt-[^/]+)\.dll$', re.IGNORECASE)
MACHINES = {0x14c: 'x86', 0x8664: 'x64', 0xaa64: 'arm64', 0xa641: 'arm64ec'}


def _sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _files(root, unresolved, *, excluded=(), skip_packages=False):
    """Walk declared roots without following file or directory symlinks."""
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in sorted(dirs + files):
            path = Path(directory)/name
            if any(path == p or path.is_relative_to(p) for p in excluded):
                if name in dirs:
                    dirs.remove(name)
                continue
            if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
                unresolved.append({'code': 'symlink_skipped', 'path': str(path)})
                if name in dirs:
                    dirs.remove(name)
                continue
            if name in dirs and (name == '__pycache__' or
                                  (skip_packages and name == 'site-packages')):
                dirs.remove(name)
            elif path.is_file():
                yield path


def _pe_metadata(path):
    """Use pefile when available, retaining a bounded header-only fallback."""
    result = {'architecture': None, 'machine': None, 'parser': 'PE/COFF header',
              'file_version': None, 'errors': []}
    try:
        with path.open('rb') as stream:
            header = stream.read(64)
            if len(header) != 64 or header[:2] != b'MZ':
                raise ValueError('Missing DOS/PE header')
            offset = struct.unpack_from('<I', header, 0x3c)[0]
            if offset < 64 or offset + 24 > path.stat().st_size:
                raise ValueError('PE header offset is outside the file')
            stream.seek(offset)
            pe_header = stream.read(6)
            if pe_header[:4] != b'PE\0\0':
                raise ValueError('Missing PE signature')
            machine = struct.unpack_from('<H', pe_header, 4)[0]
            result.update(machine=f'0x{machine:04x}', architecture=MACHINES.get(machine))
    except (OSError, ValueError, struct.error) as error:
        result['errors'].append(str(error))
        return result
    try:
        import pefile
    except ImportError:
        result['errors'].append('Optional pefile is unavailable; Windows version evidence is separate')
        return result
    try:
        pe = pefile.PE(str(path), fast_load=True)
        try:
            pe.parse_data_directories(
                directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
            info = getattr(pe, 'VS_FIXEDFILEINFO', [])
            if info:
                fixed = info[0]
                result['file_version'] = '.'.join(str(n) for n in (
                    fixed.FileVersionMS >> 16, fixed.FileVersionMS & 0xffff,
                    fixed.FileVersionLS >> 16, fixed.FileVersionLS & 0xffff))
            result['parser'] = 'pefile'
        finally:
            pe.close()
    except Exception as error:
        result['errors'].append(f'pefile: {type(error).__name__}: {error}')
    return result


def _windows_metadata(paths):
    if not paths:
        return {}, None
    if sys.platform != 'win32':
        return {}, 'PowerShell file-version/Authenticode inspection requires Windows'
    executable = shutil.which('pwsh') or shutil.which('powershell.exe')
    if not executable:
        return {}, 'PowerShell is unavailable'
    # Fixed-script transport uses UTF-8 files, avoiding Console encoding and
    # redirected-stdin behavior differences between PowerShell 5 and 7. Paths
    # arrive through environment variables and -LiteralPath, never script text.
    # No execution-policy override or profile code is needed.
    script = r'''
$ErrorActionPreference = 'Stop'
$paths = Get-Content -LiteralPath $env:SEISGEN_WINDOWS_RUNTIME_INPUT -Raw -Encoding UTF8 | ConvertFrom-Json
$rows = foreach ($p in $paths) {
  try {
    $item = Get-Item -LiteralPath $p
    $sig = Get-AuthenticodeSignature -LiteralPath $p
    [pscustomobject]@{
      path = $p; status = 'collected'
      file_version = $item.VersionInfo.FileVersion
      product_version = $item.VersionInfo.ProductVersion
      company = $item.VersionInfo.CompanyName
      authenticode = [pscustomobject]@{
        status = [string]$sig.Status; status_message = $sig.StatusMessage
        signer_subject = $sig.SignerCertificate.Subject
        signer_thumbprint = $sig.SignerCertificate.Thumbprint
        timestamp_subject = $sig.TimeStamperCertificate.Subject
      }
    }
  } catch {
    [pscustomobject]@{ path = $p; status = 'unavailable'; error = $_.Exception.Message }
  }
}
ConvertTo-Json -InputObject @($rows) -Depth 5 -Compress | Set-Content -LiteralPath $env:SEISGEN_WINDOWS_RUNTIME_OUTPUT -Encoding UTF8
'''
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')

    def diagnostic(detail, stdout='', stderr=''):
        def bounded(value):
            if isinstance(value, bytes):
                value = value.decode('utf-8-sig', errors='replace')
            value = str(value or '').strip()
            return value[:1500]+(' [truncated]' if len(value) > 1500 else '')
        return f'{Path(executable).name}: {detail}; stdout={bounded(stdout)!r}; stderr={bounded(stderr)!r}'

    try:
        with tempfile.TemporaryDirectory(prefix='seisgen-runtime-metadata-') as directory:
            input_path, output_path = Path(directory)/'input.json', Path(directory)/'output.json'
            input_path.write_text(json.dumps([str(p) for p in paths], ensure_ascii=False), encoding='utf-8')
            environment = dict(os.environ, SEISGEN_WINDOWS_RUNTIME_INPUT=str(input_path),
                               SEISGEN_WINDOWS_RUNTIME_OUTPUT=str(output_path))
            result = subprocess.run(
                [executable, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                stdin=subprocess.DEVNULL, capture_output=True, env=environment,
                encoding='utf-8-sig', errors='replace', check=False, timeout=45)
            if result.returncode:
                return {}, diagnostic(f'exit={result.returncode}', result.stdout, result.stderr)
            if not output_path.is_file():
                return {}, diagnostic('exit=0 but metadata output file is missing', result.stdout, result.stderr)
            try:
                rows = json.loads(output_path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError) as error:
                return {}, diagnostic(f'exit=0; invalid metadata output file: {type(error).__name__}: {error}',
                                      result.stdout, result.stderr)
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            return {}, diagnostic('exit=0; metadata output file is not an array of records', result.stdout, result.stderr)
        return {row['path']: row for row in rows if isinstance(row.get('path'), str)}, None
    except subprocess.TimeoutExpired as error:
        return {}, diagnostic(f'timeout={error.timeout}s', error.stdout, error.stderr)
    except subprocess.CalledProcessError as error:
        return {}, diagnostic(f'exit={error.returncode}', error.stdout, error.stderr)
    except (OSError, ValueError) as error:
        return {}, diagnostic(f'{type(error).__name__}: {error}')


def collect_windows_runtime(stage, output, *, python_root=None, source_roots=None,
                            runtime_archive=None, runtime_archive_url=None):
    """Write notices/report and return evidence, with legal review left explicit.

    Defaults search sys.base_prefix and this interpreter's site-packages.
    source_roots=[] disables only the additional site-packages searches.
    An optional actual downloaded runtime archive is hashed; a URL provided by
    the caller is recorded as a claim, not as an independently verified origin.
    """
    stage, output = Path(stage).resolve(), Path(output).resolve()
    python_root = Path(python_root or sys.base_prefix).resolve()
    if not stage.is_dir() or not python_root.is_dir():
        raise ValueError('stage and managed Python root must be existing directories')
    if output == stage or output == python_root:
        raise ValueError('output must be a separate evidence subdirectory or directory')
    if source_roots is None:
        source_roots = sorted(set(site.getsitepackages()) | {
            sysconfig.get_path('purelib'), sysconfig.get_path('platlib')} - {None})
    roots = [('managed-python', python_root)]
    for number, root in enumerate(source_roots):
        root = Path(root).resolve()
        if root.is_dir() and root != python_root:
            roots.append((f'site-packages-{number}', root))
    unresolved, notices, markers, notice_texts = [], [], [], []
    report = {
        'schema_version': 1, 'collected_at_utc': datetime.now(timezone.utc).isoformat(),
        'platform': sys.platform, 'stage': str(stage), 'python_root': str(python_root),
        'collector_interpreter': {'executable': sys.executable, 'version': sys.version,
                                  'base_prefix': sys.base_prefix},
        'source_roots': [{'label': label, 'path': str(root)} for label, root in roots],
        'runtime_archive': None, 'notices': notices, 'runtime_markers': markers,
        'microsoft_runtime_dlls': [],
        'unresolved': unresolved, 'legal_clearance': 'NOT_ASSESSED',
        'external_distribution_ready': False,
        'scope': 'Actual notice copies, PE metadata and byte-source candidates; no license entitlement inferred',
    }
    output.mkdir(parents=True, exist_ok=True)
    excluded = (output, stage)
    for path in _files(python_root, unresolved, excluded=excluded, skip_packages=True):
        relative = path.relative_to(python_root)
        notice = path.name.casefold().startswith(('license', 'licence', 'notice', 'copying', 'copyright'))
        marker = relative.as_posix().casefold() in ('build', 'python.json', 'install/python.json')
        if not marker and not notice and not any(p.casefold() in ('licenses', 'licences') for p in relative.parts[:-1]):
            continue
        data = path.read_bytes()
        copied = Path('notices/managed-python')/relative
        target = output/copied
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        item = {'source': str(path), 'source_relative': relative.as_posix(),
                'copied_path': copied.as_posix(), 'bytes': len(data),
                'sha256': hashlib.sha256(data).hexdigest()}
        try:
            text = data.decode('utf-8')
            readable = {'encoding': 'utf-8', 'text': text}
        except UnicodeDecodeError:
            readable = {'encoding': 'base64', 'text': None,
                        'base64': base64.b64encode(data).decode('ascii')}
        if marker:
            item.update(readable)
            if path.suffix.casefold() == '.json' and readable['text'] is not None:
                try:
                    item['json'] = json.loads(readable['text'])
                except ValueError as error:
                    item['parse_error'] = str(error)
            markers.append(item)
        else:
            notices.append(item)
            notice_texts.append({**item, **readable})
    primary = [row for row in notices if row['source_relative'].casefold() in ('license', 'license.txt')]
    if not primary:
        unresolved.append({'code': 'managed_python_license_missing', 'path': str(python_root)})
    if not any(b'microsoft distributable code' in (output/row['copied_path']).read_bytes().lower()
               for row in primary):
        unresolved.append({'code': 'windows_python_conditions_missing',
                           'detail': 'Actual managed Python root LICENSE does not contain the Microsoft Distributable Code notice'})

    shipped = [p for p in _files(stage, unresolved, excluded=(output,)) if MICROSOFT_RUNTIME.fullmatch(p.name)]
    names = {p.name.casefold() for p in shipped}
    candidates, seen = {}, set()
    for _, root in roots:
        for path in _files(root, unresolved, excluded=excluded):
            if path.name.casefold() not in names or path in seen:
                continue
            seen.add(path)
            label, best_root = max((item for item in roots if path.is_relative_to(item[1])),
                                   key=lambda item: len(item[1].parts))
            candidates.setdefault(path.name.casefold(), []).append({
                'path': str(path), 'source_root': label,
                'source_relative': path.relative_to(best_root).as_posix(),
                'bytes': path.stat().st_size, 'sha256': _sha256(path)})
    metadata, metadata_error = _windows_metadata(shipped)
    for path in shipped:
        digest = _sha256(path)
        found = [{**row, 'matches_sha256': row['sha256'] == digest}
                 for row in candidates.get(path.name.casefold(), [])]
        matches = [row for row in found if row['matches_sha256']]
        pe = _pe_metadata(path)
        windows = metadata.get(str(path), {'status': 'unavailable',
                                         'error': metadata_error or 'No PowerShell record returned for file'})
        relative = path.relative_to(stage).as_posix()
        row = {'path': relative, 'bytes': path.stat().st_size, 'sha256': digest,
               'source_candidates': found, 'source_matches': matches, 'pe': pe,
               'windows_metadata': windows, 'redistribution_status': 'requires_license_chain_review'}
        report['microsoft_runtime_dlls'].append(row)
        if not matches:
            unresolved.append({'code': 'dll_source_unmatched', 'path': relative})
        if not pe['architecture']:
            unresolved.append({'code': 'pe_metadata_unavailable', 'path': relative,
                               'detail': pe['errors']})
        if windows.get('status') != 'collected':
            unresolved.append({'code': 'windows_metadata_unavailable', 'path': relative,
                               'detail': windows.get('error')})
        if re.search(r'\d+d(?:_\w+)?\.dll$', path.name, re.IGNORECASE) or any(
                'debug_nonredist' in candidate['path'].casefold() for candidate in matches):
            unresolved.append({'code': 'debug_runtime', 'path': relative,
                               'detail': 'Debug/nonredistributable runtime must not be released'})
        unresolved.append({'code': 'redistribution_chain_unverified', 'path': relative,
                           'detail': 'Hash match and valid signature do not establish redistribution entitlement; review source license chain'})
    if runtime_archive is not None:
        archive = Path(runtime_archive).resolve()
        if not archive.is_file():
            unresolved.append({'code': 'runtime_archive_missing', 'path': str(archive)})
        else:
            report['runtime_archive'] = {'path': str(archive), 'bytes': archive.stat().st_size,
                                         'sha256': _sha256(archive),
                                         'origin_url_claimed': runtime_archive_url}
    elif runtime_archive_url:
        unresolved.append({'code': 'runtime_archive_unverified', 'origin_url_claimed': runtime_archive_url})
    (output/'windows-runtime-notices.json').write_text(json.dumps({
        'schema_version': 1, 'python_root': str(python_root), 'notices': notice_texts,
        'runtime_markers': markers, 'legal_clearance': 'NOT_ASSESSED'}, indent=2)+'\n', encoding='utf-8')
    (output/'windows-runtime-evidence.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return report


def _normalized_path(value, *, relative=False):
    if not isinstance(value, str) or not value:
        return None
    value = value.replace('\\', '/').casefold()
    if relative and (value.startswith('/') or ':' in value or
                     any(part in ('', '.', '..') for part in value.split('/'))):
        return None
    return value.rstrip('/')


def _version(value):
    match = re.search(r'(?<!\d)(\d+)\.(\d+)\.(\d+)\.(\d+)', str(value or ''))
    return tuple(map(int, match.groups())) if match else None


def assess_windows_runtime(evidence, reviewed_catalog, terms_text):
    """Assess collected facts against an explicitly reviewed conditional catalog.

    Inputs are decoded JSON dictionaries from collect_windows_runtime and the
    reviewed catalog, plus the exact application terms text. This pure function
    neither reads files nor establishes installer acceptance, official-wheel
    download integrity, upstream license entitlement, or release readiness.
    The collector's complete-file notice hash is the byte-integrity evidence;
    if raw notice text is also supplied, its size/hash must agree.
    """
    errors, warnings, files = [], [], []
    result = {
        'schema_version': 1, 'catalog_id': reviewed_catalog.get('catalog_id'),
        'passed': False, 'errors': errors, 'warnings': warnings, 'runtime_files': files,
        'legal_clearance': 'NOT_ASSESSED',
        'scope': 'Conditional downstream runtime catalog, actual-byte provenance, Windows metadata and required terms text checks only; no legal certification or external release approval',
        'terms_sha256': hashlib.sha256(terms_text.encode('utf-8')).hexdigest(),
        'limitations': [
            'Trusts the collector and caller-supplied evidence; does not independently verify the installed files or upstream wheel downloads.',
            'Does not certify upstream Visual Studio entitlement or assert a publisher Visual Studio license.',
            'Does not establish recipient agreement, signing, clean-target acceptance or completion of other license obligations.',
        ],
    }

    def fail(code, detail, path=None):
        row = {'code': code, 'detail': detail}
        if path is not None:
            row['path'] = path
        errors.append(row)

    if reviewed_catalog.get('schema_version') != 1 or evidence.get('schema_version') != 1:
        fail('unsupported_schema', 'Evidence and reviewed catalog must use schema version 1')
    if evidence.get('platform') != 'win32':
        fail('windows_collection_required', 'Actual Windows collection and PowerShell metadata are required')
    for gap in evidence.get('unresolved', []):
        if gap.get('code') != 'redistribution_chain_unverified':
            fail('collector_evidence_gap', gap, gap.get('path'))

    expected_license = reviewed_catalog.get('python_license', {})
    license_rows = [row for row in evidence.get('notices', [])
                    if _normalized_path(row.get('source_relative'), relative=True) ==
                    _normalized_path(expected_license.get('source_relative'), relative=True)]
    if not license_rows:
        fail('python_license_missing', 'Complete actual managed-Python root LICENSE.txt was not collected')
    for row in license_rows:
        matches = row.get('sha256') == expected_license.get('sha256') and \
            row.get('bytes') == expected_license.get('bytes')
        if row.get('text') is not None:
            raw = row['text'].encode('utf-8')
            matches = matches and len(raw) == row.get('bytes') and \
                hashlib.sha256(raw).hexdigest() == row.get('sha256')
        if not matches:
            fail('python_license_unreviewed', 'Actual complete Python LICENSE size/hash differs from the reviewed official PBS notice', row.get('copied_path'))
    result['python_license_passed'] = bool(license_rows) and not any(
        row['code'].startswith('python_license_') for row in errors)

    roots = {row.get('label'): _normalized_path(row.get('path'))
             for row in evidence.get('source_roots', [])}
    reviewed = reviewed_catalog.get('runtime_files', [])
    seen = set()
    for dll in evidence.get('microsoft_runtime_dlls', []):
        path, digest = dll.get('path'), dll.get('sha256')
        normalized = _normalized_path(path, relative=True)
        before = len(errors)
        if not normalized or not MICROSOFT_RUNTIME.fullmatch(normalized.rsplit('/', 1)[-1]):
            fail('invalid_runtime_path', 'Expected a normalized relative Microsoft runtime DLL path', path)
        if normalized in seen:
            fail('duplicate_runtime_path', 'Runtime path occurs more than once', path)
        seen.add(normalized)
        name = (normalized or '').rsplit('/', 1)[-1]
        if name.startswith(('ucrtbase', 'api-ms-win-crt-')):
            fail('local_ucrt_forbidden', 'Windows10+ uses the operating-system UCRT; do not package a local copy', path)
        if re.search(r'\d+d(?:_\w+)?\.dll$', name) or any(
                'debug_nonredist' in str(source.get('path', '')).casefold()
                for source in dll.get('source_matches', [])):
            fail('debug_runtime_forbidden', 'Debug/nonredistributable Microsoft runtime is not covered', path)
        entries = [row for row in reviewed
                   if normalized is not None and
                   _normalized_path(row.get('staged_path'), relative=True) == normalized and
                   row.get('sha256') == digest]
        if not entries:
            fail('runtime_not_reviewed', 'This exact staged path and SHA256 pair is absent from the reviewed catalog', path)
        matched_sources = []
        for entry in entries:
            for source in dll.get('source_matches', []):
                label = source.get('source_root', '')
                kind_matches = (entry.get('source_kind') == 'managed-python' and label == 'managed-python') or \
                    (entry.get('source_kind') == 'site-packages' and re.fullmatch(r'site-packages-\d+', label))
                relative = _normalized_path(source.get('source_relative'), relative=True)
                source_path = _normalized_path(source.get('path'))
                root = roots.get(label)
                if kind_matches and relative and root and source_path == root+'/'+relative and \
                        not any(part in source_path for part in ('/windows/system32/', '/windows/syswow64/', '/windows/winsxs/')) and \
                        relative == _normalized_path(entry.get('source_relative'), relative=True) and \
                        source.get('sha256') == digest and source.get('matches_sha256') is True:
                    matched_sources.append(source)
        if not matched_sources:
            fail('reviewed_source_match_missing', 'An exact-byte source match in the reviewed managed-Python or wheel path family is required', path)
        pe, windows = dll.get('pe', {}), dll.get('windows_metadata', {})
        if pe.get('architecture') != reviewed_catalog.get('architecture') or not pe.get('architecture'):
            fail('architecture_mismatch', 'Runtime PE architecture differs from the reviewed target', path)
        if windows.get('status') != 'collected':
            fail('windows_metadata_missing', 'PowerShell version and Authenticode metadata were not collected', path)
        if not _version(windows.get('file_version')) or not _version(windows.get('product_version')):
            fail('version_metadata_missing', 'Actual Windows file/product versions must be collected', path)
        for entry in entries:
            if entry.get('file_version') and _version(windows.get('file_version')) != _version(entry['file_version']):
                fail('version_mismatch', 'Actual Windows file version differs from the reviewed exact binary', path)
        if pe.get('file_version') and _version(pe['file_version']) != _version(windows.get('file_version')):
            fail('version_mismatch', 'PE version and PowerShell version evidence disagree', path)
        signature = windows.get('authenticode', {})
        status = signature.get('status')
        if status in ('HashMismatch', 'NotTrusted'):
            fail('signature_integrity_or_trust_failure', 'Investigate the actual signature integrity/trust failure; a catalog hash does not suppress it', path)
        elif status == 'NotSigned':
            warnings.append({'code': 'upstream_runtime_unsigned', 'path': path,
                             'detail': 'Exact reviewed upstream bytes are unsigned; this alone is not a redistribution-license defect'})
        elif status == 'Valid':
            if not signature.get('signer_subject') or not signature.get('signer_thumbprint'):
                fail('signature_metadata_missing', 'Valid signature result lacks signer identity metadata', path)
        else:
            fail('signature_metadata_missing', 'Authenticode inspection is absent or unresolved', path)
        files.append({'path': path, 'sha256': digest, 'passed': len(errors) == before,
                      'reviewed_source_matches': matched_sources,
                      'signature_status': status, 'conditional_downstream_inference': bool(entries)})
    for path in reviewed_catalog.get('required_staged_paths', []):
        if _normalized_path(path, relative=True) not in seen:
            fail('required_runtime_missing', 'The reviewed managed Python runtime requires this shipped file', path)

    text = ' '.join(terms_text.casefold().split())
    clauses = {
        'microsoft_only_scope': r'for microsoft distributable code only, you also agree',
        'preserve_microsoft_notices': r'retain its copyright, trademark and patent notices',
        'no_microsoft_endorsement': r"not use microsoft's marks to suggest.*?endorsed by microsoft",
        'microsoft_platforms': r'distribute that code only for microsoft operating systems, runtime technologies or application platforms',
        'no_malicious_distribution': r'not include it in malicious, deceptive or unlawful programs',
        'technical_limits': r'not to work around its technical limitations',
        'reverse_engineering_protection': r'reverse engineer, decompile or disassemble it',
        'law_and_third_party_exceptions': r'except to the extent applicable law or an applicable third-party license permits despite this limitation',
        'no_standalone_microsoft_product': r'not.*?publish, sublicense, rent, lease or lend that microsoft code as a standalone product',
        'downstream_protective_agreement': r'require your distributors and external end users to agree to terms protecting that code at least as much as the applicable microsoft agreement',
        'lgpl_modification_debugging': r'you may modify or replace lgpl-covered libraries and may reverse engineer the combined application for debugging those modifications',
        'lgpl_relinking': r'you may recombine or relink the application with a modified, interface-compatible version',
        'explicit_lgpl_scope_exception': r'these microsoft-only protections do not restrict the independent lgpl modification, replacement, relinking or debugging rights',
    }
    terms_checks = {name: bool(re.search(pattern, text)) for name, pattern in clauses.items()}
    for clause, passed in terms_checks.items():
        if not passed:
            fail('required_terms_clause_missing', clause)
    result['terms_checks'] = terms_checks
    result['passed'] = not errors
    warnings.append({'code': 'conditional_downstream_inference',
                     'detail': 'Reviewed upstream redistribution and Microsoft third-party-distributor provisions support the conditional route; metadata checks are not legal certification'})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--python-root', type=Path)
    parser.add_argument('--source-root', action='append', type=Path)
    parser.add_argument('--runtime-archive', type=Path)
    parser.add_argument('--runtime-archive-url')
    args = parser.parse_args()
    report = collect_windows_runtime(args.stage, args.output, python_root=args.python_root,
                                     source_roots=args.source_root, runtime_archive=args.runtime_archive,
                                     runtime_archive_url=args.runtime_archive_url)
    print(json.dumps({'report': str(args.output/'windows-runtime-evidence.json'),
                      'notices': len(report['notices']),
                      'microsoft_runtime_dlls': len(report['microsoft_runtime_dlls']),
                      'unresolved': report['unresolved'], 'legal_clearance': report['legal_clearance']}, indent=2))


if __name__ == '__main__':
    main()
