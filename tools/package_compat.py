"""Keep hosted pkg output readable by the pkg 2.3 shipped in older OPNsense.

pkg 2.3's object-form file entries accept only 64-character SHA-256 sums;
new pkg creates versioned BLAKE2 sums there. Preserve file attributes and
archive headers, but compute the legacy SHA-256 representation from payloads.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile


def rewrite_tar(raw):
    output = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as source:
        members = source.getmembers()
        names = [m.name.lstrip('/') for m in members]
        if len(names) != len(set(names)):
            raise ValueError('Duplicate package archive members')
        by_name = dict(zip(names, members))
        manifest = json.load(source.extractfile(by_name['+MANIFEST']))
        for name, entry in manifest['files'].items():
            if '..' in Path(name).parts:
                raise ValueError('Unsafe package payload path')
            member = by_name[name.lstrip('/')]
            if not member.isfile():
                raise ValueError('Only regular plugin files are supported')
            digest = hashlib.sha256(source.extractfile(member).read()).hexdigest()
            if isinstance(entry, dict):
                entry['sum'] = digest
            else:
                manifest['files'][name] = digest
        data = json.dumps(manifest, separators=(',', ':')).encode()
        with tarfile.open(fileobj=output, mode='w:xz', format=tarfile.PAX_FORMAT) as target:
            for member in members:
                member = copy.copy(member)
                if member.name.lstrip('/') == '+MANIFEST':
                    member.size = len(data)
                    target.addfile(member, io.BytesIO(data))
                else:
                    target.addfile(member, source.extractfile(member) if member.isfile() else None)
    return output.getvalue()


def normalize(package):
    package = Path(package)
    # bsdtar reads the builder's zstd output, including on Python 3.11, which
    # cannot read zstd archives itself. Copy archive entries, never extract paths.
    # -P is essential: pkg manifests and payloads use matching absolute paths.
    raw = subprocess.check_output(['tar', '-cPf', '-', '@' + str(package.resolve())])
    normalized = rewrite_tar(raw)
    temporary = package.with_suffix('.compat.tmp')
    try:
        temporary.write_bytes(normalized)
        temporary.replace(package)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    import sys
    normalize(Path(sys.argv[1]))
