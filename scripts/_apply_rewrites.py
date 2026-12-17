#!/usr/bin/env python3
"""Apply preprocess.strip and preprocess.rewrites to a single .tex file.

Reads the config, finds the rules, applies them in place. All transforms are
Python re.sub — no sed (BSD/GNU portability traps) and no perl (extra dep).

Usage:
    _apply_rewrites.py CONFIG_PATH TEX_FILE
"""

import bisect
import re
import sys
from pathlib import Path

from _config import load


# natbib variants pandoc cannot losslessly map.
#
# Pandoc handles ``\cite`` and ``\citep`` identically (both → ``[@key]``)
# and ``\citet`` / ``\citealt`` identically (both → ``@key``), losing the
# parenthetical-vs-textual / paren-vs-no-paren distinction. We rewrite
# the lossy variants to bracket-marker sentinels that survive pandoc
# unchanged; ``postprocess.convert_citations`` decodes them.
#
# Variants pandoc handles correctly (``\cite`` → ``{cite}``, ``\citet``
# → ``{cite:t}``) are left alone.
#
# Optional ``[...]`` locator arguments (natbib accepts up to two:
# ``\citep[prenote][postnote]{key}``) are matched and discarded — MyST's
# ``{cite:*}`` roles have no locator-suffix syntax to route them into.
# Without this, ``\citep[p.~351]{key}`` slipped past the rewrite, pandoc
# emitted ``[@key, p.~351]``, and downstream regex produced an empty
# ``{cite}`` role (GH #13).
# Inline ``\itemsep<dim>`` on a list/env opener confuses pandoc when the
# construct is nested inside another list (GH #28). ``\itemsep`` is a TeX
# low-level spacing command with no MyST analogue, so we strip it globally
# (the form attached to ``\begin{itemize}…`` and the form on its own line
# are both handled by the same pattern). Matches optional ``=``, a signed
# decimal dimension, any TeX length unit, and trailing whitespace / ``\\``.
_ITEMSEP_STRIP = re.compile(
    r'\\itemsep\s*=?\s*-?[0-9.]+'
    r'(?:pt|em|ex|in|cm|mm|pc|bp|dd|cc|sp)\b'
    r'(?:\s*\\\\)?\s*'
)

_NATBIB_OPT = r'(?:\s*\[[^\]]*\]){0,2}'
# Same optional-locator shape as ``_NATBIB_OPT`` but with at least one
# ``[...]`` required (one or two) — used to gate the plain-``\cite``
# rewrite on the presence of a locator.
_NATBIB_OPT_REQUIRED = r'\s*\[[^\]]*\](?:\s*\[[^\]]*\])?'
_NATBIB_REWRITES = [
    (rf'\\citep\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}',       r'[[CITEP:\1]]'),
    (rf'\\citealp\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}',     r'[[CITEALP:\1]]'),
    (rf'\\citealt\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}',     r'[[CITEALT:\1]]'),
    (rf'\\citeauthor\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}',  r'[[CITEAUTHOR:\1]]'),
    # \citeyearpar must precede \citeyear — both share a prefix and the
    # shorter pattern would otherwise win.
    (rf'\\citeyearpar\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}', r'[[CITEYEARPAR:\1]]'),
    (rf'\\citeyear\b{_NATBIB_OPT}\s*\{{([^}}]+)\}}',    r'[[CITEYEAR:\1]]'),
    # Plain \cite{key} (no locator) round-trips correctly through pandoc
    # → {cite}, so it is left alone. Only the locator form
    # \cite[p.~351]{key} needs intercepting — pandoc emits [@key, p.~351]
    # and the downstream regex loses the key, leaving an empty {cite} role
    # (GH #74, sister of #13). ``\cite\b`` excludes \citep/\citet/etc.
    # (no word boundary before their trailing letter), and requiring a
    # leading ``[`` keeps plain \cite{key} on pandoc's native path.
    (rf'\\cite\b{_NATBIB_OPT_REQUIRED}\s*\{{([^}}]+)\}}', r'[[CITE:\1]]'),
]


