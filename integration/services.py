"""Local-only package mirror and SMTP capture sink for the isolated guest."""
from pathlib import Path
import email.policy
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import socketserver
import threading
import time

import os
from common import LAB_ROOT, RUN_ROOT
ROOT = RUN_ROOT
PACKAGE_ROOT = Path(os.environ.get('OPNSENSE_LAB_PACKAGE_DIR', LAB_ROOT/'packages'))
CAPTURE = ROOT/'smtp-capture.jsonl'

class PackageHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PACKAGE_ROOT), **kwargs)

class SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(20)
        sender, recipients = '', []
        self.wfile.write(b'220 isolated-lab SMTP capture only\r\n')
        while True:
            raw = self.rfile.readline(65536)
            if not raw:
                return
            command = raw.decode('utf-8', errors='replace').strip()
            verb = command.split(' ', 1)[0].upper()
            if verb in ('EHLO', 'HELO'):
                self.wfile.write(b'250 isolated-lab\r\n')
            elif verb == 'MAIL':
                sender, recipients = command, []
                self.wfile.write(b'250 OK\r\n')
            elif verb == 'RCPT':
                recipients.append(command)
                self.wfile.write(b'250 OK\r\n')
            elif verb == 'DATA':
                mode = ROOT/'smtp-mode.txt'
                if mode.exists() and mode.read_text().strip() == 'reject':
                    self.wfile.write(b'451 temporary test failure\r\n')
                    continue
                self.wfile.write(b'354 end with dot\r\n')
                lines = []
                while True:
                    line = self.rfile.readline(65536)
                    if line in (b'.\r\n', b'.\n'):
                        break
                    if not line:
                        return
                    lines.append(line[1:] if line.startswith(b'..') else line)
                message = BytesParser(policy=email.policy.default).parsebytes(b''.join(lines))
                item = {'time': time.time(), 'sender': sender, 'recipients': recipients,
                        'subject': str(message['Subject']), 'message_id': str(message['Message-ID']),
                        'body': message.get_body(preferencelist=('plain',)).get_content()}
                with CAPTURE.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(item)+'\n')
                self.wfile.write(b'250 captured locally; never forwarded\r\n')
            elif verb == 'QUIT':
                self.wfile.write(b'221 goodbye\r\n')
                return
            elif verb in ('RSET', 'NOOP'):
                self.wfile.write(b'250 OK\r\n')
            else:
                self.wfile.write(b'502 unsupported\r\n')

class SMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

if __name__ == '__main__':
    smtp = SMTPServer(('192.168.1.2', 2525), SMTPHandler)
    http = ThreadingHTTPServer(('192.168.1.2', 8000), PackageHandler)
    threading.Thread(target=smtp.serve_forever, daemon=True).start()
    print('Isolated services: package mirror :8000, SMTP capture :2525', flush=True)
    http.serve_forever()
