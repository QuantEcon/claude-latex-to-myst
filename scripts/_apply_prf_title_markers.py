#!/usr/bin/env python3
"""Preserve the optional ``[title]`` of theorem-family environments.

Pandoc **drops** the optional argument of a ``\\begin{theorem}[Title]`` it
doesn't recognise (no matching ``\\newtheorem`` in scope), so the title is lost
before postprocess ever sees it (issue #112). For ``\\begin{proof}[Proof of …]``
pandoc instead renders the title *inline* (``*Proof of ….*``) which then
duplicates sphinx-proof's own auto heading.

This pre-pandoc pass moves the optional title out of the ``[...]`` slot and into
a ``<!--PRFTITLE-START-->Title<!--PRFTITLE-END-->`` marker on the first body
line. Pandoc passes the comment delimiters through verbatim (escaping the
angle brackets) **and** converts the title text between them — so any ``\\ref``
/ math in a title becomes proper markdown. ``transforms.envs`` then lifts the
marker content onto the ``{prf:*}`` directive argument. Removing the ``[...]``
also stops pandoc rendering the proof title inline, killing the duplication.

Conservative + purely syntactic (the marker-boundary rule): it only fires on a
fixed theorem-family env list, plus any ``extra_environments`` mapping to
``prf:*`` or to ``exercise`` from the config, and only when an optional
``[...]`` follows ``\\begin{env}`` either on the same line or at the start of
the next one. LaTeX skips spaces, including a single line break, before
looking for an optional argument, so ``\\begin{theorem}`` with ``[Title]`` on
the line below is a titled theorem in print; a blank line (a paragraph break)
ends the search, and so does it here. A ``[...]`` that would run across a
blank line or an ``\\end{…}`` is not a title and is left alone.

Usage:
    _apply_prf_title_markers.py CONFIG_PATH TEX_FILE
    _apply_prf_title_markers.py TEX_FILE
"""

import re
import sys
from pathlib import Path

# Standard theorem-family environments that take an optional ``[title]`` and
# map to a ``prf:*`` directive. Mirrors the prf half of
# ``conversion_context.DEFAULT_ENV_MAP``. ``algorithm`` is excluded — its
# optional arg is handled by ``_apply_algorithm_markers.py``. So is the
# default ``Exercise``: under the ``exercise`` package its optional argument
# is a key=value list (``label=``, ``difficulty=``, …), not a title. An
# exercise environment that takes a plain title (a ``\newtheorem``) is
# mapped to ``exercise`` in the book's ``extra_environments`` and picked up
# from there.
_DEFAULT_PRF_ENVS = (
    'theorem', 'boxtheorem',
    'lemma',
    'proof',
    'definition', 'boxdefinition',
    'proposition', 'boxproposition',
    'corollary', 'boxcorollary',
    'example',
    'remark',
    'assumption',
)

START = '<!--PRFTITLE-START-->'
END = '<!--PRFTITLE-END-->'


def _find_optional_arg_end(s: str, start: int) -> int:
    """Given ``s[start] == '['``, return the index of the matching ``]``.

    Brackets nested inside ``{...}`` groups don't close the optional arg
    (e.g. ``[Proof of \\ref{x[y]}]``). Returns -1 if unbalanced.
    """
    depth = 0
    brace = 0
    i = start
    while i < len(s):
        c = s[i]
        if c == '{':
            brace += 1
        elif c == '}':
            brace -= 1
        elif brace == 0:
            if c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


def _starts_in_comment(text: str, pos: int) -> bool:
    """True iff ``text[pos]`` is inside a LaTeX line-comment (an unescaped
    ``%`` earlier on the same line). Mirrors the guard in
    ``_apply_algorithm_markers`` / ``_apply_listing_markers``."""
    line_start = text.rfind('\n', 0, pos) + 1
    i = line_start
    while i < pos:
        if text[i] == '\\':
            i += 2
            continue
        if text[i] == '%':
            return True
        i += 1
    return False


def _prf_envs_from_config(config_path: Path) -> tuple[str, ...]:
    try:
        from _config import load
        config = load(config_path)
    except Exception:
        return _DEFAULT_PRF_ENVS
    extra = (config or {}).get('extra_environments') or {}
    names = set(_DEFAULT_PRF_ENVS)
    for env, directive in extra.items():
        if not isinstance(directive, str):
            continue
        if (directive.startswith('prf:') and directive != 'prf:algorithm') \
                or directive == 'exercise':
            names.add(env)
    return tuple(sorted(names))


def apply_markers(text: str, envs: tuple[str, ...]) -> str:
    alt = '|'.join(re.escape(e) for e in envs)
    # ``\begin{env}`` followed by ``[`` — the optional title slot — after
    # spaces and at most one line break, as LaTeX allows. ``[^\S\n]*`` is
    # spaces without a newline, so a blank line between them never matches.
    begin_re = re.compile(
        rf'\\begin\{{({alt})\}}(?P<gap>[^\S\n]*(?:\n[^\S\n]*)?)(?=\[)'
    )

    out = []
    pos = 0
    for m in begin_re.finditer(text):
        # Skip a ``\begin{env}[…]`` on a commented-out line — injecting an
        # uncommented marker would "uncomment" it and leak into pandoc output
        # (the guard every other marker preprocessor has).
        if _starts_in_comment(text, m.start()):
            continue
        bracket = m.end()  # index of the '['
        close = _find_optional_arg_end(text, bracket)
        if close < 0:
            continue
        span = text[bracket:close]
        if re.search(r'\n[^\S\n]*\n', span) or '\\end{' in span:
            # Not a title: a body line that opens with ``[`` (an interval
            # such as ``[0,1)``) whose "closing" ``]`` lies past a paragraph
            # break or the environment's end. Taking it would swallow body
            # text, ``\end`` included, into the marker.
            continue
        title = text[bracket + 1:close].strip()
        if '\n' in m.group('gap'):
            # Title on the next line: drop the line break so the result has
            # the same shape as the same-line case (``\begin{env}`` + tail,
            # then the marker on the first body line).
            out.append(text[pos:m.start('gap')])
        else:
            out.append(text[pos:m.end()])      # up to (not incl.) the '['
        # Drop the ``[title]``; keep whatever follows on the line (e.g.
        # ``\label{…}``) intact, then inject the marker on a fresh line.
        rest_start = close + 1
        # Find end of the begin line so the marker lands inside the env body.
        nl = text.find('\n', rest_start)
        if nl < 0:
            nl = len(text)
        line_tail = text[rest_start:nl]
        out.append(f'{line_tail}\n{START}{title}{END}')
        pos = nl
    out.append(text[pos:])
    return ''.join(out)


def main() -> None:
    args = sys.argv[1:]
    if len(args) == 2:
        config_path, tex_path = Path(args[0]), Path(args[1])
        envs = _prf_envs_from_config(config_path)
    elif len(args) == 1:
        tex_path = Path(args[0])
        envs = _DEFAULT_PRF_ENVS
    else:
        sys.exit('usage: _apply_prf_title_markers.py [CONFIG] TEX_FILE')

    text = tex_path.read_text(encoding='utf-8')
    new_text = apply_markers(text, envs)
    if new_text != text:
        tex_path.write_text(new_text, encoding='utf-8')


if __name__ == '__main__':
    main()
