"""Prove that the real guest rejects a catalogue under an unrelated public key."""
from pathlib import Path
import json
import subprocess
import sys
import re
from common import LAB_ROOT
sys.path.insert(0, str(LAB_ROOT/'python'))
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT
guest = [sys.executable, str(HERE/'guest.py')]
remote = subprocess.check_output(guest+['mktemp -d /tmp/codex-trust.XXXXXXXX'], text=True).strip()
assert re.fullmatch(r'/tmp/codex-trust\.[A-Za-z0-9]+', remote), 'Unexpected guest temporary directory'
public = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
(ROOT/'untrusted-test.pub').write_bytes(public.public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
(ROOT/'untrusted-repository.conf').write_text('''untrusted-lab: {
  url: "http://192.168.1.2:8000",
  enabled: yes,
  signature_type: "pubkey",
  pubkey: "REMOTE/untrusted.pub"
}
'''.replace('REMOTE', remote))
subprocess.run(guest+['mkdir '+remote+'/repos'], check=True)
subprocess.run(guest+['--put', str(ROOT/'untrusted-test.pub'), remote+'/untrusted.pub'], check=True)
subprocess.run(guest+['--put', str(ROOT/'untrusted-repository.conf'), remote+'/repos/untrusted.conf'], check=True)
result = subprocess.run(guest+['pkg -o REPOS_DIR='+remote+'/repos -o PKG_DBDIR='+remote+'/db update -f -r untrusted-lab'],
                        capture_output=True, text=True)
(ROOT/'trust-output.log').write_text(result.stdout+result.stderr)
output = (result.stdout+result.stderr).lower()
assert 'signature verification failure' in output and 'invalid signature, removing repository' in output, output
# pkg 2.3 may return zero after explicitly rejecting/removing a catalogue.
# Check the resulting usable catalogue, not just its process return code.
query = subprocess.run(guest+['pkg -o REPOS_DIR='+remote+'/repos -o PKG_DBDIR='+remote+"/db rquery -r untrusted-lab '%n'"],
                       capture_output=True, text=True)
with (ROOT/'trust-output.log').open('a') as log:
    log.write('\nAfter rejection, remote query:\n'+query.stdout+query.stderr)
assert not {'os-dhcp-lease-alert', 'os-dhcp-lease-alert-repo'}.intersection(query.stdout.splitlines()), 'Rejected catalogue is still queryable'
print('PASS: the real pkg client rejected the catalogue under an unrelated public key.')
(ROOT/'trust-result.json').write_text(json.dumps({'untrusted_key_rejected': True,
    'rejected_catalogue_unqueryable': True, 'update_exit_code': result.returncode}, indent=2)+'\n')
