"""LaTeX source import: headings, prose paragraphs, captions and tabular tables.

The source is read as text. It is never compiled or executed: no ``\\input``
file is opened, no user macro is expanded, and a command outside a fixed list
of formatting commands keeps only its last braced argument. Every block keeps
the 1-based source line range it came from, so a reader can check the derived
text against the ``.tex`` file. Display mathematics is shown as a placeholder
and never read for numbers; inline mathematics keeps its digits and relation
signs (``$p<0.05$`` reads as ``p<0.05``).

No model, network, randomness or clock.
"""
from __future__ import annotations

import posixpath
import re
from bisect import bisect_right
from pathlib import PurePosixPath

try:
    from .tables import CARRY
except ImportError:  # pragma: no cover - direct module use
    from tables import CARRY

MAX_SOURCE_CHARS = 600000
MATH_PLACEHOLDER = '［公式］'
TABLE_ENVS = ('table', 'table*', 'sidewaystable', 'sidewaystable*', 'wraptable')
TABULAR_ENVS = ('tabular', 'tabular*', 'tabularx', 'tabulary', 'longtable', 'longtable*', 'tblr')
FIGURE_ENVS = ('figure', 'figure*', 'wrapfigure', 'sidewaysfigure')
MATH_ENVS = ('equation', 'equation*', 'align', 'align*', 'alignat', 'alignat*', 'gather', 'gather*',
             'multline', 'multline*', 'eqnarray', 'eqnarray*', 'displaymath', 'flalign', 'flalign*', 'math')
DROPPED_ENVS = ('algorithm', 'algorithm*', 'algorithmic', 'algorithm2e', 'lstlisting', 'verbatim', 'verbatim*',
                'minted', 'tikzpicture', 'comment', 'filecontents', 'filecontents*', 'thebibliography*')
LIST_ENVS = ('itemize', 'enumerate', 'description', 'compactitem', 'compactenum')
SECTIONS = {'part': 0, 'chapter': 0, 'section': 1, 'subsection': 2, 'subsubsection': 3, 'paragraph': 4,
            'subparagraph': 4}
CITE = re.compile(r'(?:[Cc]ite\w*|[Pp]arencite|[Tt]extcite|[Aa]utocite|[Ff]ootcite|nocite)\*?$')
REF = {'ref': '{}', 'autoref': '{kind} {}', 'cref': '{kind} {}', 'Cref': '{kind} {}', 'eqref': '({})',
       'pageref': '{}', 'nameref': '{}', 'vref': '{}'}
KEEP_ONE = {'textbf', 'textit', 'emph', 'texttt', 'textsc', 'textrm', 'textsf', 'textup', 'textmd', 'textnormal',
            'underline', 'uline', 'mbox', 'hbox', 'text', 'mathrm', 'mathbf', 'mathit', 'mathsf', 'mathtt',
            'mathcal', 'mathbb', 'bm', 'boldsymbol', 'ensuremath', 'textsl', 'em', 'makecell', 'shortstack',
            'thead', 'mathnormal', 'operatorname', 'small', 'footnotesize', 'scriptsize', 'tiny', 'large',
            'Large', 'normalsize', 'MakeUppercase', 'MakeLowercase', 'textsuperscript', 'textsubscript'}
DROP_WITH_ARGS = {'label': 1, 'vspace': 1, 'vspace*': 1, 'hspace': 1, 'hspace*': 1, 'includegraphics': 1,
                  'usepackage': 1, 'RequirePackage': 1, 'documentclass': 1, 'bibliographystyle': 1, 'bibliography': 1,
                  'addbibresource': 1, 'input': 1, 'include': 1, 'color': 1, 'cellcolor': 1, 'rowcolor': 1,
                  'columncolor': 1, 'setlength': 2, 'addtolength': 2, 'setcounter': 2, 'addtocounter': 2,
                  'pagestyle': 1, 'thispagestyle': 1, 'author': 1, 'thanks': 1, 'affiliation': 1, 'email': 1,
                  'institute': 1, 'address': 1, 'date': 1, 'keywords': 0, 'newcommand': 2, 'renewcommand': 2,
                  'providecommand': 2, 'DeclareMathOperator': 2, 'definecolor': 3, 'arrayrulecolor': 1,
                  'cmidrule': 1, 'cline': 1, 'hhline': 1, 'specialrule': 3, 'addlinespace': 0, 'resizebox': 2,
                  'scalebox': 1, 'adjustbox': 1, 'raisebox': 1, 'newcolumntype': 2, 'captionsetup': 1,
                  'graphicspath': 1, 'hypersetup': 1, 'geometry': 1, 'pgfplotsset': 1, 'tikzset': 1,
                  'phantom': 1, 'hphantom': 1, 'vphantom': 1, 'linespread': 1, 'fontsize': 2, 'selectfont': 0,
                  'acmConference': 1, 'acmYear': 1, 'copyrightyear': 1, 'acmDOI': 1, 'acmISBN': 1, 'setcopyright': 1}