# Legacy TeX *declaration* font forms (``{\sc ...}``) that pandoc drops the
# formatting from — it handles the ``\textsc{...}`` command form natively but
# silently flattens the declaration form to plain text (#107 gap 1, adjacent
# to lesson 028). ``\bf`` / ``\it`` / ``\tt`` happen to survive pandoc, but we
# normalise all five uniformly so the loss can't depend on pandoc internals.
_DECLARATION_FORMS = {
    'sc': 'textsc',
    'sf': 'textsf',
    'bf': 'textbf',
    'it': 'textit',
    'tt': 'texttt',
}


# Orphaned page references (#158A). LaTeX's ``… on page~\pageref{X}`` has no
# meaning in single-page HTML — pandoc drops the ``\pageref`` and strands the
# lead-in, leaving "on page .", "on page ,", "(page )". The companion
# ``\cref``/``\ref`` immediately before it already renders a working link, so
# the whole locator clause is redundant. Strip it pre-pandoc, while the
# ``\pageref`` token is still intact and unambiguous (post-pandoc the orphan
# "page " is much harder to tell from a real "page 5").
#
# Two shapes, stripped in this order:
#   1. parenthetical-only — ``(page~\pageref{X})`` / ``(see p.~\pageref{X})``
#      with the leading space, so "theorem (page~\pageref{X}), the" → "theorem,
#      the". A parenthetical that wraps *more* than the page ref (e.g.
#      ``(see, in particular, \cref{Y} on page~\pageref{X})``) is left for the
#      inline pass, which strips only the inner clause and keeps "(… \cref{Y})".
#      A "(see page~\pageref{X})" with no reference to X in its paragraph is
#      the only pointer to X, so it is kept for rule 4, which turns it into
#      "(see \cref{X})" (#228). It still goes when X has no numbered target
#      on the web, as far as this file shows: a label at the start of a list
#      or list item, or in an unnumbered display (``equation*``, ``align*``,
#      ``gather*``, ``multline*``). A reference to the first renders empty,
#      to the second as a bare "Equation", and ``--strict`` catches neither.
#      A label holding a macro still goes too. So does a bare
#      "(page~\pageref{X})": the sentence names what it points to, as in
#      "the Pythagorean law (page~\pageref{fa:pythag})".
#   2. inline companion clause — ``[,] on page~\pageref{X}`` /
#      ``from page~\pageref{X}`` / ``on p.~\pageref{X}``. A locator preposition
#      (``on``/``from``) is required, so a bare load-bearing "page~\pageref" is
#      never stripped here (rule 4 converts it); ``\s+`` between the
#      preposition and ``page`` absorbs the
#      LaTeX line-wrap ``\cref{X} on\n    page~\pageref{X}``.
#
# Then two more (#228), for what the first two leave:
#   3. comma-led companion — ``\ref{X}, page~\pageref{X}``, as in
#      "(fact~\ref{X}, page~\pageref{X})". Stripped only when the reference
#      before the comma has the *same* label, so the clause is certainly
#      redundant; ``\eqref{X}, page~\pageref{Y}`` is left for rule 4.
#   4. load-bearing — a ``page~\pageref{X}`` still standing, with no
#      reference to X anywhere in its paragraph, is the only pointer to X
#      ("See page~\pageref{X} for more", "see page~\pageref{a} and
#      page~\pageref{b}"). Dropping it would leave "See page  for more", so
#      it becomes ``\cref{X}``, which renders the target's kind and number as
#      a link. With a reference to X in the paragraph it is redundant, and is
#      left as before: the Deep Learning book's "\ref{X} (statement:
#      p.~\pageref{X})" headings are cleaned by its own postprocess rewrite,
#      and converting them would print the exercise twice. A label holding a
#      macro (dp2's preamble builds one from ``\CurrentExerciseNB``) is left
#      alone: it names no fixed target.
_PAGEREF = r'\\pageref\{[^}]*\}'
_PAGE_WORD = r'(?<![A-Za-z])(?:[Pp]ages?|pp?\.)\s*[~ ]*'
_PAGEREF_PAREN_RE = re.compile(
    r'[ \t]*\(\s*(see\s+|on\s+|from\s+)?(?:pages?|pp?\.)\s*[~ ]*'
    + _PAGEREF + r'\s*\)'
)
_PAGEREF_INLINE_RE = re.compile(
    r'(?:[ \t]*,)?\s+(?:on|from)\s+(?:pages?|pp?\.)\s*[~ ]*' + _PAGEREF
)
# A reference command that names its target: \ref, \cref, \Cref, \eqref,
# \autoref, \Autoref, and their starred forms.
_REF_CMD = r'\\(?:[cC]ref|ref|eqref|[aA]utoref)\*?'
_PAGEREF_COMMA_COMPANION_RE = re.compile(
    r'(' + _REF_CMD + r'\{\s*([^}\\\s]*)\s*\})'
    r'[ \t]*,\s*' + _PAGE_WORD + r'\\pageref\{\s*\2\s*\}'
)
# Rule 4 takes the page word with every \pageref chained after it — a list
# ("pages~\pageref{a}, \pageref{b} and~\pageref{c}") or a range
# ("pp.~\pageref{a}--\pageref{b}") — so none is left for pandoc to drop.
_PAGEREF_ONE = r'\\pageref\{[^}\\]*\}'
_PAGEREF_CHAIN_SEP = r'\s*(?:,|and|--|–|-|to)(?:\s*and)?[\s~]*'
_PAGEREF_LOADBEARING_RE = re.compile(
    _PAGE_WORD + r'(' + _PAGEREF_ONE
    + r'(?:' + _PAGEREF_CHAIN_SEP + _PAGEREF_ONE + r')*)'
)
_PAGEREF_LABEL_RE = re.compile(r'\\pageref\{([^}\\]*)\}')
_PARAGRAPH_BREAK_RE = re.compile(r'\n[ \t]*\n')
# A LaTeX comment: an unescaped ``%`` to the end of its line.
_LATEX_COMMENT_RE = re.compile(r'(?<!\\)%[^\n]*')


