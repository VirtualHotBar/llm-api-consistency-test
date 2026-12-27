"""Standalone strict checks for the six single-instruction examples in ife_cases.json.

Reimplements selected IFEval checks from Google Research, Apache-2.0.
Source, scope and changes are described in SOURCE.md.
"""
import re


def strict(q: dict, text: str) -> bool:
    """Return whether the unmodified model output meets the given IFEval check."""
    rule, = q["instruction_id_list"]
    args, = q["kwargs"]
    if not text.strip():
        return False
    if rule == "punctuation:no_comma":
        return "," not in text
    if rule == "keywords:forbidden_words":
        return all(re.search(rf"\b{word}\b", text, re.I) is None
                   for word in args["forbidden_words"])
    if rule == "startend:quotation":
        body = text.strip()
        return len(body) >= 2 and body.startswith('"') and body.endswith('"')
    if rule == "detectable_format:title":
        titles = re.findall(r"<<[^\n]+>>", text)
        return any(title.lstrip("<").rstrip(">").strip() for title in titles)
    if rule == "detectable_format:number_bullet_lists":
        # Preserve upstream multiline handling, including a bare asterisk before LF.
        stars = re.findall(r"^\s*\*[^*].*$", text, re.M)
        dashes = re.findall(r"^\s*-.*$", text, re.M)
        return len(stars) + len(dashes) == args["num_bullets"]
    if rule == "detectable_content:postscript" and args["postscript_marker"] == "P.P.S":
        # Upstream accepts an occurrence on any line, including inside a line.
        return re.search(r"\s*p\.\s?p\.\s?s.*$", text.lower(), re.M) is not None
    raise ValueError(f"Unsupported IFEval case: {rule} {args}")
