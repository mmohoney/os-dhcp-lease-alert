#!/usr/local/bin/python3
# SPDX-License-Identifier: BSD-2-Clause
"""Read-only DHCPv4 discovery with a durable, at-least-once SMTP outbox."""

import argparse
import csv
import hashlib
import io
import ipaddress
import json
import logging
import logging.handlers
import os
from pathlib import Path
import re
import signal
import smtplib
import socket
import ssl
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

LOG = logging.getLogger('dhcpleasealert')
DEFAULT_PATHS = {'dnsmasq': '/var/db/dnsmasq.leases',
                 'kea': '/var/db/kea/kea-leases4.csv',
                 'isc': '/var/dhcpd/var/db/dhcpd.leases'}
STATE_DIR = Path('/conf/dhcpleasealert')


def clean(value):
    """Client-controlled names are plain, bounded text, never headers or code."""
    return ''.join(c for c in str(value) if c.isprintable())[:255]


def identity(mac, client_id=''):
    mac = mac.strip().lower().replace('-', ':')
    if re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}', mac):
        if mac not in ('00:00:00:00:00:00', 'ff:ff:ff:ff:ff:ff'):
            return 'mac:' + mac
    cid = client_id.strip().lower().replace(':', '').replace('-', '')
    if cid and cid != '*' and re.fullmatch(r'[0-9a-f]+', cid) and len(cid) % 2 == 0:
        if len(cid) == 14 and cid.startswith('01'):
            return identity(':'.join(cid[i:i+2] for i in range(2, 14, 2)))
        return 'client:' + cid
    return None


def record(address, mac, hostname, backend, expires, client_id=''):
    address = str(ipaddress.IPv4Address(address))
    key = identity(mac, client_id)
    if key is None:
        return None
    return {'identity': key, 'address': address, 'mac': clean(mac.lower()),
            'hostname': clean(hostname) if hostname != '*' else '',
            'backend': backend, 'expires': expires}


def dnsmasq(text, now):
    latest = {}
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0] == 'duid':
            continue
        if len(parts) != 5:
            raise ValueError('Incomplete Dnsmasq lease record')
        expiry = int(parts[0])
        if ':' in parts[2]:  # DHCPv6 is outside this version's scope.
            continue
        item = record(parts[2], parts[1], parts[3], 'dnsmasq', expiry, parts[4])
        latest[parts[2]] = item if expiry == 0 or expiry > now else None
    return [item for item in latest.values() if item]


def kea(texts, now):
    latest = {}
    for text in texts:
        reader = csv.DictReader(io.StringIO(text), strict=True)
        if not {'address', 'hwaddr', 'valid_lifetime', 'expire'}.issubset(reader.fieldnames or []):
            raise ValueError('Missing Kea memfile CSV header')
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError('Incomplete Kea lease record')
            address = str(ipaddress.IPv4Address(row['address']))
            lifetime, expiry = int(row['valid_lifetime']), int(row['expire'])
            state = int(row.get('state', '0'))
            item = record(address, row['hwaddr'], row.get('hostname', ''),
                          'kea', expiry, row.get('client_id', ''))
            # Later records (including releases and deletes) override older ones.
            latest[address] = item if lifetime > 0 and state == 0 and expiry > now else None
    return [item for item in latest.values() if item]


def isc(text, now):
    # Tokenize quoted strings and comments before matching braces: ISC may put
    # nested on-expiry handlers and braces inside quoted client-hostnames.
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|\#[^\n]*|[{};]|[^\s{};"#]+', text)
    tokens = [token for token in tokens if not token.startswith('#')]
    latest = {}
    index = 0
    while index < len(tokens):
        if tokens[index] != 'lease':
            index += 1
            continue
        if index + 2 >= len(tokens) or tokens[index + 2] != '{':
            raise ValueError('Incomplete ISC lease header')
        address = str(ipaddress.IPv4Address(tokens[index + 1]))
        index += 3
        depth, fields, statement = 1, {}, []
        while index < len(tokens) and depth:
            token = tokens[index]
            index += 1
            if token == '{':
                depth += 1
                statement = []
            elif token == '}':
                depth -= 1
                statement = []
            elif depth == 1 and token == ';':
                if statement:
                    fields[statement[0]] = statement[1:]
                statement = []
            elif depth == 1:
                statement.append(token)
        if depth:
            raise ValueError('Incomplete ISC lease body')
        latest[address] = None
        if fields.get('binding') != ['state', 'active']:
            continue
        end = fields.get('ends', [])
        if end == ['never']:
            expiry = 0
        elif len(end) == 2 and end[0] == 'epoch':
            expiry = int(end[1])
        elif len(end) == 3:
            expiry = int(datetime.strptime(' '.join(end[1:]), '%Y/%m/%d %H:%M:%S')
                         .replace(tzinfo=timezone.utc).timestamp())
        else:
            raise ValueError('Missing or unsupported ISC lease end time')
        if expiry and expiry <= now:
            continue
        hw = fields.get('hardware', [])
        host = ' '.join(fields.get('client-hostname', []))
        if host.startswith('"') and host.endswith('"'):
            host = host[1:-1]
        latest[address] = record(address, hw[1] if len(hw) == 2 else '', host, 'isc', expiry)
    return [item for item in latest.values() if item]