def _blank_comments(text: str) -> str:
    """``text`` with each ``%`` comment blanked to spaces, keeping every
    offset: pandoc drops comments, so nothing in one counts."""
    return _LATEX_COMMENT_RE.sub(lambda c: ' ' * len(c.group(0)), text)


def _companion_finder(text: str, live: str):
    """Return ``has_companion(pos, label)``: whether the paragraph holding
    offset ``pos`` of ``text`` references ``label``. ``live`` is ``text``
    with its comments blanked, so a reference in a comment doesn't count."""
    breaks = [m.start() for m in _PARAGRAPH_BREAK_RE.finditer(text)]

    def has_companion(pos: int, label: str) -> bool:
        i = bisect.bisect_left(breaks, pos)
        lo = breaks[i - 1] if i else 0
        hi = breaks[i] if i < len(breaks) else len(text)
        # A companion may list several targets: \cref{a,b}.
        companion = re.compile(
            _REF_CMD + r'\{(?:[^{}]*,)?\s*' + re.escape(label.strip())
            + r'\s*(?:,[^{}]*)?\}'
        )
        return bool(companion.search(live, lo, hi))

    return has_companion


_LIST_START_LABEL_RE = re.compile(
    r'(?:\\begin\{(?:enumerate|itemize|description)\}|\\item)'
    r'(?:\[[^\]]*\])?\s*\\label\{\s*([^}\\]*?)\s*\}'
)
_UNNUMBERED_DISPLAY_RE = re.compile(
    r'\\begin\{(equation|align|gather|multline)\*\}(.*?)\\end\{\1\*\}', re.S
)
_LABEL_RE = re.compile(r'\\label\{\s*([^}\\]*?)\s*\}')


def labels_without_numbered_target(text: str) -> set:
    """The labels in ``text`` that have no numbered target on the web: one at
    the start of a list or list item (``\\begin{enumerate}\\label{X}``,
    ``\\item\\label{X}``), where a reference renders empty, and one in an
    unnumbered display (``equation*``, ``align*``, ``gather*``,
    ``multline*``), where it renders as a bare "Equation". A label in a
    comment doesn't count."""
    live = _blank_comments(text)
    found = {m.group(1) for m in _LIST_START_LABEL_RE.finditer(live)}
    for m in _UNNUMBERED_DISPLAY_RE.finditer(live):
        found.update(_LABEL_RE.findall(m.group(2)))
    return found


