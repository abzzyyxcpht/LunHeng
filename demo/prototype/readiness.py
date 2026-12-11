"""Check the files used to open the workbench and its built-in manuscript."""
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit


class _PageResources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()
        self.has_workspace = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id') == 'workspace':
            self.has_workspace = True
        url = attrs.get('src') if tag == 'script' else None
        if tag == 'link' and 'stylesheet' in (attrs.get('rel') or '').lower().split():
            url = attrs.get('href')
        if url:
            parts = urlsplit(url)
            if not parts.netloc and not parts.scheme and parts.path:
                self.paths.add(unquote(parts.path).lstrip('/'))


def missing_assets(web):
    """Return relative diagnostic names, without reading credentials or opening a session."""
    missing = []
    page = _PageResources()
    try:
        page.feed((web / 'index.html').read_text(encoding='utf-8-sig'))
        page.close()
        if not page.has_workspace:
            missing.append('web/index.html')
    except (OSError, UnicodeError, ValueError):
        missing.append('web/index.html')
    def readable_file(asset):
        try:
            return asset.is_file() and asset.stat().st_size > 0
        except OSError:
            return False

    base = web.resolve()
    for path in sorted(page.paths):
        asset = web / path
        if not asset.resolve().is_relative_to(base) or not readable_file(asset):
            missing.append('web/' + path)
    for name in ('sample.json', 'sample_revision.json'):
        asset = web.parent / 'data' / name
        if not readable_file(asset):
            missing.append('data/' + name)
    return missing
