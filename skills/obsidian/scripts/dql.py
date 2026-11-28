"""dql.py: translate a Dataview DQL query into a JsonLogic filter, for when the plugin can't run it.

Pure text work with no client and no I/O. ``to_jsonlogic`` is the one public name.
"""

from __future__ import annotations

import re


_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
# A keyword is a word of its own: not inside a #tag or a path-like word such as a/limit or x-sort.
_NOT_IN_WORD = r"(?<![#\w/.\-])"
_CLAUSE_KW = re.compile(_NOT_IN_WORD + r"(?i:(FROM|WHERE|SORT|GROUP\s+BY|LIMIT|FLATTEN))\b")


def _mask_strings(text: str) -> str:
    """Blank out the inside of every "string literal", keeping offsets, so keywords in them don't count."""
    return _STRING.sub(lambda m: '"' + "\0" * (len(m.group()) - 2) + '"', text)


class _Untranslatable(Exception):
    """A FROM or WHERE piece the fallback can't express; the message says why."""


def _folder_clause(folder: str, warnings: list[str]) -> dict:
    if re.search(r"[*?\[\]{}]", folder):
        warnings.append(f'FROM "{folder}" has glob characters; they are matched as a pattern')
    return {"glob": [f"{folder.strip('/')}/*", {"var": "path"}]}


def _parse_sources(text: str, warnings: list[str]) -> dict:
    """Translate a FROM expression: "folder", #tag, -source, AND / OR, parentheses.

    Mixing AND and OR without parentheses is refused: the precedence is the plugin's to define.
    """
    toks = re.findall(r'"(?:[^"\\]|\\.)*"|#[^\s()]+|\(|\)|-|!|\w+|\S+', text)
    pos = 0

    def peek() -> str | None:
        return toks[pos] if pos < len(toks) else None

    def term() -> dict:
        nonlocal pos
        tok = peek()
        pos += 1
        if tok in ("-", "!"):
            return {"!": [term()]}
        if tok == "(":
            inner = expr()
            if peek() != ")":
                raise _Untranslatable("unbalanced parentheses")
            pos += 1
            return inner
        if tok and tok.startswith('"') and tok.endswith('"') and len(tok) > 2:
            return _folder_clause(tok[1:-1], warnings)
        if tok and tok.startswith("#") and len(tok) > 1:
            return {"in": [tok[1:], {"var": "tags"}]}
        raise _Untranslatable(f"unsupported source {tok!r}" if tok else "empty FROM")

    def expr() -> dict:
        nonlocal pos
        parts, ops = [term()], set()
        while peek() and peek().lower() in ("and", "or"):
            ops.add(peek().lower())
            pos += 1
            parts.append(term())
        if len(ops) > 1:
            raise _Untranslatable("AND and OR mixed without parentheses")
        return {ops.pop(): parts} if ops else parts[0]

    try:
        out = expr()
    except RecursionError:
        raise _Untranslatable("nested too deeply") from None
    if pos != len(toks):
        raise _Untranslatable(f"unexpected {toks[pos]!r}")
    return out


