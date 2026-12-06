"""Cookie/CSRF-aware web client restricted to the isolated lab appliance."""
from html.parser import HTMLParser
import http.cookiejar
import ssl
import urllib.parse
import urllib.request

BASE = 'https://192.168.1.1'

class Form(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = {}
        self.inputs = []
        self.select = None
        self.options = []
        self.multiple = False
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        name = attrs.get('name')
        if tag == 'input' and name:
            self.inputs.append(attrs)
            if attrs.get('type') not in ('checkbox', 'radio') or 'checked' in attrs:
                self.fields[name] = attrs.get('value', '')
        elif tag == 'select' and name:
            self.select, self.options = name, []
            self.multiple = 'multiple' in attrs
        elif tag == 'option' and self.select:
            self.options.append(attrs)

    def handle_endtag(self, tag):
        if tag == 'select' and self.select:
            selected = [item.get('value', '') for item in self.options if 'selected' in item]
            if selected:
                self.fields[self.select] = selected if len(selected) > 1 else selected[0]
            elif self.multiple:
                self.fields[self.select] = []
            elif self.options:
                self.fields[self.select] = self.options[0].get('value', '')
            self.select = None

class Session:
    def __init__(self):
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies),
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        form = Form(self.get('/'))
        form.fields.update(usernamefld='root', passwordfld='opnsense', login='Login')
        self.post('/', form.fields)

    def get(self, path):
        if not path.startswith('/') or path.startswith('//'):
            raise ValueError('Only isolated guest paths are allowed')
        return self.opener.open(BASE+path, timeout=20).read().decode('utf-8', errors='replace')

    def post(self, path, fields):
        if not path.startswith('/') or path.startswith('//'):
            raise ValueError('Only isolated guest paths are allowed')
        request = urllib.request.Request(BASE+path, urllib.parse.urlencode(fields, doseq=True).encode(),
            headers={'Referer': BASE+path, 'Origin': BASE})
        return self.opener.open(request, timeout=30).read().decode('utf-8', errors='replace')

if __name__ == '__main__':
    session = Session()
    html = session.get('/system_advanced_admin.php')
    form = Form(html)
    print('Management page authenticated:', 'passwordfld' not in form.fields)
    for item in form.inputs:
        if any(word in item.get('name', '') for word in ('ssh', 'permitroot', 'passwordauth')):
            print({key: value for key, value in item.items() if key in ('name', 'type', 'checked')})
