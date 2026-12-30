"""Build a runtime-only napari-resources wheel, preserving upstream notices."""
import argparse
import base64
import csv
from email.parser import Parser
import hashlib
import io
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

UPSTREAM = '1.0.1'
VERSION = '1.0.1+seisgen.1'


def build_runtime_wheel(upstream_wheel, destination):
    with ZipFile(upstream_wheel) as archive:
        names = archive.namelist()
        metadata_path = next(n for n in names if n.endswith('.dist-info/METADATA'))
        metadata = Parser().parsestr(archive.read(metadata_path).decode())
        if metadata['Name'] != 'napari-resources' or metadata['Version'] != UPSTREAM:
            raise ValueError('Unreviewed upstream napari-resources version')
        old_info = metadata_path.rsplit('/', 1)[0]
        new_info = f'napari_resources-{VERSION}.dist-info'
        files = {}
        for name in names:
            if name.endswith('/'):
                continue
            if PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts:
                raise ValueError('Unsafe upstream wheel member')
            if name in ('napari_resources/generate_logos.py', old_info+'/RECORD'):
                continue
            out_name = name.replace(old_info+'/', new_info+'/', 1) if name.startswith(old_info+'/') else name
            data = archive.read(name)
            if name == metadata_path:
                text = data.decode().replace('Version: '+UPSTREAM+'\n', 'Version: '+VERSION+'\n', 1)
                text = ''.join(line for line in text.splitlines(keepends=True)
                               if not line.lower().startswith('requires-dist: lxml'))
                data = text.encode()
            files[out_name] = data
    files[new_info+'/SEISGEN-MODIFICATIONS.txt'] = (
        'Runtime-only derivative of napari-resources 1.0.1.\n'
        'Changes: remove development-time generate_logos.py and its lxml requirement;\n'
        'retain upstream runtime code, pre-generated resources, fonts and license notices.\n'
        'Upstream: https://github.com/napari/napari-resources\n'
        'Runtime logo generation is not provided in this application distribution.\n').encode()
    record = io.StringIO(newline='')
    writer = csv.writer(record, lineterminator='\n')
    for name, data in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')
        writer.writerow((name, 'sha256='+digest, len(data)))
    record_name = new_info+'/RECORD'
    writer.writerow((record_name, '', ''))
    files[record_name] = record.getvalue().encode()
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f'napari_resources-{VERSION}-py3-none-any.whl'
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(build_runtime_wheel(args.wheel, args.destination))