def scan_labels_without_numbered_target(src_dir: Path) -> set:
    """``labels_without_numbered_target`` over every ``*.tex`` in ``src_dir``
    (not its subfolders, as ``scan_heading_label_aliases`` does), so a page
    reference in one chapter file can be checked against a label in
    another."""
    found = set()
    for tex in sorted(src_dir.glob('*.tex')):
        try:
            found |= labels_without_numbered_target(
                tex.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError):
            continue
    return found


def _strip_paren_pagerefs(text: str, targetless=frozenset()) -> str:
    """Rule 1: drop a parenthetical holding only a page reference, except a
    "(see page~\\pageref{X})" with no reference to X in its paragraph,
    which is kept for rule 4 — unless X has no numbered target on the web
    (in this file or in ``targetless``), or is built from a macro."""
    live = _blank_comments(text)
    has_companion = _companion_finder(text, live)
    targetless = set(targetless) | labels_without_numbered_target(text)

    def repl(m: re.Match) -> str:
        if m.group(1) and m.group(1).startswith('see'):
            # A label holding a macro doesn't match: it names no fixed target.
            found = _PAGEREF_LABEL_RE.search(m.group(0))
            if found:
                label = found.group(1).strip()
                if not (has_companion(m.start(), label)
                        or label in targetless):
                    return m.group(0)
        return ''

    return _PAGEREF_PAREN_RE.sub(repl, text)


def _convert_loadbearing_pagerefs(text: str) -> str:
    """Rule 4: ``page~\\pageref{X}`` → ``\\cref{X}``, unless its paragraph
    already references X (then it is redundant, and left as before)."""
    has_companion = _companion_finder(text, _blank_comments(text))

    def repl(m: re.Match) -> str:
        chain = m.group(1)
        for label in _PAGEREF_LABEL_RE.findall(chain):
            if has_companion(m.start(), label):
                return m.group(0)
        return _PAGEREF_LABEL_RE.sub(r'\\cref{\1}', chain)

    return _PAGEREF_LOADBEARING_RE.sub(repl, text)


def strip_orphan_pagerefs(text: str, targetless=frozenset()) -> str:
    """Drop redundant ``on page~\\pageref{X}`` locator clauses (#158A), and
    turn a load-bearing ``page~\\pageref{X}`` into ``\\cref{X}`` (#228).
    ``targetless`` names labels elsewhere in the book with no numbered target
    on the web (``scan_labels_without_numbered_target``)."""
    text = _strip_paren_pagerefs(text, targetless)
    text = _PAGEREF_INLINE_RE.sub('', text)
    text = _PAGEREF_COMMA_COMPANION_RE.sub(r'\1', text)
    text = _convert_loadbearing_pagerefs(text)
    return text


def _find_matching_brace(s: str, open_idx: int) -> int:
    """``s[open_idx] == '{'`` → index of the matching ``}`` (or -1)."""
    depth = 0
    i = open_idx
    while i < len(s):
        c = s[i]
        if c == '\\':            # skip an escaped brace like ``\{``
            i += 2
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def normalize_declaration_forms(text: str) -> str:
    """``{\\sc iid}`` → ``\\textsc{iid}`` for the five legacy font declarations.

    Scans for ``{\\<decl> `` openers and rewrites the *balanced* group so
    nested braces in the body are preserved."""
    decl_re = re.compile(r'\{\\(' + '|'.join(_DECLARATION_FORMS) + r')(\s+|(?=[^A-Za-z]))')
    out = []
    pos = 0
    for m in decl_re.finditer(text):
        open_brace = m.start()
        close = _find_matching_brace(text, open_brace)
        if close < 0:
            continue
        cmd = _DECLARATION_FORMS[m.group(1)]
        body = text[m.end():close]
        out.append(text[pos:open_brace])
        out.append(f'\\{cmd}{{{body}}}')
        pos = close + 1
    out.append(text[pos:])
    return ''.join(out)