SYMBOLS = {'%': '%', '&': '&', '$': '$', '#': '#', '_': '_', '{': '{', '}': '}', ',': ' ', ';': ' ', ':': ' ',
           '!': '', ' ': ' ', '\\': ' ', '-': ''}
WORDS = {'ldots': '…', 'dots': '…', 'cdots': '…', 'textendash': '–', 'textemdash': '—', 'textpm': '±', 'pm': '±',
         'mp': '∓', 'times': '×', 'cdot': '·', 'textasciitilde': '~', 'S': '§', 'P': '¶', 'dag': '†', 'dagger': '†',
         'ddag': '‡', 'ddagger': '‡', 'checkmark': '✓', 'cmark': '✓', 'xmark': '✗', 'textdegree': '°',
         'degree': '°', 'leq': '≤', 'le': '≤', 'leqslant': '≤', 'geq': '≥', 'ge': '≥', 'geqslant': '≥', 'neq': '≠',
         'ne': '≠', 'approx': '≈', 'sim': '~', 'simeq': '≃', 'propto': '∝', 'infty': '∞', 'to': '→',
         'rightarrow': '→', 'leftarrow': '←', 'uparrow': '↑', 'downarrow': '↓', 'Rightarrow': '⇒', 'alpha': 'α',
         'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'Delta': 'Δ', 'epsilon': 'ε', 'varepsilon': 'ε', 'eta': 'η',
         'theta': 'θ', 'kappa': 'κ', 'lambda': 'λ', 'mu': 'μ', 'nu': 'ν', 'pi': 'π', 'rho': 'ρ', 'sigma': 'σ',
         'Sigma': 'Σ', 'tau': 'τ', 'phi': 'φ', 'chi': 'χ', 'psi': 'ψ', 'omega': 'ω', 'ast': '*', 'star': '*',
         'quad': ' ', 'qquad': ' ', 'enspace': ' ', 'thinspace': ' ', 'newline': ' ', 'linebreak': ' ',
         'par': ' ', 'and': ', ', 'textbar': '/', 'textbackslash': '\\', 'copyright': '©', 'textregistered': '®',
         'textless': '<', 'textgreater': '>', 'lt': '<', 'gt': '>', 'percent': '%', 'log': 'log', 'exp': 'exp',
         'max': 'max', 'min': 'min', 'arg': 'arg', 'sum': 'Σ', 'prod': 'Π', 'left': '', 'right': '',
         'big': '', 'Big': '', 'bigg': '', 'Bigg': '', 'nolinebreak': '', 'noindent': '', 'centering': '',
         'raggedright': '', 'raggedleft': '', 'hfill': ' ', 'vfill': ' ', 'maketitle': '', 'tableofcontents': '',
         'clearpage': '', 'newpage': '', 'cleardoublepage': '', 'bfseries': '', 'itshape': '', 'scshape': '',
         'ttfamily': '', 'rmfamily': '', 'sffamily': '', 'normalfont': '', 'upshape': '', 'boldmath': '',
         'toprule': '', 'midrule': '', 'bottomrule': '', 'hline': '', 'endhead': '', 'endfirsthead': '',
         'endfoot': '', 'endlastfoot': '', 'morecmidrules': '', 'appendix': '', 'frontmatter': '',
         'mainmatter': '', 'backmatter': '', 'protect': '', 'relax': '', 'xspace': '', 'nobreak': '',
         'smallskip': ' ', 'medskip': ' ', 'bigskip': ' ', 'today': '', 'item': '', 'bf': '', 'it': '', 'rm': '',
         'sc': '', 'tt': '', 'sf': '', 'sl': '', 'displaystyle': '', 'textstyle': '', 'scriptstyle': '',
         'tabularnewline': ' ', 'iffalse': '', 'fi': ''}
ACCENT = re.compile(r"\\(?:['`^\"~=.uvHtcdbk])\s*(?:\{\\?([A-Za-z])\}|\\?([A-Za-z]))")


def _strip_comments(text):
    """Drop each line's unescaped % comment; line count is preserved."""
    lines = []
    for line in text.split('\n'):
        for match in re.finditer('%', line):
            slashes = len(line[:match.start()]) - len(line[:match.start()].rstrip('\\'))
            if slashes % 2 == 0:
                line = line[:match.start()]
                break
        lines.append(line)
    return '\n'.join(lines)


