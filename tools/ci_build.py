"""Entry point invoked by GitHub Actions over SSH on the build VM."""
import json
from pathlib import Path
import subprocess
import tarfile

root = Path(__file__).resolve().parents[1]
cfg = json.loads((root/'.build-config.json').read_text())
subprocess.run([
    '/usr/local/bin/python3', str(root/'tools/build_repository.py'),
    '--series', cfg['SERIES'], '--plugins-ref', cfg['PLUGINS_REF'],
    '--base-url', cfg['BASE_URL'], '--maintainer', cfg['MAINTAINER'],
    '--key', str(Path.home()/'.config/dhcpleasealert/repo.key'),
    '--output', str(root/'site'),
], check=True)
with tarfile.open(root/'site.tar.gz', 'w:gz') as archive:
    archive.add(root/'site', arcname='.')
