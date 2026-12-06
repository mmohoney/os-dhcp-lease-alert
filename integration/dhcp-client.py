"""One synthetic DHCPv4 client, relayed only on the isolated lab LAN."""
from common import RUN_ROOT
import argparse
import ipaddress
import json
from pathlib import Path
import secrets
import socket
import struct

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--mac', default='02:00:00:26:07:01')
parser.add_argument('--hostname', default='codex-lab-client')
parser.add_argument('--direct', action='store_true', help='Use a broadcast-reply client on UDP 68')
args = parser.parse_args()
mac = bytes.fromhex(args.mac.replace(':', ''))
if len(mac) != 6:
    raise SystemExit('A six-byte MAC address is required')
xid = secrets.randbits(32)
relay = socket.inet_aton('192.168.1.2')
zero = bytes(4)
header = struct.pack('!BBBBIHH4s4s4s4s16s64s128s',
                     1, 1, 6, 0 if args.direct else 1, xid, 0, 0x8000 if args.direct else 0,
                     zero, zero, zero, zero if args.direct else relay,
                     mac.ljust(16, b'\0'), bytes(64), bytes(128))

def packet(kind, extras=b''):
    name = args.hostname.encode('ascii')[:63]
    return header+b'\x63\x82\x53\x63'+bytes([53, 1, kind, 12, len(name)])+name+extras+b'\xff'

def options(data):
    result = {}
    pos = 240
    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag == 255:
            break
        if tag == 0:
            continue
        length = data[pos]
        pos += 1
        result[tag] = data[pos:pos+length]
        pos += length
    return result

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
    client.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    client.bind(('0.0.0.0', 68) if args.direct else ('192.168.1.2', 67))
    client.settimeout(10)

    def exchange(payload, expected):
        client.sendto(payload, ('192.168.1.1', 67))
        while True:
            data, source = client.recvfrom(4096)
            if source[0] != '192.168.1.1' or len(data) < 240:
                continue
            if struct.unpack('!I', data[4:8])[0] != xid:
                continue
            opts = options(data)
            if opts.get(53) == bytes([expected]):
                return data, opts
            raise RuntimeError('Unexpected DHCP response type: '+repr(opts.get(53)))

    offer, offer_opts = exchange(packet(1), 2)
    offered = offer[16:20]
    request_options = bytes([50, 4])+offered+bytes([54, 4])+offer_opts[54]
    ack, ack_opts = exchange(packet(3, request_options), 5)
    result = {'mac': args.mac, 'hostname': args.hostname,
              'address': str(ipaddress.IPv4Address(ack[16:20])),
              'server': str(ipaddress.IPv4Address(ack_opts[54])),
              'lease_seconds': struct.unpack('!I', ack_opts[51])[0]}
    print(json.dumps(result, indent=2))
    (RUN_ROOT/'dhcp-client.json').write_text(json.dumps(result, indent=2)+'\n')