def _group(text, index, opening='{', closing='}'):
    """Content and end index of the balanced group opening at ``text[index]``, else None."""
    if index >= len(text) or text[index] != opening:
        return None
    depth, cursor = 0, index
    while cursor < len(text):
        char = text[cursor]
        if char == '\\':
            cursor += 2
            continue
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[index + 1:cursor], cursor + 1
        cursor += 1
    return None


def _skip_space(text, index):
    while index < len(text) and text[index] in ' \t\n':
        index += 1
    return index


def _arguments(text, index, count, optional=True, parens=False):
    """Read up to ``count`` braced arguments after optional [..] groups; return (args, end).

    ``parens`` also skips a ``(..)`` group, as ``\\cmidrule(lr){2-3}`` has; it is
    off by default so prose in parentheses after a command is never swallowed.
    """
    args, cursor = [], index
    while len(args) < count:
        probe = _skip_space(text, cursor)
        if optional and probe < len(text) and (text[probe] == '[' or parens and text[probe] == '('):
            found = _group(text, probe, text[probe], ']' if text[probe] == '[' else ')')
            if found:
                cursor = found[1]
                continue
        found = _group(text, probe)
        if not found:
            break
        args.append(found[0])
        cursor = found[1]
    return args, cursor


def _environment(text, start):
    """For ``\\begin{name}`` at ``start``: (name, body_start, body_end, end), matching nested same-name envs."""
    head = re.compile(r'\\begin\s*\{([^{}]+)\}').match(text, start)
    if not head:
        return None
    name = head.group(1).strip()
    pattern = re.compile(r'\\(begin|end)\s*\{' + re.escape(name) + r'\}')
    depth = 0
    for match in pattern.finditer(text, start):
        depth += 1 if match.group(1) == 'begin' else -1
        if depth == 0:
            return name, head.end(), match.start(), match.end()
    return name, head.end(), len(text), len(text)