def file_signature(paths):
    result = []
    for path in paths:
        try:
            stat = path.stat()
            result.append((str(path), stat.st_ino, stat.st_size, stat.st_mtime_ns))
        except FileNotFoundError:
            result.append((str(path), None))
    return result


def read_source(backend, filename, now):
    base = Path(filename)
    # Match Kea's recovery order: completed supersedes .2 and .1, then the
    # current journal wins. Never read the partially written .output file.
    candidates = ([Path(str(base) + suffix) for suffix in ('.completed', '.2', '.1', '')]
                  if backend == 'kea' else [base])
    before = file_signature(candidates)
    if not base.exists():
        raise FileNotFoundError('Selected DHCP lease database is unavailable')
    selected = candidates
    if backend == 'kea':
        selected = [candidates[0], base] if candidates[0].exists() else candidates[1:]
    texts = [p.read_text(encoding='utf-8', errors='replace') for p in selected if p.exists()]
    if before != file_signature(candidates):
        raise ValueError('Lease files changed during snapshot; retry next poll')
    if backend == 'kea':
        return kea(texts, now)
    return {'dnsmasq': dnsmasq, 'isc': isc}[backend](texts[0], now)


def load_config(filename='/conf/config.xml'):
    tree = ET.parse(filename).getroot()
    section = tree.find('dhcpleasealert')
    cfg = {child.tag: child.text or '' for child in section} if section is not None else {}
    cfg['enabled'] = cfg.get('enabled', '0') == '1'
    cfg['interval'] = int(cfg.get('interval', '30'))
    if not 10 <= cfg['interval'] <= 3600:
        raise ValueError('Poll interval must be 10 to 3600 seconds')
    cfg['label'] = clean(tree.findtext('system/hostname', socket.gethostname()))
    backend = cfg.get('backend', 'auto')
    if backend not in ('auto', *DEFAULT_PATHS):
        raise ValueError('Unsupported DHCP backend')
    active = []
    # Dnsmasq may serve DNS or IPv6 only. Match the template's IPv4 range
    # selection so an unused lease database cannot block another DHCP server.
    dnsmasq_ipv4 = any(entry.findtext('start_addr') and ':' not in entry.findtext('start_addr')
                       for entry in tree.findall('dnsmasq/dhcp_ranges'))
    if tree.findtext('dnsmasq/enable', '0') == '1' and dnsmasq_ipv4:
        active.append('dnsmasq')
    if tree.findtext('OPNsense/Kea/dhcp4/general/enabled', '0') == '1':
        active.append('kea')
    if any(entry.find('enable') is not None and entry.findtext('enable', '') != '0'
           for entry in tree.findall('dhcpd/*')):
        active.append('isc')
    cfg['sources'] = [(name, cfg.get(name + '_path') or DEFAULT_PATHS[name])
                      for name in (active if backend == 'auto' else [backend])]
    return cfg


def validate_mail(cfg):
    for key in ('smtp_host', 'sender', 'recipients'):
        if not cfg.get(key) or '\r' in cfg[key] or '\n' in cfg[key]:
            raise ValueError('Missing or invalid SMTP setting: ' + key)
    recipients = [s.strip() for s in cfg['recipients'].split(',')]
    for address in [cfg['sender'], *recipients]:
        if not re.fullmatch(r'[^\s<>@,]+@[^\s<>@,]+', address):
            raise ValueError('Use bare email addresses without display names')
    if not 1 <= int(cfg.get('smtp_port', '587')) <= 65535:
        raise ValueError('Invalid SMTP port')
    mode = cfg.get('tls', 'starttls')
    if mode not in ('starttls', 'ssl', 'plain'):
        raise ValueError('Invalid SMTP transport')
    if mode == 'plain' and (cfg.get('username') or cfg.get('password')):
        raise ValueError('SMTP authentication requires TLS')
    return recipients


