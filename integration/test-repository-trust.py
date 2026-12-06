"""Prove that the real guest rejects a catalogue under an unrelated public key."""
from pathlib import Path
import json
import subprocess
import sys
from common import LAB_ROOT
sys.path.insert(0, str(LAB_ROOT/'python'))
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT
guest = [sys.executable, str(HERE/'guest.py')]
public = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
(ROOT/'untrusted-test.pub').write_bytes(public.public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
(ROOT/'untrusted-repository.conf').write_text('''untrusted-lab: {
  url: "http://192.168.1.2:8000",
  enabled: yes,
  signature_type: "pubkey",
  pubkey: "/tmp/codex-trust/untrusted.pub"
}
''')
subprocess.run(guest+['mkdir -p /tmp/codex-trust/repos'], check=True)
subprocess.run(guest+['--put', str(ROOT/'untrusted-test.pub'), '/tmp/codex-trust/untrusted.pub'], check=True)
subprocess.run(guest+['--put', str(ROOT/'untrusted-repository.conf'), '/tmp/codex-trust/repos/untrusted.conf'], check=True)
result = subprocess.run(guest+['pkg -o REPOS_DIR=/tmp/codex-trust/repos -o PKG_DBDIR=/tmp/codex-trust/db update -f -r untrusted-lab'],
                        capture_output=True, text=True)
assert result.returncode != 0, 'The guest incorrectly accepted the unrelated signing key'
output = (result.stdout+result.stderr).lower()
assert any(word in output for word in ('signature', 'rsa', 'verify', 'verification')), output
print('PASS: the real pkg client rejected the catalogue under an unrelated public key.')
(ROOT/'trust-result.json').write_text(json.dumps({'untrusted_key_rejected': True}, indent=2)+'\n')
