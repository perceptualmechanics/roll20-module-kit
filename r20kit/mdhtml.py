"""Markdown to HTML for handouts and bios, Python standard library only.

The source tooling used the third-party `markdown` package with its `tables` extension, after doubling 2-space list
indents so nested lists nest. This is a small stand-in that covers what handouts and character sheets use:
ATX headings, paragraphs, **bold**, *italic*, `code`, [links](url), bullet and numbered lists (nested by indent),
pipe tables, blockquotes and horizontal rules. Anything else passes through as paragraph text, HTML-escaped. A link is
made only to a web, mail or relative address, its URL escaped as an attribute; any other stays as its escaped text.
The output is deterministic, which is what the fingerprints need.
"""
import html
import re

_CODE = re.compile(r'`([^`]+)`')
_LINK = re.compile(r'\[([^\]]+)\]\(([^)\s]+)\)')
_EMPHASIS = [
    (re.compile(r'\*\*(.+?)\*\*'), r'<strong>\1</strong>'),
    (re.compile(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])'), r'<em>\1</em>'),
    (re.compile(r'(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])'), r'<em>\1</em>'),
]
_SCHEME = re.compile(r'^([A-Za-z][A-Za-z0-9+.-]*):')
SAFE_SCHEMES = ('http', 'https', 'mailto')   # a link elsewhere (javascript:, data:) would run or load in the reader's tab
_HELD = re.compile('\x00(\\d+)\x00')


def safe_url(url):
    """A web, mail or relative link, with no control characters (a browser drops those from a scheme)."""
    m = _SCHEME.match(url)
    return (not m or m.group(1).lower() in SAFE_SCHEMES) and not re.search(r'[\x00-\x1f\x7f]', url)


def _emphasis(text):
    for rx, sub in _EMPHASIS:
        text = rx.sub(sub, text)
    return text


def inline(text):
    """Code spans first, literal; then links, whose URL becomes an escaped attribute; then emphasis on the rest. Each
    finished piece is held out of the later rules behind a NUL-delimited index, so no rule runs inside another's output."""
    held = []

    def hold(s):
        held.append(s)
        return '\x00%d\x00' % (len(held) - 1)

    text = text.replace('\x00', '\ufffd')
    text = _CODE.sub(lambda m: hold('<code>' + html.escape(m.group(1), quote=False) + '</code>'), text)

    def link(m):
        if not safe_url(m.group(2)):
            return m.group(0)
        return hold('<a href="%s">%s</a>' % (html.escape(m.group(2)), _emphasis(html.escape(m.group(1), quote=False))))
    text = _emphasis(html.escape(_LINK.sub(link, text), quote=False))
    while _HELD.search(text):             # a link's label may hold a code span
        text = _HELD.sub(lambda m: held[int(m.group(1))], text)
    return text


_LIST = re.compile(r'^( *)([-*+]|\d+[.)]) +(.*)$')
_HEAD = re.compile(r'^(#{1,6}) +(.*?) *#*$')
_HR = re.compile(r'^ {0,3}([-*_])( *\1){2,} *$')
_TROW = re.compile(r'^\s*\|.*\|\s*$')
_TSEP = re.compile(r'^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$')


def _cells(row):
    row = row.strip()
    if row.startswith('|'):
        row = row[1:]
    if row.endswith('|'):
        row = row[:-1]
    return [c.strip() for c in row.split('|')]


def _table(lines):
    head = _cells(lines[0])
    out = ['<table>', '<thead>', '<tr>'] + ['<th>%s</th>' % inline(c) for c in head] + ['</tr>', '</thead>', '<tbody>']
    for row in lines[2:]:
        out += ['<tr>'] + ['<td>%s</td>' % inline(c) for c in _cells(row)] + ['</tr>']
    return '\n'.join(out + ['</tbody>', '</table>'])


def _list(lines):
    """lines: list items and their continuation lines. Nesting by indent (2 or more spaces deeper than the parent)."""
    items = []   # (indent, ordered, text)
    for ln in lines:
        m = _LIST.match(ln)
        if m:
            items.append([len(m.group(1)), m.group(2)[0].isdigit(), m.group(3)])
        elif items:
            items[-1][2] += ' ' + ln.strip()

    def render(i, indent):
        """The list at this indent from item i. A change between numbered and bulleted closes it and opens the other
        kind, as CommonMark does."""
        ordered = items[i][1]
        out = ['<ol>' if ordered else '<ul>']
        while i < len(items) and items[i][0] >= indent:
            if items[i][0] > indent:   # deeper than a sibling with no parent at this level: treat as a sibling
                indent = items[i][0]
            if items[i][1] != ordered:
                out += ['</ol>' if ordered else '</ul>', '<ul>' if ordered else '<ol>']
                ordered = items[i][1]
            text = inline(items[i][2])
            i += 1
            if i < len(items) and items[i][0] > indent:
                sub, i = render(i, items[i][0])
                out.append('<li>' + text + '\n' + sub + '\n</li>')
            else:
                out.append('<li>' + text + '</li>')
        out.append('</ol>' if ordered else '</ul>')
        return '\n'.join(out), i

    html_out, _ = render(0, items[0][0])
    return html_out


def markdown(md):
    lines = md.replace('\r\n', '\n').replace('\t', '    ').split('\n')
    blocks, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        m = _HEAD.match(ln)
        if m:
            n = len(m.group(1))
            blocks.append('<h%d>%s</h%d>' % (n, inline(m.group(2)), n))
            i += 1
            continue
        if _HR.match(ln):
            blocks.append('<hr />')
            i += 1
            continue
        if _TROW.match(ln) and i + 1 < len(lines) and _TSEP.match(lines[i + 1]):
            j = i + 2
            while j < len(lines) and _TROW.match(lines[j]):
                j += 1
            blocks.append(_table(lines[i:j]))
            i = j
            continue
        if ln.lstrip().startswith('>'):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith('>'):
                j += 1
            inner = '\n'.join(re.sub(r'^\s*> ?', '', x) for x in lines[i:j])
            blocks.append('<blockquote>\n' + markdown(inner) + '\n</blockquote>')
            i = j
            continue
        if _LIST.match(ln):
            j = i + 1
            while j < len(lines) and lines[j].strip() and (_LIST.match(lines[j]) or lines[j].startswith(' ')):
                j += 1
            blocks.append(_list(lines[i:j]))
            i = j
            continue
        j = i + 1
        while j < len(lines) and lines[j].strip() and not (_HEAD.match(lines[j]) or _LIST.match(lines[j]) or _HR.match(lines[j])
                                                           or lines[j].lstrip().startswith('>') or _TROW.match(lines[j])):
            j += 1
        blocks.append('<p>' + inline(' '.join(x.strip() for x in lines[i:j])) + '</p>')
        i = j
    return '\n'.join(blocks)