class Converter:
    """Plain text of LaTeX fragments; resolves labels it has numbered and counts what it dropped."""

    def __init__(self, labels=None, macros=None):
        self.labels = labels or {}
        self.macros = macros or {}
        self.depth = 0
        self.unknown = {}
        self.dropped = {}
        self.expanded = 0

    def note(self, kind, name):
        bucket = self.dropped if kind == 'dropped' else self.unknown
        bucket[name] = bucket.get(name, 0) + 1

    def text(self, source, math=False):
        out, index = [], 0
        while index < len(source):
            char = source[index]
            if char == '\\':
                piece, index = self._command(source, index, math)
                out.append(piece)
            elif char == '$' and not math:
                display = source.startswith('$$', index)
                close = source.find('$$' if display else '$', index + (2 if display else 1))
                while close != -1 and source[close - 1] == '\\':
                    close = source.find('$$' if display else '$', close + 1)
                if close == -1:
                    out.append(source[index + 1:])
                    break
                inner = source[index + (2 if display else 1):close]
                out.append(f' {MATH_PLACEHOLDER} ' if display else self.text(inner, math=True))
                if display:
                    self.note('dropped', 'display-math')
                index = close + (2 if display else 1)
            elif char in '{}':
                index += 1
            elif char == '~' and not math:
                out.append(' ')
                index += 1
            elif math and char in '^_':
                found = _group(source, index + 1)
                script = found[0] if found else source[index + 1:index + 2]
                end = found[1] if found else index + 2
                converted = self.text(script, math=True).strip()
                # Footnote marks next to numbers carry no quantity.
                if not re.fullmatch(r'[*†‡§¶✓✗]*', converted):
                    out.append(('^' if char == '^' else '') + converted)
                index = end
            else:
                out.append(char)
                index += 1
        result = ''.join(out)
        if not math:
            result = result.replace('---', '—').replace('--', '–').replace('``', '“').replace("''", '”')
        return result

    def _command(self, source, index, math):
        if index + 1 >= len(source):
            return '', index + 1
        nxt = source[index + 1]
        if not nxt.isalpha() and nxt != '@':
            if nxt in '[(' and not math:
                close = source.find('\\]' if nxt == '[' else '\\)', index + 2)
                end = len(source) if close == -1 else close + 2
                if nxt == '[':
                    self.note('dropped', 'display-math')
                    return f' {MATH_PLACEHOLDER} ', end
                return self.text(source[index + 2:end - 2 if close != -1 else end], math=True), end
            accent = ACCENT.match(source, index)
            if accent:
                return accent.group(1) or accent.group(2), accent.end()
            return SYMBOLS.get(nxt, nxt if nxt not in '[]()' else ''), index + 2
        match = re.compile(r'[A-Za-z@]+\*?').match(source, index + 1)
        name, cursor = match.group(), match.end()
        if name.endswith('*') and name not in DROP_WITH_ARGS and not CITE.match(name):
            name = name[:-1]
        if name == 'begin':
            env = _environment(source, index)
            if env is None:
                return '', cursor
            env_name, body_start, body_end, end = env
            if env_name in MATH_ENVS:
                self.note('dropped', env_name)
                return f' {MATH_PLACEHOLDER} ', end
            if env_name in DROPPED_ENVS or env_name in TABULAR_ENVS:
                self.note('dropped', env_name)
                return ' ', end
            if env_name in ('array', 'cases', 'matrix', 'pmatrix', 'bmatrix', 'smallmatrix'):
                return f' {MATH_PLACEHOLDER} ', end
            return self.text(source[body_start:body_end], math), end
        if name == 'end':
            found = _group(source, _skip_space(source, cursor))
            return '', found[1] if found else cursor
        if CITE.match(name):
            args, end = _arguments(source, cursor, 1)
            keys = ', '.join(key.strip() for key in (args[0] if args else '').split(',') if key.strip())
            return f'[{keys}]', end
        if name in REF:
            args, end = _arguments(source, cursor, 1)
            key = args[0].strip() if args else ''
            number, kind = self.labels.get(key, ('??', ''))
            return REF[name].format(number, kind=kind).strip(), end
        if name in ('footnote', 'footnotetext'):
            args, end = _arguments(source, cursor, 1)
            return (f'（脚注：{self.text(args[0], math).strip()}）' if args else ''), end
        if name == 'url':
            args, end = _arguments(source, cursor, 1, optional=False)
            return (args[0] if args else ''), end
        if name == 'href':
            args, end = _arguments(source, cursor, 2, optional=False)
            return (self.text(args[1], math) if len(args) > 1 else ''), end
        if name in ('frac', 'dfrac', 'tfrac', 'nicefrac', 'sfrac'):
            args, end = _arguments(source, cursor, 2, optional=False)
            parts = [self.text(arg, True).strip() for arg in args]
            return ('/'.join(parts) if len(parts) == 2 else ''.join(parts)), end
        if name == 'sqrt':
            args, end = _arguments(source, cursor, 1)
            return '√' + (self.text(args[0], True) if args else ''), end
        if name in ('textcolor', 'colorbox'):
            args, end = _arguments(source, cursor, 2, optional=False)
            return (self.text(args[1], math) if len(args) > 1 else ''), end
        if name == 'multicolumn':
            args, end = _arguments(source, cursor, 3, optional=False)
            return (self.text(args[2], math) if len(args) > 2 else ''), end
        if name == 'multirow':
            args, end = _arguments(source, cursor, 3)
            return (self.text(args[-1], math) if args else ''), end
        if name == 'diagbox':
            args, end = _arguments(source, cursor, 2)
            return ' / '.join(self.text(arg, math).strip() for arg in args), end
        if name == 'enquote':
            args, end = _arguments(source, cursor, 1)
            return (f'“{self.text(args[0], math)}”' if args else ''), end
        if name in KEEP_ONE:
            args, end = _arguments(source, cursor, 1)
            return (self.text(args[0], math) if args else ''), end
        if name in DROP_WITH_ARGS:
            args, end = _arguments(source, cursor, DROP_WITH_ARGS[name], parens=name == 'cmidrule')
            if name in ('newcommand', 'renewcommand', 'providecommand') and len(args) < 2:
                end = source.find('\n', cursor) if source.find('\n', cursor) != -1 else len(source)
            self.note('dropped', name)
            return ' ', end
        if name in ('def', 'gdef', 'edef', 'let'):
            line_end = source.find('\n', cursor)
            self.note('dropped', name)
            return ' ', len(source) if line_end == -1 else line_end
        if name in self.macros and self.depth < 8:
            # A zero-argument text macro (\newcommand{\ours}{XNet}) is substituted, never run.
            self.depth += 1
            self.expanded += 1
            try:
                return self.text(self.macros[name], math), cursor
            finally:
                self.depth -= 1
        if name in WORDS:
            return WORDS[name], cursor
        # Unknown command: keep the content of its last braced argument, if any.
        args, end = _arguments(source, cursor, 3)
        self.note('unknown', name)
        return (self.text(args[-1], math) if args else ''), end


def _clean(text):
    text = re.sub(r'[ \t\r\f\v]+', ' ', text.replace('\n', ' '))
    text = re.sub(r'\s+([,.;:!，。；：！？)\]）])', r'\1', text)
    text = re.sub(r'([(\[（])\s+', r'\1', text)
    return text.strip()


_RULE = re.compile(r'\s*\\(toprule|midrule|bottomrule|hline|hhline|cline|cmidrule|specialrule|addlinespace|'
                   r'morecmidrules|endhead|endfirsthead|endfoot|endlastfoot|noalign|rowcolor|arrayrulecolor)\b'
                   r'(?:\s*\[[^\]]*\])?')
