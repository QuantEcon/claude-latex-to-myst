---
id: 060
title: "LaTeX looks for an environment's optional `[title]` past spaces and one line break — a same-line-only match drops every title in a book written with the title on the next line, silently"
category: preprocess
tags: [theorem, exercise, optional-argument, title, prf, preprocess, silent-loss]
source_project: book-econometric-theory (QuantEcon)
status: codified
codified_in: scripts/_apply_prf_title_markers.py::apply_markers (gap of spaces and at most one newline before `[`; spans across a blank line or `\end{` refused) and `_prf_envs_from_config` (envs mapped to `exercise`)
severity: medium
date: 2026-12-10
---

## Symptom

In *A Primer in Econometric Theory* every named block lost its name on the
web: "Fact 2.2.1 (Pythagorian law)" in print, "Fact 2.2.1" on the web; the
same for the Orthogonal Projection Theorems, the regression assumptions
("Full rank", "Linearity", …), Gauss–Markov, and three exercises marked
"Computational" — 15 blocks. No warning, no count mismatch: a theorem with no
title is still a theorem, so `validate.py` and `check_edition.py` both pass.
A reader comparing against the PDF found it.

## Cause

The book writes every title on the line after `\begin`:

```latex
\begin{theorem}
    [Orthogonal Projection Theorem I]
    \label{t:opt}
```

LaTeX reads that as a titled theorem: before looking for an optional argument
it skips spaces, and a single line break is a space. (A blank line is a
paragraph break, which ends the search.) `_apply_prf_title_markers.py`
matched only `\begin{env}[` on the same line (`[^\S\n]*` before the `[`), so
the title stayed in place, and pandoc — which doesn't know the environment —
dropped it. The books converted before (dp1, dp2, networks, the Deep Learning
book) always put the title on the `\begin` line, so the narrower rule never
showed.

Exercise titles were lost for a second reason: the pass only covered
environments mapping to `prf:*`, though `{exercise}` takes a title argument
and `transforms.envs` already lifts a marker onto any directive.

## Fix

Match the title slot as LaTeX does: spaces, then at most one line break and
more spaces, then `[`. (A `%` comment between `\begin` and the title is also
skipped by LaTeX but not here; no book has one.) When the gap holds a line
break, drop it, so the result has exactly the shape of the same-line case and
nothing downstream changes.

Include `extra_environments` entries mapping to `exercise` — a book's own
`\newtheorem{exercise}` takes a plain title — but not the default `Exercise`,
which comes from the `exercise` package, where the optional argument is
key=value options (`label=`, `difficulty=`, …) and would surface as a title
like "label=ex:foo". Nor `solution`, whose bracket names its exercise.

Reaching onto the next line also reaches a body line that opens with `[`, such
as the interval `[0,1)`. LaTeX takes that as the optional argument too, so the
author would have seen it break in print, but the bracket matcher counts
nested `[`, and the first unmatched `]` can lie past `\end{…}`. A span that
crosses a blank line or an `\end{` is not taken as a title.

The golden harness ran the marker scripts with the `.tex` path only, while
`preprocess.sh` gives the title pass the config, so a config-mapped
environment could not be tested there; it now passes the config too.

Checked by running the old and new pass over every `.tex` file of the five
books on the converter: only the Primer's output changes.

## Rule

A pre-pandoc marker pass that recognises a LaTeX argument must accept the
whitespace LaTeX accepts there, or it fails silently on the first book
written in another layout. When a pass is "conservative", be conservative
about *which constructs* it touches, not about the layouts of a construct it
claims.
