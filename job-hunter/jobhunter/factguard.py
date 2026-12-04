"""The no-made-up-facts checker.

Every line the AI proposes for your CV or cover letter is compared with what you
wrote in profile.yaml. A line is accepted only if it adds nothing new:
  * no number that is not in its source text (years, %, counts, money)
  * no name, acronym, tool or capitalised term that is not in its source text
  * mostly the same words as its source (light rewording only)
If a reworded bullet fails, your original wording is used instead.
If a cover-letter paragraph fails, it is dropped.
"""
from __future__ import annotations

import re

NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
WORD_RE = re.compile(r"[A-Za-z؀-ۿ][A-Za-z؀-ۿ'+#&/-]*")

# Words that may appear capitalised at the start of a sentence or as plain English.
COMMON = {
    "i", "my", "the", "a", "an", "in", "at", "as", "and", "with", "for", "to", "of", "on", "by",
    "this", "that", "these", "while", "during", "through", "dear", "hiring", "manager", "team",
    "sincerely", "regards", "kind", "thank", "you", "your", "yours", "currently", "previously",
    "led", "managed", "supported", "developed", "provided", "worked", "delivered", "improved",
    "responsible", "experience", "role", "position", "application", "applying", "am", "have",
    "has", "was", "were", "is", "are", "be", "been", "it", "we", "our", "would", "will", "can",
    "best", "looking", "forward", "opportunity", "interested", "believe", "bring", "also",
}

STOP = COMMON | {"from", "into", "over", "across", "per", "more", "than", "all", "including",
                 "such", "both", "each", "their", "them", "they", "which", "who", "within"}


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM_RE.findall(text or "")}


def words(text: str) -> list[str]:
    return [w.lower() for w in WORD_RE.findall(text or "")]


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def proper_terms(text: str) -> set[str]:
    """Capitalised words not at a sentence start, acronyms and tokens with digits/symbols."""
    out = set()
    for sentence in re.split(r"(?<=[.!?:;])\s+|\n", text or ""):
        toks = re.findall(r"[A-Za-z][A-Za-z0-9+#&./-]*", sentence)
        for i, t in enumerate(toks):
            t2 = t.rstrip(".")
            if t2.lower() in COMMON:
                continue
            is_acronym = sum(c.isupper() for c in t2) >= 2
            if is_acronym or any(c.isdigit() for c in t2) or (i > 0 and t2[:1].isupper()):
                out.add(t2.lower())
    return out


def check_rewrite(new: str, source: str, max_new_ratio: float = 0.35) -> list[str]:
    """Problems with `new` as a rewording of `source`. Empty list = accepted."""
    problems = []
    extra_nums = numbers(new) - numbers(source)
    if extra_nums:
        problems.append(f"new numbers {sorted(extra_nums)}")
    src_terms = proper_terms(source) | {w for w in words(source)}
    extra_terms = proper_terms(new) - src_terms
    if extra_terms:
        problems.append(f"new names/terms {sorted(extra_terms)}")
    src_stems = {_stem(w) for w in words(source)}
    content = [w for w in words(new) if w not in STOP and len(w) > 3]
    if content:
        novel = [w for w in content if _stem(w) not in src_stems]
        if len(novel) / len(content) > max_new_ratio:
            problems.append(f"too much new wording ({', '.join(novel[:6])})")
    if len(new) > len(source) * 1.4 + 20:
        problems.append("much longer than the original")
    return problems


def check_paragraph(text: str, allowed_text: str) -> list[str]:
    """Cover-letter paragraph: every number and named term must exist in your profile or the job ad."""
    problems = []
    extra_nums = numbers(text) - numbers(allowed_text)
    if extra_nums:
        problems.append(f"numbers not in your profile {sorted(extra_nums)}")
    allowed_terms = proper_terms(allowed_text) | set(words(allowed_text))
    extra_terms = proper_terms(text) - allowed_terms
    if extra_terms:
        problems.append(f"terms not in your profile or the job ad {sorted(extra_terms)}")
    return problems