_RULE_ARGS = {'hhline': 1, 'cline': 1, 'cmidrule': 1, 'specialrule': 3, 'noalign': 1, 'rowcolor': 1, 'arrayrulecolor': 1}
_FULL_RULE = {'toprule', 'midrule', 'bottomrule', 'hline', 'specialrule', 'endhead', 'endfirsthead'}
_ROW_END = re.compile(r'\\(?:\\|tabularnewline(?![A-Za-z@]))')


def _split_rows(body):
    """Split a tabular body on top-level ``\\\\``; return (row_source, full_rule_before) pairs.

    A full-width rule (``\\midrule``, ``\\hline``) above a row is what separates a
    head from the body; partial rules (``\\cmidrule``, ``\\cline``) do not.
    """
    rows, depth, start, index = [], 0, 0, 0
    while index < len(body):
        char = body[index]
        terminator = _ROW_END.match(body, index) if char == '\\' and depth == 0 else None
        if terminator:
            rows.append((body[start:index], start))
            index = terminator.end()
            probe = _skip_space(body, index)
            if probe < len(body) and body[probe] == '*':
                probe += 1
                index = probe
            if probe < len(body) and body[probe] == '[':
                found = _group(body, probe, '[', ']')
                index = found[1] if found else index
            start = index
            continue
        if char == '\\':
            index += 2
            continue
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
        index += 1
    rows.append((body[start:], start))
    result = []
    for raw, row_start in rows:
        cursor, full_rule = 0, False
        while found := _RULE.match(raw, cursor):
            name = found.group(1)
            full_rule = full_rule or name in _FULL_RULE
            _, cursor = _arguments(raw, found.end(), _RULE_ARGS.get(name, 0), parens=name == 'cmidrule')
        result.append((raw[cursor:], full_rule, row_start + cursor))
    return result


def _split_cells(row):
    cells, depth, start, index = [], 0, 0, 0
    while index < len(row):
        char = row[index]
        if char == '\\':
            index += 2
            continue
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
        elif char == '&' and depth == 0:
            cells.append((row[start:index], start))
            start = index + 1
        index += 1
    cells.append((row[start:], start))
    return cells


def _tabular_rows(body, converter, *, source_map=None, offset=0):
    """返回渲染单元格、表头行数和与列网格对齐的来源位置。"""
    rows, origins, rule_rows, carry = [], [], [], {}
    for raw, rule_before, row_start in _split_rows(body):
        if rule_before:
            rule_rows.append(len(rows))
        if not raw.strip() or re.match(r'\s*\\caption\b', raw):
            continue
        cells, cells_origin, column = [], [], 0
        for cell, cell_start in _split_cells(raw):
            span = 1
            found = re.match(r'\s*\\multicolumn\s*\{\s*(\d+)\s*\}', cell)
            if found:
                span = max(1, min(int(found.group(1)), 40))
            multirow = re.match(r'\s*\\multirow\s*(?:\[[^\]]*\])?\s*\{\s*(-?\d+)\s*\}', cell)
            text = _clean(converter.text(cell))
            origin = source_map.location(offset + row_start + cell_start,
                                         offset + row_start + cell_start + len(cell)) if source_map else None
            if multirow and int(multirow.group(1)) > 1:
                for k in range(span):
                    carry[column + k] = int(multirow.group(1)) - 1
            elif not text and carry.get(column, 0) > 0:
                carry[column] -= 1
                cells.append((CARRY, span))
                cells_origin.extend([None] * span)
                column += span
                continue
            cells.append((text, span))
            cells_origin.extend([origin] * span)
            column += span
        if any(text.strip() for text, _ in cells if text != CARRY):
            rows.append(cells)
            origins.append(cells_origin)
    header = next((index for index in rule_rows if 0 < index < len(rows)), None)
    return rows, header, origins


def _longtable_rows(body, converter, *, source_map=None, offset=0):
    """Use one set of column headings; exclude running heads and page footers from the data."""
    sections, start = {}, 0
    for marker in re.finditer(r'\\(endfirsthead|endhead|endfoot|endlastfoot)(?![A-Za-z@])', body):
        sections[marker[1]] = (body[start:marker.start()], start)
        start = marker.end()
    rows, guessed_header, origins = _tabular_rows(body[start:], converter, source_map=source_map, offset=offset + start)
    for name in ('endfirsthead', 'endhead'):
        if name in sections:
            section, section_start = sections[name]
            header, _, header_origins = _tabular_rows(section, converter, source_map=source_map,
                                                      offset=offset + section_start)
            if header:
                return header + rows, len(header), header_origins + origins
    return rows, guessed_header, origins