def to_jsonlogic(dql: str) -> tuple[dict, list[str]]:
    """Best-effort translation of a DQL query to a JsonLogic expression.

    Returns (jsonlogic_expr, warnings). Every warning is a place where the fallback
    returns a different set of notes than Dataview would: a dropped restriction
    widens the result, SORT/LIMIT/GROUP BY/FLATTEN change order and size.
    Keywords inside "strings" are never read as keywords.
    """
    clauses: list[dict] = []
    warnings: list[str] = []
    text = dql.strip()

    # Strip leading keyword (LIST, TABLE, TASK, CALENDAR)
    kw_match = re.match(r"(?i)^(LIST|TABLE|TASK|CALENDAR)\b", text)
    if kw_match:
        text = text[kw_match.end():]

    # Split into clauses at the keywords that sit outside string literals
    masked = _mask_strings(text)
    marks = list(_CLAUSE_KW.finditer(masked))
    seen: set[str] = set()
    for i, m in enumerate(marks):
        kw = re.sub(r"\s+", " ", m.group(1).upper())
        body = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip()
        if kw == "FROM":
            try:
                clauses.append(_parse_sources(body, warnings))
            except _Untranslatable as e:
                warnings.append(f"FROM {body} dropped ({e}); results are NOT limited to it")
        elif kw == "WHERE":
            clauses.extend(_parse_where(body, warnings))
        elif kw not in seen:
            warnings.append(f"{kw} ignored (not supported in jsonlogic fallback)")
        seen.add(kw)

    if not clauses:
        return {"!=": [{"var": "path"}, ""]}, warnings
    if len(clauses) == 1:
        return clauses[0], warnings
    return {"and": clauses}, warnings


def _split_and(text: str) -> list[str]:
    """Split on AND outside string literals and parentheses."""
    masked = _mask_strings(text)
    parts, depth, start = [], 0, 0
    for m in re.finditer(r"[()]|\bAND\b", masked, re.I):
        if m.group() == "(":
            depth += 1
        elif m.group() == ")":
            depth -= 1
        elif depth == 0:
            parts.append(text[start:m.start()])
            start = m.end()
    parts.append(text[start:])
    return parts


def _parse_where(text: str, warnings: list[str]) -> list[dict]:
    """Parse WHERE conditions into JsonLogic clauses (best-effort).

    Handles AND-joined contains(tags|file.tags, "x"), file.name = "x" and field = "x".
    Warnings: an OR drops the whole WHERE; a non-tag field = "x" becomes a tag match
    (a different query); an unparsed condition is dropped. Each widens the result set.
    """
    if re.search(r"(?i)\bOR\b", _mask_strings(text)):
        warnings.append("OR is not supported in the jsonlogic fallback; the WHERE clause was dropped and results are NOT limited by it")
        return []
    clauses: list[dict] = []
    queue = _split_and(text)[::-1]
    while queue:
        part = queue.pop().strip()
        # Unwrap balanced parens
        wrapped = part
        while (
            part.startswith("(")
            and part.endswith(")")
            and part.count("(") == part.count(")")
        ):
            inner = part[1:-1]
            if inner.count("(") == inner.count(")"):
                part = inner.strip()
            else:
                break
        if part != wrapped:
            more = _split_and(part)  # a group like (a AND b) holds several conditions
            if len(more) > 1:
                queue.extend(more[::-1])
                continue

        # contains(tags, "value") and contains(file.tags, "value")
        m = re.fullmatch(r'(?i)contains\s*\(\s*(?:file\.)?tags\s*,\s*"([^"]+)"\s*\)', part)
        if m:
            clauses.append({"in": [m.group(1), {"var": "tags"}]})
            continue

        # file.name = "value": the name without extension, in any folder
        m = re.fullmatch(r'(?i)file\.name\s*=\s*"([^"]+)"', part)
        if m:
            name = m.group(1)
            if re.search(r"[*?\[\]{}]", name):
                warnings.append(f'file.name "{name}" has glob characters; they are matched as a pattern')
            clauses.append({"or": [
                {"==": [{"var": "path"}, f"{name}.md"]},
                {"glob": [f"*/{name}.md", {"var": "path"}]},
            ]})
            continue

        # field = "value"
        m = re.fullmatch(r'(\w+)\s*=\s*"([^"]+)"', part)
        if m:
            field, value = m.group(1), m.group(2)
            if field.lower() not in ("tags", "tag"):
                warnings.append(
                    f'field comparison "{part}" replaced by a tag match on "{value}"; '
                    "this is not the same query"
                )
            clauses.append({"in": [value, {"var": "tags"}]})
            continue

        if part:
            warnings.append(f'unsupported condition dropped: "{part}"; results are NOT limited by it')
    return clauses
