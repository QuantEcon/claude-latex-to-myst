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

Limit: a target with no number — a label on an `equation*` — renders as a
bare "Equation". An author writes "page~\pageref" there precisely *because*
there is no number. The pre-pandoc pass sees one file and can't tell; the
*Primer*'s two such references are fixed book-side with a
`postprocess.rewrites` link (`[here](#eq-rectang)`). If a second book needs
it, graduate a label scan (like `scan_heading_label_aliases`) that emits a
link with text for unnumbered targets.

Limits, none hit by the five books today:
- A label on a text anchor, a list, an `\item` or a footnote has no MyST
  target, so its `\cref` renders as an empty link: "(see )". A `--strict`
  build on `qe-v17` does **not** catch it (checked 2026-12-17 on the
  *Primer*'s `\begin{enumerate}\label{enum:nu}`); look for
  `crossReference` nodes with no text in the built JSON instead. Rule 1's
  new case checks for a list label in the same file and drops the aside as
  before; rule 4 doesn't check, and none of the five books hits it today.
- The companion search covers the whole paragraph, which is wider than the
  fault it guards against: "Theorem~\ref{X} is key. For its proof, see
  page~\pageref{X}." is left as before ("see page ."), though converting it
  would read correctly. Narrowing it to the enclosing sentence or
  parenthetical is possible later.
- Rule 3 can leave a comma: "Theorem~\ref{X}, page~\pageref{X}, shows"
  becomes "Theorem~\ref{X}, shows". Dropping the second comma too would be
  wrong for "By \cref{X}, page~\pageref{X}, the map …", which has the same
  shape.
- Rule 1 (#158A) deleted a "(see page~\pageref{X})" aside even when
  nothing else in its paragraph pointed to X: 29 times in the *Primer*, as in
  "the residual projection (see page~\pageref{eq:ann0})". It now applies the
  same companion test: with no reference to X in the paragraph, the aside is
  kept, and rule 4 makes it "(see \cref{X})" (27 in the *Primer*; its other two
  point at lists, below, and still go). A bare
  "(page~\pageref{X})" still goes whatever the paragraph holds, because the
  sentence names its target ("the Pythagorean law (page~…)"); so do
  "(on page~…)" and "(from page~…)".

Checked by running the old and new pass over every `.tex` file of the five
books on the converter, with each book's config: book-dp1, book-dp2 and the
Deep Learning book are unchanged; the *Primer* changes at its nine page
references and *Economic Networks* at one.

## Rule

When a transform deletes text because it is redundant, state what makes it
redundant, and test that condition rather than the shape around it. A page
reference is redundant only beside a reference to the same target; where it
is the only pointer, convert it to the web's equivalent rather than drop it.