class _Blocks:
    """Collect output blocks with their 1-based source line ranges."""

    def __init__(self, line_starts, source_map=None):
        self.line_starts = line_starts
        self.source_map = source_map
        self.items = []

    def line(self, offset):
        return bisect_right(self.line_starts, offset)

    def add(self, kind, text, start, end, **extra):
        if kind != 'table' and not text.strip():
            return
        origin = self.source_map.location(start, end) if self.source_map else {}
        self.items.append({'kind': kind, 'text': text, 'line_start': self.line(start),
                           'line_end': self.line(max(start, end - 1)), **origin, **extra})


_FLOAT = r'table\*?|sidewaystable\*?|wraptable|longtable\*?|figure\*?|wrapfigure|sidewaysfigure'


def _number_labels(body):
    """Number sections, tables and figures in source order so references resolve as LaTeX prints them."""
    labels, sections, floats = {}, [0, 0, 0, 0], {'table': 0, 'figure': 0}
    current, environment = None, None
    token = re.compile(r'\\(section|subsection|subsubsection)(\*?)\s*(?:\[[^\]]*\])?\s*\{|'
                       rf'\\begin\s*\{{({_FLOAT})\}}|\\caption\b|\\label\s*\{{([^{{}}]*)\}}|\\end\s*\{{({_FLOAT})\}}')
    for match in token.finditer(body):
        if match.group(1):
            if match.group(2):
                continue
            level = ('section', 'subsection', 'subsubsection').index(match.group(1))
            sections[level] += 1
            sections[level + 1:] = [0] * (3 - level)
            current = ('.'.join(str(n) for n in sections[:level + 1]), 'Section')
        elif match.group(3):
            environment = 'table' if 'table' in match.group(3) else 'figure'
        elif match.group(0).startswith('\\caption') and environment:
            floats[environment] += 1
            current = (str(floats[environment]), 'Table' if environment == 'table' else 'Figure')
        elif match.group(4) is not None and current:
            labels[match.group(4).strip()] = current
        elif match.group(5):
            environment = None
    return labels


_MACRO = re.compile(r'\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?\s*'
                    r'(?:\{\s*\\([A-Za-z@]+)\s*\}|\\([A-Za-z@]+))\s*(\[\s*\d\s*\])?|\\def\s*\\([A-Za-z@]+)\s*(#)?')


def _macros(text):
    """Zero-argument text macros: ``\\newcommand{\\ours}{XNet}`` becomes ``ours -> XNet``.

    Macros with parameters are not substituted; their uses fall back to the
    unknown-command rule. Bodies are text, never executed.
    """
    found = {}
    for match in _MACRO.finditer(text):
        name = match.group(1) or match.group(2) or match.group(4)
        if match.group(3) or match.group(5):
            continue
        body = _group(text, _skip_space(text, match.end()))
        if body and '#' not in body[0] and len(body[0]) <= 300 and len(found) < 500:
            found[name] = body[0]
    return found


def _caption(body, converter):
    found = re.search(r'\\caption\*?\s*', body)
    if not found:
        return '', None
    args, _ = _arguments(body, found.end(), 1)
    label = re.search(r'\\label\s*\{([^{}]*)\}', body)
    return (_clean(converter.text(args[0])) if args else ''), (label.group(1).strip() if label else None)


def _convert(source, *, source_map=None):
    """Return (title, blocks, notes) for a LaTeX source string.

    ``blocks`` are dicts with ``kind`` (heading, prose, caption, table,
    reference), the derived ``text`` and 1-based ``line_start``/``line_end``.
    Tables also carry ``rows``, ``header_rows``, ``caption``, ``label`` and
    ``number``. ``notes`` count what was dropped or not understood.
    """
    text = _strip_comments(source.replace('\r\n', '\n').replace('\r', '\n'))
    line_starts = [0] + [m.end() for m in re.finditer('\n', text)]
    begin = re.search(r'\\begin\s*\{document\}', text)
    end = re.search(r'\\end\s*\{document\}', text)
    body_start = begin.end() if begin else 0
    body_end = end.start() if end and end.start() >= body_start else len(text)
    macros = _macros(text)
    converter = Converter(_number_labels(text[body_start:body_end]), macros)
    title = ''
    title_match = re.search(r'\\title\s*', text)
    if title_match:
        args, _ = _arguments(text, title_match.end(), 1)
        if args:
            title = _clean(Converter(macros=macros).text(re.sub(r'\\(?:thanks|footnote)\s*\{[^{}]*\}', '', args[0])))
    blocks = _Blocks(line_starts, source_map)
    _walk(text, body_start, body_end, blocks, converter, {'table': 0, 'figure': 0}, source_map)
    notes = {'dropped': dict(sorted(converter.dropped.items())), 'unknown': dict(sorted(converter.unknown.items())),
             'macros_substituted': converter.expanded, 'macros_defined': len(macros),
             'includes_not_followed': len(re.findall(r'\\(?:input|include|subfile)\s*\{', text[body_start:body_end])),
             'bibliography_file_not_read': bool(re.search(r'\\(?:bibliography|addbibresource)\s*\{', text)),
             'has_document_environment': bool(begin)}
    return title, blocks.items, notes


