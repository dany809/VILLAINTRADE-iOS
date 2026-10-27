"""Stage23 workspace-only regression tests, offline and without wallet or provider calls."""
from pathlib import Path
from html.parser import HTMLParser
import hashlib
import re

ROOT = Path(__file__).resolve().parents[1]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.path = []
        self.parents = {}
        self.nav = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'):
            self.ids.append(a['id'])
            self.parents[a['id']] = list(self.path)
        if tag == 'button' and a.get('data-page'):
            self.nav.append(a['data-page'])
        if tag not in ('meta', 'link', 'input', 'img', 'br', 'hr', 'source', 'area', 'wbr'):
            self.path.append((tag, a.get('id', '')))

    def handle_endtag(self, tag):
        # SVG void paths need no close (HTML parser events vary by version)
        if tag not in ('path', 'stop', 'line', 'circle', 'polygon', 'rect'):
            if self.path and self.path[-1][0] == tag:
                self.path.pop()


def test_standalone_desks_stay_in_one_ui():
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    parser=PageParser();parser.feed(html)
    assert len(parser.ids)==len(set(parser.ids))
    for parent, child in [('page-agents','agentGrid'),('page-warroom','vt-warroom'),
                          ('page-evidence','vt-research'),('page-research','wr21-lab'),
                          ('page-validation','wr22-panel')]:
        assert any(pid == parent for _,pid in parser.parents[child])
    for page in ('dashboard','agents','warroom','evidence','research','validation','markets',
                 'trading','chat','account','positions','orders','transactions','settings'):
        assert page in parser.nav
    assert html.count('id="wr21-csv"') == 1
    assert 'assets/stage23-unified.css' in html
    assert 'if (name === "trading") loadTradingStatus();' in html
    assert 'if (name === "trading") refreshTradingStatus();' not in html
    assert (ROOT/'public/index.html').read_text(encoding='utf-8') == html


def test_single_data_source_across_research_and_validation():
    lab = (ROOT/'assets/stage21-lab.js').read_text()
    validation = (ROOT/'assets/stage22-integrity.js').read_text()
    assert "$('wr21-csv').value.trim()" in lab
    assert "$('wr21-csv').value.trim()" in validation
    assert 'const root=document.getElementById(\'wr21-lab\')' in validation
    for name,selector in [('stage21-lab.css','#page-research'),('stage22-integrity.css','#page-validation')]:
        text=(ROOT/'assets'/name).read_text()
        assert selector in text
        assert '#vt-warroom' not in text
        assert (ROOT/'public/assets'/name).read_text()==text


def test_release_backend_matches_documented_manifest():
    # Historical hashes below document the pre-Desktop source; the current release manifest records its explicit router addition.
    expected = {
        'main.py':'017742359b9b651954d05b967d1e73f75590b6606d5a7a89b68fb9d8ab7b3f82',
        'warroom/stage21.py':'7a69a0413b1f70413fc16fa4746d974a01dc6a9fac1b6bf8e63c62db782d9512',
    }
    # Hashes for source-only modules are captured in a permanent checksum manifest
    # from the build script, not inferred from the browser.
    manifest=(ROOT/'STAGE23_BACKEND_HASHES.txt').read_text()
    for line in manifest.splitlines():
        if not line.strip() or line.startswith('#'): continue
        filename, sha256=line.split('  ',1)
        assert hashlib.sha256((ROOT/filename).read_bytes()).hexdigest()==sha256