def _flatten_grouping_braces(arg: str) -> str:
    """Flatten *grouping* brace groups inside a ``\\texttt`` argument, leaving
    command arguments intact. A ``{...}`` is a command argument when the text
    before it — **after skipping whitespace** — ends in a letter (the tail of a
    command name like ``\\textbf``), so both ``\\textbf{keep}`` and the valid
    ``\\textbf {keep}`` (whitespace before the brace) are preserved. Only a
    group whose inner text has no nested braces / backslash is flattened (e.g.
    the ``{@}`` citation-suppression idiom → ``@``)."""
    out = ''
    i = 0
    while i < len(arg):
        c = arg[i]
        if c == '\\' and i + 1 < len(arg):
            out += arg[i:i + 2]      # escaped char / command token — emit as-is
            i += 2
            continue
        if c == '{':
            j = _find_matching_brace(arg, i)
            if j >= 0:
                inner = arg[i + 1:j]
                prev = out.rstrip()
                is_command_arg = bool(prev) and prev[-1].isalpha()
                if not is_command_arg and '{' not in inner and '\\' not in inner:
                    out += inner            # grouping braces → flatten
                else:
                    out += arg[i:j + 1]     # command arg / nested → keep
                i = j + 1
                continue
        out += c
        i += 1
    return out


# ``\paragraph``/``\subparagraph`` are run-in, *unnumbered* headings in LaTeX,
# but pandoc emits them as deep ATX headings (``####``/``#####``) that qe-v5
# book-mode numbering then labels with a full multi-level number (the reporter
# saw a paragraph carrying §8.3.1.2.1 — #160B). Rewrite them to a bold run-in
# (``\textbf{…}`` → ``**…**``) pre-pandoc so they never enter the heading
# numbering tree at all. Matches LaTeX's own run-in semantics (the title flows
# into the following body). An optional ``[short-title]`` arg is dropped.
#
# EXCEPTION — a ``\paragraph`` carrying a ``\label{}`` keeps its heading form.
# The bold run-in would drop the anchor (a ``\label`` after ``\textbf`` becomes
# a mid-line ``[]{#…}`` span the post-pass strips), breaking every cross-ref to
# it — caught in a fixture pass: dl's ``\paragraph{…}\label{sec:matern}`` /
# ``\label{sec:irbc_…}`` are ``\ref``'d and went unresolved. Left as a heading,
# pandoc folds the ``\label`` into the heading id → ``(name)=`` anchor and the
# ref resolves (as a heading, which also renders the nicer ref text). The
# trailing ``\label`` must follow within the same paragraph (no blank line).
_PARAGRAPH_RE = re.compile(r'\\(?:sub)?paragraph\b\s*(?:\[[^\]]*\])?\s*\{')


def _label_follows(text: str, pos: int) -> bool:
    """True if a ``\\label{`` follows ``text[pos:]`` separated only by
    horizontal whitespace, ``%``-comments, and single newlines — i.e. still
    the same LaTeX paragraph. A *blank* line (two newlines with only
    whitespace between) ends the paragraph, so a ``\\label`` past it belongs
    to a later construct and is not the paragraph's. A scanner (not a regex)
    so the ``\\paragraph{T}%\n\\label`` line-join idiom and comment-only lines
    between the title and the label are handled, per the fence-aware doctrine
    (Copilot review on #165)."""
    i, n, pending_newline = pos, len(text), False
    while i < n:
        c = text[i]
        if c in ' \t':
            i += 1
        elif c == '%':                       # comment to end of line (content,
            nl = text.find('\n', i)          # so the line is not blank)
            i = n if nl < 0 else nl
            pending_newline = False
        elif c == '\n':
            if pending_newline:              # second newline → blank line
                return False
            pending_newline = True
            i += 1
        elif text.startswith(r'\label{', i):
            return True
        else:
            return False
    return False