def convert(source):
    """旧单文件入口：输出结构及来源字段保持原样。"""
    return _convert(source)


class _SourceMap:
    """把展开文本的字符区间翻译回工程文件及 1-based 行号。"""

    def __init__(self):
        self.segments = []
        self.starts = []
        self.characters = []
        self.source_texts = {}
        self.length = 0

    def append(self, text, source, offset):
        if not text:
            return
        self.segments.append((self.length, self.length + len(text), source, offset, text))
        self.starts.append(self.length)
        self.characters.extend(text)
        self.source_texts.setdefault(source['path'], source['mapped_text'])
        self.length += len(text)

    def _at(self, offset):
        if not self.segments:
            raise ValueError('LaTeX 工程没有可映射的源文本。')
        index = min(len(self.segments) - 1, max(0, bisect_right(self.starts, offset) - 1))
        start, end, source, origin, text = self.segments[index]
        local = origin + max(0, min(offset, end) - start)
        prefix = self.source_texts[source['path']][:local]
        return source, prefix.count('\n') + 1, local

    def location(self, start, end):
        while start < end and self.characters[start].isspace():
            start += 1
        first, line_start, local_start = self._at(start)
        last, line_end, local_end = self._at(max(start, end - 1))
        result = {'source_path': first['path'], 'source_sha256': first['sha256'],
                  'line_start': line_start, 'line_end': line_end}
        if first['path'] != last['path']:
            ranges = []
            for segment_start, segment_end, source, origin, text in self.segments:
                if segment_end <= start or segment_start >= end:
                    continue
                left, line_start, _ = self._at(max(start, segment_start))
                right, line_end, _ = self._at(min(end, segment_end) - 1)
                ranges.append({'source_path': left['path'], 'source_sha256': left['sha256'],
                               'line_start': line_start, 'line_end': line_end})
            result['source_ranges'] = ranges
        else:
            result['source_excerpt'] = self.source_texts[first['path']][local_start:local_end + 1]
        return result


def _expand_project(project):
    """展开引用并保留每段文本的来源；子文件的 document 外壳不重复进入正文。"""
    from .latex_project import _INCLUDE, _without_comments, resolve_include

    sources = {source['path']: source for source in project['sources']}
    source_map = _SourceMap()
    token = re.compile(_INCLUDE.pattern + r'|\\(begin|end)\s*\{document\}')

    def expand(path, *, root=False):
        source = dict(sources[path])
        text = _without_comments(source['text'])
        source['mapped_text'] = text
        cursor = 0
        for match in token.finditer(text):
            source_map.append(text[cursor:match.start()], source, cursor)
            if match.group(1):
                target = resolve_include(path, match.group(2))
                if target not in sources:
                    raise ValueError(f'LaTeX 引用文件不存在：{target}')
                source_map.append('\n\n', source, match.start())
                expand(target)
                source_map.append('\n\n', source, match.end())
            elif root:
                source_map.append(match.group(0), source, match.start())
            cursor = match.end()
        source_map.append(text[cursor:], source, cursor)

    expand(project['main'], root=True)
    return source_map


def convert_project(project: dict) -> tuple[str, list[dict], dict]:
    """转换安全读取的工程，并为每个块保留真实来源文件和行号。"""
    source_map = _expand_project(project)
    title, blocks, notes = _convert(''.join(source_map.characters), source_map=source_map)
    notes['includes_not_followed'] = 0
    notes['includes_followed'] = len(project['includes'])
    notes['project_main'] = project['main']
    notes['source_files'] = [source['path'] for source in project['sources']]
    return title, blocks, notes


_BLOCK = re.compile(r'\\begin\s*\{([^{}]+)\}|\\(part|chapter|section|subsection|subsubsection|paragraph|subparagraph)'
                    r'(\*?)\s*(?=[\[{])|\\(title|author|maketitle)(?![A-Za-z])|\n[ \t]*\n')


def _items(text, start, end, marker):
    """Offsets of the entries a list or bibliography environment is cut into."""
    found = [start + m.start() for m in re.finditer(marker, text[start:end])]
    return list(zip(found, found[1:] + [end]))