def send_mail(cfg, entries, test=False):
    recipients = validate_mail(cfg)
    message = EmailMessage()
    message['From'] = cfg['sender']
    message['To'] = ', '.join(recipients)
    message['Date'] = formatdate(localtime=False)
    message['Subject'] = ('DHCP Lease Alert test' if test else
                          f"[{cfg['label']}] {len(entries)} new DHCP device(s)")
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    message['Message-ID'] = (make_msgid(idstring='dhcpleasealert-test') if test else
                             f'<dhcpleasealert.{digest}@localhost>')
    lines = ['DHCP Lease Alert test email.' if test else
             'Previously unseen DHCPv4 devices were observed.', '', 'Firewall: ' + cfg['label']]
    for item in entries:
        lines += ['', 'IP address: ' + item['address'], 'Identity: ' + item['identity'],
                  'Hostname: ' + (item['hostname'] or '(not supplied)'),
                  'DHCP server: ' + item['backend'],
                  'First observed (UTC): ' + item['first_seen']]
    message.set_content('\n'.join(lines))
    context = ssl.create_default_context()
    smtp_class = smtplib.SMTP_SSL if cfg.get('tls', 'starttls') == 'ssl' else smtplib.SMTP
    kwargs = {'timeout': 20}
    if smtp_class is smtplib.SMTP_SSL:
        kwargs['context'] = context
    with smtp_class(cfg['smtp_host'], int(cfg.get('smtp_port', '587')), **kwargs) as server:
        server.ehlo()
        if cfg.get('tls', 'starttls') == 'starttls':
            server.starttls(context=context)
            server.ehlo()
        if cfg.get('username'):
            server.login(cfg['username'], cfg.get('password', ''))
        refused = server.send_message(message)
        if refused:
            raise smtplib.SMTPException('Some recipients refused the message')


def load_state(filename):
    if not filename.exists():
        return {'version': 1, 'initialized': False, 'seen': {}, 'pending': {}}
    state = json.loads(filename.read_text(encoding='utf-8'))
    if (state.get('version') != 1 or not isinstance(state.get('seen'), dict)
            or not isinstance(state.get('pending'), dict)
            or not isinstance(state.get('initialized'), bool)):
        raise ValueError('Invalid device history; restore a backup instead of resetting silently')
    return state


def save_state(filename, state):
    filename.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.state-', dir=filename.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(state, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, filename)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def discover(state, leases, now):
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat()
    changed = not state['initialized']
    for lease in leases:
        key = lease['identity']
        if key in state['seen']:
            continue
        entry = dict(lease, first_seen=stamp)
        state['seen'][key] = entry
        if state['initialized']:
            state['pending'][key] = entry
        changed = True
    state['initialized'] = True
    return changed


def deliver(state, filename, cfg, sender=send_mail):
    # Bound each message; drain at most one batch per poll during an outage.
    entries = list(state['pending'].values())[:100]
    if not entries:
        return
    sender(cfg, entries)
    for item in entries:
        del state['pending'][item['identity']]
    save_state(filename, state)
    LOG.info('Email accepted for %d new device(s)', len(entries))


def cycle(cfg, filename, now=None, sender=send_mail):
    state = load_state(filename)
    now = time.time() if now is None else now
    try:
        if not cfg['sources']:
            raise ValueError('No enabled DHCPv4 backend; choose a backend explicitly if needed')
        leases = []
        for backend, path in cfg['sources']:
            leases.extend(read_source(backend, path, now))
        if discover(state, leases, now):
            # Persist discoveries BEFORE attempting SMTP so failures remain queued.
            save_state(filename, state)
    except (OSError, ValueError, csv.Error):
        # An unavailable lease database must not prevent delivery of the outbox.
        deliver(state, filename, cfg, sender)
        raise
    deliver(state, filename, cfg, sender)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--daemon', action='store_true')
    parser.add_argument('--test-email', action='store_true')
    args = parser.parse_args()
    handler = logging.handlers.SysLogHandler(address='/var/run/log')
    handler.setFormatter(logging.Formatter('dhcpleasealert: %(message)s'))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    if args.test_email:
        try:
            send_mail(load_config(), [], test=True)
            print('Test email accepted by SMTP server.')
            return 0
        except Exception as exc:
            LOG.error('Test email failed (%s)', type(exc).__name__)
            print('Test email failed. Check SMTP settings, DNS and connectivity; see system log.')
            return 1
    import fcntl  # FreeBSD; parser and state tests also run on Windows.
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE_DIR / 'monitor.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        running = True

        def stop(_signum, _frame):
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        failures = 0
        while running:
            interval = 30
            try:
                cfg = load_config()
                interval = cfg['interval']
                if cfg['enabled']:
                    validate_mail(cfg)
                    cycle(cfg, STATE_DIR / 'state.json')
                failures = 0
            except Exception as exc:
                failures += 1
                # Never log exception text: SMTP errors may echo credentials or
                # addresses. Log at most once per 10 failed polls.
                if failures == 1 or failures % 10 == 0:
                    LOG.error('Monitor failed (%s); check DHCP paths, state and SMTP settings',
                              type(exc).__name__)
                if not args.daemon:
                    return 1
            if not args.daemon:
                break
            # Exponential retry delay, bounded at 15 minutes.
            delay = min(900, interval * (2 ** min(failures - 1, 5))) if failures else interval
            for _ in range(delay):
                if not running:
                    break
                time.sleep(1)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
