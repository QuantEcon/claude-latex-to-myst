---
id: 062
title: "The renderer draws no end-of-proof mark — pandoc's \"◻\" is the only one, so a square it leaves on its own line must be kept, and a book's own proof-like environment must be given one"
category: post-processing
tags: [proof, solution, qed, square, envs, silent-loss]
source_project: book-econometric-theory (QuantEcon)
status: codified
codified_in: scripts/transforms/envs.py::convert_environment_divs (a standalone "◻" kept; `qed_environments` blocks end with "◻", `_QED_OWN_PARAGRAPH_RE`), scripts/conversion_context.py (`qed_environments`)
severity: low
date: 2026-12-17
---

## Symptom

In *A Primer in Econometric Theory* every proof and every exercise solution
ends with a small square in the PDF. On the web 19 of 20 proofs had it, and
none of the 168 solutions. A reader comparing the two found it
(QuantEcon/book-econometric-theory.myst#5). Three proofs each in book-dp2 and
*Economic Networks* had lost it too, unnoticed.

## Cause

pandoc ends a LaTeX `proof` with a literal "◻": appended to the last
paragraph, or after a closing display, `…\end{equation*}$$ ◻`. No theme draws
a mark of its own, so that character is the only square the reader sees.

- **A proof ending in a display:** `convert_equations` runs before
  `convert_environment_divs` and moves the display into a ```` ```{math} ````
  fence, which leaves the "◻" alone on the next line. The environment pass
  then dropped a bare "◻" line, on the assumption that "sphinx-proof adds its
  own". mystmd adds none. Proofs whose last block was a paragraph kept their
  square, so the loss showed only after a display (`\qedhere` or not).
- **A book's own proof-like environment:** the *Primer* defines
  `\newenvironment{solution}[1][\proofname]{\proof[\bf Solution to #1]}{\endproof}`.
  pandoc doesn't know `solution` is a proof, so it adds no square.

## Fix

Keep the standalone "◻". Add a config list, `qed_environments`, of LaTeX
environments whose blocks end with the square, as pandoc ends a proof: on the
last paragraph, or as a paragraph of its own after a fence, a list, a table
row or a heading. A block already ending in "◻" gets no second one. The
*Primer* sets `qed_environments: [solution]`.

Checked by converting all five books before and after: book-dp1 and the Deep
Learning book are unchanged; book-dp2 and *Economic Networks* each gain the
square on three proofs ending in a display; the *Primer* on its one proof and
168 solutions, and nothing else.

## Rule

Before dropping a character pandoc emits, check that the renderer puts
something in its place, in the renderer the books actually pin. A comment
saying "X adds its own" is a claim about another tool, and it goes stale when
the tool changes.
