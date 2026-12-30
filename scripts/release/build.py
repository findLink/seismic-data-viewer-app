"""Build offline native installers on their target OS; no application data is read."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.viewer_brand import EXECUTABLE, MAC_APP_NAME, NAME_EN, SLUG, VERSION
REQUIRED_SOURCES = {'certifi', 'tqdm', 'debugpy', 'pyzmq', 'qtbase', 'qtsvg',
                    'pyside-setup', 'libzmq', 'publicsuffix-list', 'napari-resources',
                    'napari-resources-transformation', 'pyinstaller'}


def delivery_manifest(manifest):
    names = {row['name'] for row in manifest['artifacts']}
    if missing := REQUIRED_SOURCES - names:
        raise ValueError('Missing corresponding source: '+', '.join(sorted(missing)))
    selected = [row for row in manifest['artifacts']
                if row['name'] in REQUIRED_SOURCES or row['scope'].startswith('build-evidence')]
    return {**manifest, 'artifacts': selected,
            'scope': 'Applicable copyleft corresponding source plus selected build material; permissive notices accompany binaries',
            'optional_source_archives_not_bundled': len(manifest['artifacts'])-len(selected)}


def run(args, **kwargs):
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True, **kwargs)


def prepare_legal():
    from scripts.release.collect_sources import validate_manifest
    manifest_path = ROOT/'release/source-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    validate_manifest(manifest, ROOT/'out/release-sources')
    legal = ROOT/'release/legal'
    manifest = delivery_manifest(manifest)
    (legal/'source-manifest.json').write_text(json.dumps(manifest, indent=2))
    if not (legal/'SOURCE-BUILD-INSTRUCTIONS.txt').is_file():
        raise RuntimeError('Missing corresponding-source build/replacement instructions')
    if sys.platform == 'win32':
        from scripts.release.portable_notices import prepare_wheel_notices
        prepare_wheel_notices(ROOT/'third_party/licenses', legal/'licenses/wheels')
    # Keep build tools' exact copyright/exception notices, absent from the old
    # runtime-only wheel inventory, in the native notice bundle too.
    import importlib.metadata as metadata
    target = legal/'build-tool-licenses'
    target.mkdir(exist_ok=True)
    for name in ('pyinstaller', 'pyinstaller-hooks-contrib', 'setuptools'):
        dist = metadata.distribution(name)
        for entry in dist.files or []:
            if '.dist-info/' in str(entry) and any(x in str(entry).lower() for x in ('license', 'copying', 'notice')):
                source = Path(dist.locate_file(entry))
                if source.is_file():
                    dest = target/name/Path(str(entry)).name
                    dest.parent.mkdir(exist_ok=True)
                    shutil.copy2(source, dest)
    return manifest


def source_archive(manifest):
    output = ROOT/f'dist/installers/{SLUG}-{VERSION}-third-party-sources.tar.gz'
    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, 'w:gz', compresslevel=1) as archive:
        archive.add(ROOT/'release/legal/source-manifest.json', arcname='source-manifest.json')
        archive.add(ROOT/'release/legal/SOURCE-BUILD-INSTRUCTIONS.txt', arcname='SOURCE-BUILD-INSTRUCTIONS.txt')
        for row in manifest['artifacts']:
            archive.add(ROOT/'out/release-sources'/row['path'], arcname='sources/'+row['path'])
    return output


def verify_windows_install(installer, reports):
    """Exercise the actual per-user installer without requiring a GPU/display."""
    # Keep the Unicode acceptance directory under %TEMP% rather than deep inside
    # the GitHub workspace path so nested wheel license files stay under MAX_PATH (260).
    probe_root = Path(tempfile.gettempdir()) / 'seisgen-安装验证'
    destination = probe_root / EXECUTABLE
    if destination.exists():
        shutil.rmtree(probe_root, ignore_errors=True)
    run([installer, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-',
         '/DIR='+str(destination), '/LOG='+str(reports/'windows-install.log')])
    run([destination/(EXECUTABLE+'.exe'), '--check-runtime'])
    run([destination/'unins000.exe', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
         '/LOG='+str(reports/'windows-uninstall.log')])
    # Inno's uninstaller hands off cleanup to a temporary process.
    for _ in range(30):
        if not (destination/(EXECUTABLE+'.exe')).exists():
            shutil.rmtree(probe_root, ignore_errors=True)
            return {'passed': True, 'checks': ['silent per-user install to Unicode path',
                                             'installed frozen runtime', 'silent uninstall'],
                    'gpu_acceptance': 'pending target-machine test'}
        time.sleep(1)
    raise RuntimeError('Uninstaller left the installed application executable behind')


def build(*, installer=True, defer_gui_test=False):
    mac = sys.platform == 'darwin'
    if mac and platform.machine() != 'arm64':
        raise RuntimeError('Mac releases support Apple Silicon (arm64) only; Intel builds are retired')
    dmg_python = ROOT/'out/release-build/dmg-tools/bin/python'
    if mac and installer and not dmg_python.is_file():
        raise RuntimeError('Prepare the separate dmg-tools environment with release/dmg-requirements.lock')
    manifest = prepare_legal()
    run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--distpath', 'dist/native',
         '--workpath', 'out/release-build/freeze', 'release/viewer.spec'])
    app = ROOT/'dist/native'/(MAC_APP_NAME if mac else EXECUTABLE)
    exe = app/('Contents/MacOS/'+EXECUTABLE) if mac else app/(EXECUTABLE+'.exe')
    from scripts.release.audit import audit_stage
    report = audit_stage(app)
    reports = ROOT/'dist/installers'
    reports.mkdir(parents=True, exist_ok=True)
    target = 'macos-'+platform.machine() if mac else 'windows-x64'
    windows_evidence = None
    windows_review = None
    if sys.platform == 'win32':
        from scripts.release.windows_runtime import collect_windows_runtime, assess_windows_runtime
        evidence_dir = app/'_internal/legal/windows-runtime-actual'
        windows_evidence = collect_windows_runtime(app, evidence_dir)
        for name in ('windows-runtime-evidence.json', 'windows-runtime-notices.json'):
            shutil.copy2(evidence_dir/name, reports/name)
        catalog = json.loads((ROOT/'release/legal/licenses/windows-runtime/REVIEWED-RUNTIME-CATALOG.json').read_text())
        windows_review = assess_windows_runtime(windows_evidence, catalog,
                                               (ROOT/'release/legal/APPLICATION-TERMS.txt').read_text())
        review_text = json.dumps(windows_review, indent=2)
        (evidence_dir/'windows-runtime-review.json').write_text(review_text, encoding='utf-8')
        (reports/'windows-runtime-review.json').write_text(review_text, encoding='utf-8')
        if not windows_review['passed']:
            raise RuntimeError('Windows runtime review failed; see windows-runtime-review.json')
    if not report['structural_pass']:
        (reports/f'{target}-file-sbom.json').write_text(json.dumps(report, indent=2))
        raise RuntimeError('Native dependency/structural audit failed; see file SBOM findings')
    from scripts.release.assess import assess_sources, runtime_versions
    source_review = assess_sources(app, report, manifest, runtime_versions())
    # Raw collection tasks are reconciled only after checking this final target.
    reviewed = {'qt-pyside-wheel-build-correspondence', 'final-native-payload'}
    manifest['unresolved'] = [row for row in manifest['unresolved'] if row['name'] not in reviewed]
    manifest['target_review'] = {'platform': target, **source_review}
    legal = app/'Contents/Resources/legal' if mac else app/'_internal/legal'
    (legal/'source-manifest.json').write_text(json.dumps(manifest, indent=2))
    (ROOT/'release/legal/source-manifest.json').write_text(json.dumps(manifest, indent=2))
    (legal/'source-review.json').write_text(json.dumps(source_review, indent=2))
    if mac:
        minimums = [row['minimum_macos'] for row in report['native_links'] if row.get('minimum_macos')]
        minimum = max(minimums, key=lambda value: tuple(map(int, value.split('.'))))
        info = app/'Contents/Info.plist'
        data = plistlib.loads(info.read_bytes())
        data['LSMinimumSystemVersion'] = minimum
        info.write_bytes(plistlib.dumps(data))
        run(['codesign', '--force', '--deep', '--sign', '-', '--entitlements',
             ROOT/'release/entitlements.plist', app])
    report = audit_stage(app)
    (reports/f'{target}-file-sbom.json').write_text(json.dumps(report, indent=2))
    if not report['structural_pass']:
        raise RuntimeError('Final sealed bundle audit failed')
    smoke = reports/f'{target}-smoke.json'
    if defer_gui_test:
        run([exe, '--check-runtime'])
        result = {'passed': False, 'deferred': 'Interactive GPU/GUI test must run on the target machine'}
        smoke.write_text(json.dumps(result, indent=2))
    else:
        run([exe, '--smoke-test', smoke])
        result = json.loads(smoke.read_text())
        if not result.get('passed'):
            raise RuntimeError('Frozen application smoke test failed: '+result.get('error', 'unknown'))
    sources = source_archive(manifest)
    blockers = [x for x in manifest['unresolved'] if x.get('severity') == 'blocker']
    status = {'application': NAME_EN, 'version': VERSION,
              'platform': target, 'native_audit': True, 'smoke': result,
              'trusted_signing': False, 'publisher': 'not specified',
              'source_materials_verified': True, 'remaining_source_reviews': blockers,
              'source_review': source_review,
              'license_material_review_complete': not blockers and (windows_review is None or windows_review['passed']),
              'external_distribution_ready': False,
              'pending_release_acceptance': ['Publisher identity and release terms review',
                                              'Trusted signing/notarization configuration',
                                              'Target-machine installation and GPU acceptance'],
              'source_archive': sources.name,
              'source_archive_sha256': hashlib.sha256(sources.read_bytes()).hexdigest()}
    if windows_evidence is not None:
        status['minimum_windows'] = '10.0.17763 (Windows 10 1809)'
        status['windows_runtime_material_review'] = windows_review
    if mac:
        status['minimum_macos'] = minimum
    if installer:
        if mac:
            output = reports/f'{SLUG}-{VERSION}-{target}.dmg'
            output.unlink(missing_ok=True)
            run([dmg_python, ROOT/'scripts/release/mac_dmg.py', app, output])
        elif sys.platform == 'win32':
            compiler = shutil.which('ISCC') or r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
            run([compiler, '/DAppVersion='+VERSION, '/DBuildRoot='+str(app),
                 '/DOutputDir='+str(reports), ROOT/'release/windows.iss'])
            status['installer_acceptance'] = verify_windows_install(
                reports/f'{SLUG}-{VERSION}-windows-x64-setup.exe', reports)
            status['pending_release_acceptance'][-1] = 'Target-machine GPU/GUI acceptance'
        else:
            raise RuntimeError('Only target-native macOS and Windows builds are supported')
    (reports/f'{target}-RELEASE-STATUS.json').write_text(json.dumps(status, indent=2))
    print(json.dumps(status, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage-only', action='store_true')
    parser.add_argument('--defer-gui-test', action='store_true', help='Record GPU/GUI acceptance as pending; do not claim a pass')
    args = parser.parse_args()
    build(installer=not args.stage_only, defer_gui_test=args.defer_gui_test)