def _walk(text, start, end, blocks, converter, numbers, source_map=None):
    """Cut the body into blocks: prose runs between block constructs and blank lines."""
    cursor = pending = start

    def flush(until):
        if until > pending:
            blocks.add('prose', _clean(converter.text(text[pending:until])), pending, until)

    while True:
        match = _BLOCK.search(text, cursor, end)
        if not match:
            flush(end)
            return
        if match.group(0).startswith('\n'):
            flush(match.start())
            pending = cursor = match.end()
            continue
        if match.group(4):
            # Front matter is not manuscript prose; the title is read separately and authors are not kept.
            flush(match.start())
            _, after = _arguments(text, match.end(), 1) if match.group(4) != 'maketitle' else (None, match.end())
            pending = cursor = after
            continue
        if match.group(2):
            flush(match.start())
            args, after = _arguments(text, match.end(), 1)
            blocks.add('heading', _clean(converter.text(args[0])) if args else '', match.start(), after,
                       level=SECTIONS[match.group(2)])
            pending = cursor = after
            continue
        name, body_start, body_end, env_end = _environment(text, match.start())
        if name in MATH_ENVS:
            # Display mathematics stays inside its paragraph and is converted to a placeholder.
            cursor = env_end
            continue
        if name in TABLE_ENVS or name in TABULAR_ENVS:
            flush(match.start())
            _table(text, name, body_start, body_end, match.start(), env_end, blocks, converter, numbers, source_map)
        elif name in FIGURE_ENVS:
            flush(match.start())
            caption, _ = _caption(text[body_start:body_end], converter)
            if caption:
                numbers['figure'] += 1
                blocks.add('caption', f"图 {numbers['figure']}　{caption}", match.start(), env_end)
        elif name in DROPPED_ENVS:
            flush(match.start())
            converter.note('dropped', name)
        elif name == 'abstract':
            flush(match.start())
            blocks.add('heading', 'Abstract', match.start(), body_start, level=1)
            _walk(text, body_start, body_end, blocks, converter, numbers, source_map)
        elif name == 'thebibliography':
            flush(match.start())
            blocks.add('heading', 'References', match.start(), body_start, level=1)
            for a, b in _items(text, body_start, body_end, r'\\bibitem\b'):
                entry = re.sub(r'^\\bibitem\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}', '', text[a:b])
                blocks.add('reference', _clean(converter.text(entry)), a, b)
        elif name in LIST_ENVS:
            flush(match.start())
            items = _items(text, body_start, body_end, r'\\item(?![A-Za-z])')
            if not items:
                _walk(text, body_start, body_end, blocks, converter, numbers, source_map)
            for a, b in items:
                entry = re.sub(r'^\\item\s*(?:\[[^\]]*\])?', '', text[a:b])
                blocks.add('prose', '• ' + _clean(converter.text(entry)), a, b)
        else:
            # Any other environment (theorem, center, minipage, ...) is unwrapped in place.
            cursor = match.end()
            continue
        pending = cursor = env_end


def _table(text, name, body_start, body_end, start, end, blocks, converter, numbers, source_map=None):
    """One table block per tabular inside a float; the caption numbers it as LaTeX would."""
    body = text[body_start:body_end]
    caption, label = ('', None) if name in TABULAR_ENVS and not name.startswith('longtable') else _caption(body, converter)
    if name in TABULAR_ENVS:
        inner = [(name, body_start, body_end)]
    else:
        inner, cursor = [], body_start
        pattern = re.compile(r'\\begin\s*\{(' + '|'.join(re.escape(env) for env in TABULAR_ENVS) + r')\}')
        while True:
            found = pattern.search(text, cursor, body_end)
            if not found:
                break
            env = _environment(text, found.start())
            inner.append((env[0], env[1], env[2]))
            cursor = env[3]
    if caption:
        numbers['table'] += 1
    number = str(numbers['table']) if caption else '（未编号）'
    if not inner:
        if caption:
            blocks.add('caption', f'表 {number}　{caption}', start, end)
        return
    for position, (env_name, inner_start, inner_end) in enumerate(inner):
        source = text[inner_start:inner_end]
        # Position, width and column-specification arguments are not table content.
        skip = 2 if env_name in ('tabular*', 'tabularx', 'tabulary') else 1
        _, after = _arguments(source, 0, skip)
        read_rows = _longtable_rows if env_name.startswith('longtable') else _tabular_rows
        rows, header, origins = read_rows(source[after:], converter, source_map=source_map,
                                          offset=inner_start + after)
        if rows:
            suffix = chr(ord('a') + position) if len(inner) > 1 and caption else ''
            extra = {'source_cells': origins} if source_map else {}
            blocks.add('table', '', start, end, rows=rows, header_rows=header, caption=caption, label=label,
                       number=number + suffix, **extra)
