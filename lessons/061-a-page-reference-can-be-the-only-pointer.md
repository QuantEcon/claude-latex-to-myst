---
id: 061
title: "A page reference is redundant only when a companion reference to the same target stands beside it — otherwise it is the only pointer, and must become a reference, not be dropped"
category: preprocess
tags: [pageref, cross-reference, cref, preprocess, silent-loss]
source_project: book-econometric-theory (QuantEcon)
status: codified
codified_in: scripts/_apply_rewrites.py::strip_orphan_pagerefs (rule 1, `_strip_paren_pagerefs`; rule 3, `_PAGEREF_COMMA_COMPANION_RE`; rule 4, `_PAGEREF_LOADBEARING_RE`)
severity: medium
date: 2026-12-17
---

## Symptom

In *A Primer in Econometric Theory* the web edition printed stranded page
words where the PDF has page numbers: "See page  for more discussion of
rectangles", "(fact 6.1.6, page )", "see page )", "(see page  and page )" —
nine in all, in seven chapters. *Economic Networks* had one ("displayed in
(4.2), page ."). A reader comparing against the PDF found the
*Primer*'s, by searching the site for "page"
(QuantEcon/book-econometric-theory.myst#6). No build warning: pandoc drops
`\pageref` silently.

## Cause

#158A stripped a page reference before pandoc in two shapes only: a
parenthetical holding nothing else, "(see page~\pageref{X})", and a clause
led by "on" or "from", "\cref{X} on page~\pageref{X}". It required the
preposition so as never to touch "a bare load-bearing page~\pageref" — but a
page reference the strip didn't match was then left for pandoc, which drops
the `\pageref` and keeps the "page", so the load-bearing ones lost their
target anyway.

Two shapes fell through: a comma-led companion, "(fact~\ref{X},
page~\pageref{X})", which is as redundant as "on page"; and a page reference
with no companion at all, which is the sentence's only pointer.

## Fix

Rule 3: strip ", page~\pageref{X}" when the reference before the comma
(`\ref`, `\cref`, `\Cref`, `\eqref`, `\autoref`) has the *same* label. Same
label only: "\eqref{X}, page~\pageref{Y}" points at two things.

Rule 4: turn a page reference still standing into `\cref{X}` — with every
`\pageref` chained after its page word, a list or a range — which the
pipeline already renders as the target's kind and number, linked ("see
Fact 3.1.2") — but only when nothing else in its paragraph references X. With
a companion in the paragraph the page reference is redundant, not
load-bearing, and converting it duplicates the target: the Deep Learning
book's `\paragraph{Exercise~\ref{X} (statement: p.~\pageref{X}): …}` would
read "Exercise 1.1 (statement: Exercise 1.1)". Those are left as before, and
that book's own `postprocess.rewrites` rule still removes the leftover
"(statement: p. )". A label holding a macro (dp2's preamble builds
`Answer\CurrentExerciseNB`) is left alone, and "page" must be a whole word.

Rule 1 (#233). As #158A wrote it, rule 1 deleted a "(see page~\pageref{X})" aside
even when nothing else in its paragraph pointed to X: 29 times in the
*Primer*, as in "the residual projection (see page~\pageref{eq:ann0})". It
now applies the same companion test: with no reference to X in the
paragraph, the aside is kept, and rule 4 makes it "(see \cref{X})". It
still goes when X has no numbered target on the web, anywhere in the
book's `source_dir` (`scan_labels_without_numbered_target`; the *Primer* is
split into chapter files, and `eq:tifcs` is labelled in one and pointed at
from another): a label at the start of a list or list item, or in an unnumbered
display (`equation*`, `align*`, `gather*`, `multline*`). Of the *Primer*'s
29, that leaves 26 links: two point at lists and one at an `equation*`
(`eq:tifcs`). An aside with a macro label also still goes. A bare
"(page~\pageref{X})" still goes whatever the paragraph holds, because the
sentence names its target ("the Pythagorean law (page~…)"); so do
"(on page~…)" and "(from page~…)".

Limit: a target with no number — a label on an `equation*` — renders as a
bare "Equation". An author writes "page~\pageref" there precisely *because*
there is no number. Rule 4 doesn't use rule 1's book-wide scan of such
labels (`scan_labels_without_numbered_target`, #233), so it still converts
them; the *Primer*'s two are fixed book-side with a `postprocess.rewrites`
link (`[here](#eq-rectang)`). If a second book needs it, let rule 4 use the
scan too, and emit a link with text for unnumbered targets.

Limits, none hit by the five books today:
- A label on a text anchor, a list, an `\item` or a footnote has no MyST
  target, so its `\cref` renders as an empty link: "(see )". A `--strict`
  build on `qe-v17` does **not** catch it (checked 2026-12-17 on the
  *Primer*'s `\begin{enumerate}\label{enum:nu}`); look for
  `crossReference` nodes with no text in the built JSON instead (and, for
  an unnumbered display, for text that is a bare "Equation"). Rule 1's
  new case looks for such labels across the book's `source_dir`, but only
  at the start of a list or item and in the four starred displays: a label
  mid-item, in `enumerate*` or a custom list, on a `\nonumber` row, or in a
  subfolder is missed.
  Rule 4 doesn't look at all. None of the five books hits these today.
- The companion search covers the whole paragraph, which is wider than the
  fault it guards against: "Theorem~\ref{X} is key. For its proof, see
  page~\pageref{X}." is left as before ("see page ."), though converting it
  would read correctly. Narrowing it to the enclosing sentence or
  parenthetical is possible later.
- Rule 3 can leave a comma: "Theorem~\ref{X}, page~\pageref{X}, shows"
  becomes "Theorem~\ref{X}, shows". Dropping the second comma too would be
  wrong for "By \cref{X}, page~\pageref{X}, the map …", which has the same
  shape.

Checked by running the old and new pass over every `.tex` file of the five
books on the converter, with each book's config. For rules 3 and 4 (#230):
book-dp1, book-dp2 and the Deep Learning book are unchanged; the *Primer*
changes at its nine page references and *Economic Networks* at one. For
rule 1's companion test (#233): the *Primer* changes at 26 asides, book-dp2
at two and *Economic Networks* at two; book-dp1 and the Deep Learning book
are unchanged.

## Rule

When a transform deletes text because it is redundant, state what makes it
redundant, and test that condition rather than the shape around it. A page
reference is redundant only beside a reference to the same target; where it
is the only pointer, convert it to the web's equivalent rather than drop it.
