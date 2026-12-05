"""Validate static integration files without requiring an OPNsense runtime."""
import configparser
from pathlib import Path
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
for filename in root.glob('src/**/*.xml'):
    ET.parse(filename)
actions = configparser.ConfigParser(delimiters=(':',), interpolation=None)
actions.read(root/'src/opnsense/service/conf/actions.d/actions_dhcpleasealert.conf')
assert set(actions.sections()) == {'start', 'stop', 'restart', 'test'}
for name in actions.sections():
    assert actions[name]['command'].startswith('/usr/local/')
    assert actions[name]['type'] in ('script', 'script_output')
    assert actions[name]['parameters'] == ''
for filename in root.rglob('*'):
    if filename.is_file() and filename.suffix not in ('.pyc',) and not any(
            part in ('.git', '__pycache__', 'site', 'dist', 'work') for part in filename.relative_to(root).parts):
        assert b'\r\n' not in filename.read_bytes(), f'CRLF would break shell execution: {filename}'
assert b'\\t' not in (root/'Makefile').read_bytes(), 'Makefile contains literal escaped tabs'
print('XML, configd actions and source line endings validated.')
