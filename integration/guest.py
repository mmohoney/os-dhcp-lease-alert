"""Verified SSH command/file transfer helper for the isolated lab guest only."""
from pathlib import Path
import sys
import shlex
from common import LAB_ROOT, RUN_ROOT
sys.path.insert(0, str(LAB_ROOT/'python'))
import paramiko

root = LAB_ROOT
client = paramiko.SSHClient()
client.load_host_keys(str(root/'known_hosts'))
client.set_missing_host_key_policy(paramiko.RejectPolicy())
client.connect('192.168.1.1', username='root', password='opnsense',
               allow_agent=False, look_for_keys=False, timeout=10)
try:
    if sys.argv[1] == '--put':
        with client.open_sftp() as sftp:
            sftp.put(sys.argv[2], sys.argv[3])
        print('Transferred lab file:', Path(sys.argv[2]).name, '->', sys.argv[3])
    else:
        command = sys.argv[1]
        with (RUN_ROOT/'guest-commands.log').open('a', encoding='utf-8') as log:
            log.write(command+'\n')
        _, stdout, stderr = client.exec_command('sh -c '+shlex.quote(command), timeout=60)
        print(stdout.read().decode(errors='replace'), end='')
        print(stderr.read().decode(errors='replace'), end='', file=sys.stderr)
        raise SystemExit(stdout.channel.recv_exit_status())
finally:
    client.close()
