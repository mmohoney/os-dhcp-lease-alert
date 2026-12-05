"""Build portable source archives; no connection to a firewall is made."""
import hashlib
from pathlib import Path
import tarfile
import zipfile

root = Path(__file__).resolve().parents[1]
output = root.parent/'dist'
output.mkdir(exist_ok=True)
files = sorted(p for p in root.rglob('*') if p.is_file()
               and not any(part in ('.git', '__pycache__', 'work', 'site', 'dist') for part in p.relative_to(root).parts)
               and p.suffix not in ('.key', '.pem', '.p12') and p.name != '.build-config.json')
tar_path = output/'os-dhcp-lease-alert-0.1.0.tar.gz'
zip_path = output/'os-dhcp-lease-alert-0.1.0.zip'
with tarfile.open(tar_path, 'w:gz') as archive:
    for filename in files:
        name = root.name+'/'+filename.relative_to(root).as_posix()
        info = archive.gettarinfo(str(filename), arcname=name)
        info.uid = info.gid = 0
        info.uname = info.gname = 'root'
        relative = filename.relative_to(root).as_posix()
        executable = (filename.suffix == '.sh' or filename.name.startswith('+')
                      or relative.startswith(('src/etc/rc.d/', 'src/etc/rc.syshook.d/')))
        info.mode = 0o755 if executable else 0o644
        with filename.open('rb') as stream:
            archive.addfile(info, stream)
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
    for filename in files:
        archive.write(filename, root.name+'/'+filename.relative_to(root).as_posix())
for filename in (tar_path, zip_path):
    with (output/'SHA256SUMS').open('a' if filename == zip_path else 'w') as stream:
        stream.write(hashlib.sha256(filename.read_bytes()).hexdigest()+'  '+filename.name+'\n')
    print(filename)