def convert_paragraph_runins(text: str) -> str:
    """``\\paragraph{Title.}`` → ``\\textbf{Title.}`` (#160B), unless the
    ``\\paragraph`` is labelled (then keep the heading so the anchor survives)."""
    out = []
    pos = 0
    for m in _PARAGRAPH_RE.finditer(text):
        if m.start() < pos:
            continue
        open_brace = m.end() - 1
        close = _find_matching_brace(text, open_brace)
        if close < 0:
            continue
        # Labelled \paragraph → leave verbatim (kept as a heading); the
        # skipped span rides into the next emitted slice unchanged.
        if _label_follows(text, close + 1):
            continue
        title = text[open_brace + 1:close]
        out.append(text[pos:m.start()])
        out.append(f'\\textbf{{{title}}}')
        pos = close + 1
    out.append(text[pos:])
    return ''.join(out)


def flatten_texttt_brace_groups(text: str) -> str:
    """``\\texttt{{@}foo}`` → ``\\texttt{@foo}`` (#105).

    Authors wrap ``@`` in a brace group (``{@}``) to stop it being read as a
    citation key, but inside ``\\texttt`` pandoc turns the group into a second
    code span, emitting the broken ``` `@``foo` ```. The braces are invisible
    grouping in LaTeX, so flatten such grouping braces inside a ``\\texttt``
    argument while preserving real command arguments (``\\textbf{keep}`` and the
    whitespace form ``\\textbf {keep}``) — see ``_flatten_grouping_braces``."""
    out = []
    pos = 0
    for m in re.finditer(r'\\texttt\{', text):
        open_brace = m.end() - 1
        close = _find_matching_brace(text, open_brace)
        if close < 0:
            continue
        arg = text[open_brace + 1:close]
        out.append(text[pos:open_brace + 1])
        out.append(_flatten_grouping_braces(arg))
        pos = close
    out.append(text[pos:])
    return ''.join(out)


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: _apply_rewrites.py CONFIG TEX_FILE")
    config = load(Path(sys.argv[1]))
    tex_file = Path(sys.argv[2])

    pre = config.get('preprocess') or {}
    text = tex_file.read_text(encoding='utf-8')

    # 1. Strip patterns: regexes to delete (replace with empty)
    for pat in pre.get('strip') or []:
        if not pat:
            continue
        text = re.sub(pat, '', text)

    # 2. natbib rewrites — built-in, run before user rewrites so a book
    # can still post-process the markers (or override) if needed.
    for pat, repl in _NATBIB_REWRITES:
        text = re.sub(pat, repl, text)

    # 3. Strip inline ``\itemsep<dim>`` — confuses pandoc inside nested
    # lists (GH #28). No MyST analogue regardless, so a global strip is
    # safe.
    text = _ITEMSEP_STRIP.sub('', text)

    # 3b. Normalise legacy declaration font forms ({\sc ..}) pandoc would drop
    # (#107 gap 1), and flatten {@}-style brace groups inside \texttt that
    # pandoc splits into a second code span (#105).
    text = normalize_declaration_forms(text)
    text = flatten_texttt_brace_groups(text)

    # 3b'. Rewrite \paragraph/\subparagraph run-in headings to bold so they
    # don't enter qe-v5 book-mode heading numbering as deep ##### headings
    # (#160B).
    text = convert_paragraph_runins(text)

    # 3c. (multicols handling moved to ``_apply_multicols_grid.py`` — #170 — so
    # the column count is still present when that pass decides whether to emit a
    # {grid} for a paired enumerate; it strips the count for the rest.)

    # 3d. Strip redundant ``on page~\pageref{X}`` locator clauses — pandoc
    # drops \pageref and strands "on page ." in single-page HTML (#158A) —
    # and turn a load-bearing page reference into ``\cref`` (#228). Runs
    # before ``preprocess.rewrites``: a book rewrite of ``page~\pageref``
    # belongs in ``preprocess.strip``, which runs first.
    # Labels with no numbered target anywhere in the book's source, since a
    # chapter file can point at a label in another.
    src_dir = Path(sys.argv[1]).resolve().parent / (config.get('source_dir') or '.')
    text = strip_orphan_pagerefs(text, scan_labels_without_numbered_target(src_dir))

    # 4. Search-and-replace: { from: regex, to: replacement }
    for rule in pre.get('rewrites') or []:
        if not rule:
            continue
        text = re.sub(rule['from'], rule['to'], text)

    tex_file.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
