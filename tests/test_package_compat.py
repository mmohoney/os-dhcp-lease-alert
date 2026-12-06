import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import unittest

spec = importlib.util.spec_from_file_location('package_compat', Path(__file__).resolve().parents[1]/'tools/package_compat.py')
compat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compat)


class PackageCompatTests(unittest.TestCase):
    def test_real_payload_digest_and_permissions_survive(self):
        original = io.BytesIO()
        payload = b'#!/bin/sh\necho test\n'
        manifest = {'name': 'test', 'files': {'/usr/local/etc/rc.d/test': {
            'sum': '2$unsupported-long-checksum', 'perm': '0755', 'uname': 'root'}}}
        with tarfile.open(fileobj=original, mode='w') as archive:
            for name, data, mode in [('+MANIFEST', json.dumps(manifest).encode(), 0o644),
                                     ('/usr/local/etc/rc.d/test', payload, 0o755),
                                     ('+COMPACT_MANIFEST', b'{"name":"test"}', 0o644)]:
                member = tarfile.TarInfo(name)
                member.size, member.mode = len(data), mode
                archive.addfile(member, io.BytesIO(data))
        with tarfile.open(fileobj=io.BytesIO(compat.rewrite_tar(original.getvalue())), mode='r:xz') as archive:
            result = json.load(archive.extractfile('+MANIFEST'))
            self.assertEqual(result['files']['/usr/local/etc/rc.d/test']['sum'], hashlib.sha256(payload).hexdigest())
            self.assertEqual(result['files']['/usr/local/etc/rc.d/test']['perm'], '0755')
            self.assertEqual(archive.getmember('/usr/local/etc/rc.d/test').mode, 0o755)
            self.assertEqual(archive.extractfile('/usr/local/etc/rc.d/test').read(), payload)
            self.assertEqual(archive.extractfile('+COMPACT_MANIFEST').read(), b'{"name":"test"}')


if __name__ == '__main__':
    unittest.main()
