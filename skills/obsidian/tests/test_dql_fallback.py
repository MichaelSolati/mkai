#!/usr/bin/env python3
"""Test DQL → JsonLogic translation (pure unit tests, no network needed).

These test _dql_to_jsonlogic directly by importing scripts/dql.py.
"""
from __future__ import annotations

import os
import sys

# Make scripts package importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.dql import to_jsonlogic as _dql_to_jsonlogic

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def assert_eq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg+': ' if msg else ''}expected {b!r}, got {a!r}")


def assert_in(needle, haystack, msg=""):
    if needle not in haystack:
        raise AssertionError(f"{msg+': ' if msg else ''}{needle!r} not in {haystack!r}")


# ---------------------------------------------------------------------------
# FROM folder
# ---------------------------------------------------------------------------

@test('DQL: FROM "folder" → glob clause')
def _():
    expr, warnings = _dql_to_jsonlogic('TABLE title FROM "Projects"')
    assert_in({"glob": ["Projects/*", {"var": "path"}]}, expr.get("and", [expr]))
    assert_eq(warnings, [])


@test('DQL: FROM "a*b" warns that the folder is matched as a pattern; a plain folder does not')
def _():
    _expr, warnings = _dql_to_jsonlogic('LIST FROM "a*b"')
    assert any("glob characters" in w and "a*b" in w for w in warnings), warnings
    _expr, warnings = _dql_to_jsonlogic('LIST FROM "Projects"')
    assert_eq(warnings, [])


@test('DQL: FROM "nested/folder" → glob clause')
def _():
    expr, warnings = _dql_to_jsonlogic('LIST FROM "Projects/myrepo"')
    clauses = expr.get("and", [expr])
    assert any("Projects/myrepo" in str(c) for c in clauses), \
        f"Expected Projects/myrepo in clauses: {clauses}"


# ---------------------------------------------------------------------------
# FROM #tag
# ---------------------------------------------------------------------------

@test("DQL: FROM #tag → in clause")
def _():
    expr, warnings = _dql_to_jsonlogic("LIST FROM #meeting")
    clauses = expr.get("and", [expr])
    assert any(c == {"in": ["meeting", {"var": "tags"}]} for c in clauses), \
        f"Expected in-tag clause, got {clauses}"


# ---------------------------------------------------------------------------
# WHERE conditions
# ---------------------------------------------------------------------------

@test('DQL: WHERE status = "active" → eq clause')
def _():
    expr, _ = _dql_to_jsonlogic('TABLE title FROM "x" WHERE status = "active"')
    raw = str(expr)
    assert "active" in raw, f"Expected 'active' in {raw}"


@test('DQL: WHERE contains(tags, "meeting") → in clause')
def _():
    expr, _ = _dql_to_jsonlogic('LIST WHERE contains(tags, "meeting")')
    raw = str(expr)
    assert "meeting" in raw and "tags" in raw, f"Expected tags/meeting in {raw}"


# ---------------------------------------------------------------------------
# Unsupported clauses generate warnings
# ---------------------------------------------------------------------------

@test("DQL: SORT generates a warning, not an error")
def _():
    expr, warnings = _dql_to_jsonlogic('TABLE title FROM "x" SORT created DESC')
    assert any("SORT" in w or "sort" in w.lower() for w in warnings), \
        f"Expected SORT warning, got {warnings}"


@test("DQL: LIMIT generates a warning")
def _():
    _, warnings = _dql_to_jsonlogic('TABLE title FROM "x" LIMIT 5')
    assert any("LIMIT" in w or "limit" in w.lower() for w in warnings), \
        f"Expected LIMIT warning, got {warnings}"


@test("DQL: no FROM and no WHERE → empty expression, no error")
def _():
    expr, warnings = _dql_to_jsonlogic("TABLE title, type")
    # Should produce something (even an empty dict or trivially-true expr)
    assert isinstance(expr, dict), f"Expected dict, got {type(expr)}"


@test("DQL: OR skips the WHERE clause with a warning instead of dropping a branch silently")
def _():
    expr, warnings = _dql_to_jsonlogic('LIST FROM "Notes" WHERE status = "a" OR status = "b"')
    assert expr == {"glob": ["Notes/*", {"var": "path"}]}, expr
    assert any("OR is not supported" in w for w in warnings), warnings


@test("DQL: an OR inside a quoted value is not treated as an operator")
def _():
    expr, warnings = _dql_to_jsonlogic('LIST WHERE contains(tags, "this OR that")')
    assert expr == {"in": ["this OR that", {"var": "tags"}]}, expr
    assert not warnings, warnings


@test("DQL: file.name and contains(file.tags, ...) translate as documented")
def _():
    expr, _w = _dql_to_jsonlogic('LIST WHERE file.name = "plan" AND contains(file.tags, "x")')
    name = {"or": [{"==": [{"var": "path"}, "plan.md"]}, {"glob": ["*/plan.md", {"var": "path"}]}]}
    assert expr == {"and": [name, {"in": ["x", {"var": "tags"}]}]}, expr


@test("DQL: FROM combines sources with AND, OR, - and parentheses instead of dropping them")
def _():
    g = lambda f: {"glob": [f + "/*", {"var": "path"}]}
    t = lambda x: {"in": [x, {"var": "tags"}]}
    for q, want in [
        ('LIST FROM "a" AND #b', {"and": [g("a"), t("b")]}),
        ('LIST FROM "A" OR "B"', {"or": [g("A"), g("B")]}),
        ('LIST FROM -#x', {"!": [t("x")]}),
        ('LIST FROM (#a OR #b) AND "x"', {"and": [{"or": [t("a"), t("b")]}, g("x")]}),
    ]:
        expr, warnings = _dql_to_jsonlogic(q)
        assert expr == want and not warnings, (q, expr, warnings)


@test("DQL: a FROM it can't translate warns that the results are not limited")
def _():
    for q in ('LIST FROM #a OR #b AND "c"', "LIST FROM [[note]]", "LIST FROM outgoing([[x]])"):
        expr, warnings = _dql_to_jsonlogic(q)
        assert expr == {"!=": [{"var": "path"}, ""]}, (q, expr)
        assert any("NOT limited" in w for w in warnings), (q, warnings)


@test("DQL: AND inside a quoted value does not split the WHERE")
def _():
    expr, warnings = _dql_to_jsonlogic('LIST WHERE contains(tags, "a and b") AND contains(tags, "c")')
    assert expr == {"and": [{"in": ["a and b", {"var": "tags"}]}, {"in": ["c", {"var": "tags"}]}]}, expr
    assert not warnings, warnings


@test("DQL: SORT, LIMIT and friends inside a string literal draw no warning; real ones warn once")
def _():
    _expr, warnings = _dql_to_jsonlogic('LIST FROM "x" WHERE contains(tags, "limit sort group by")')
    assert not warnings, warnings
    _expr, warnings = _dql_to_jsonlogic('LIST FROM "x" SORT file.name LIMIT 3 FLATTEN a GROUP BY b')
    assert [w.split()[0] + " " + w.split()[1] if w.startswith("GROUP") else w.split()[0] for w in warnings] == \
        ["SORT", "LIMIT", "FLATTEN", "GROUP BY"], warnings


@test("DQL: a keyword repeated in the query warns once")
def _():
    _expr, warnings = _dql_to_jsonlogic('LIST FROM "x" SORT a SORT b')
    assert len(warnings) == 1, warnings


@test("DQL: file.name matches the exact name, at the root or in a folder, not foobar.md")
def _():
    expr, _w = _dql_to_jsonlogic('LIST WHERE file.name = "foo"')
    assert expr == {"or": [{"==": [{"var": "path"}, "foo.md"]}, {"glob": ["*/foo.md", {"var": "path"}]}]}, expr
    _expr, warnings = _dql_to_jsonlogic('LIST WHERE file.name = "a*b"')
    assert any("glob characters" in w for w in warnings), warnings


@test("DQL: a field comparison and an unsupported condition each warn that they change the query")
def _():
    _expr, warnings = _dql_to_jsonlogic('LIST WHERE author = "me" AND date > 5')
    assert any("not the same query" in w for w in warnings), warnings
    assert any("NOT limited" in w for w in warnings), warnings


# -- keywords inside #tags and path-like words ---------------------------------

@test("DQL: a keyword inside a #tag is part of the tag, not a clause")
def _():
    for q, tag in (('LIST FROM #a/limit', "a/limit"), ("LIST FROM #sort", "sort"),
                   ("LIST FROM #limit-x", "limit-x"), ("LIST FROM #x.where", "x.where")):
        expr, warnings = _dql_to_jsonlogic(q)
        assert_eq(expr, {"in": [tag, {"var": "tags"}]}, q)
        assert_eq(warnings, [], q)


@test('DQL: FROM #a/limit AND "x" keeps both sources and does not warn about LIMIT')
def _():
    expr, warnings = _dql_to_jsonlogic('LIST FROM #a/limit AND "x"')
    assert_eq(expr, {"and": [{"in": ["a/limit", {"var": "tags"}]}, {"glob": ["x/*", {"var": "path"}]}]})
    assert_eq(warnings, [])


@test('DQL: a keyword in a quoted folder path is not a clause; a real trailing SORT still warns')
def _():
    expr, warnings = _dql_to_jsonlogic('LIST FROM "folder/sort"')
    assert_eq(expr, {"glob": ["folder/sort/*", {"var": "path"}]})
    assert_eq(warnings, [])
    expr, warnings = _dql_to_jsonlogic("LIST FROM #sort SORT x")
    assert_eq(expr, {"in": ["sort", {"var": "tags"}]})
    assert_eq(warnings, ["SORT ignored (not supported in jsonlogic fallback)"])


# -- parenthesized AND groups, deep nesting, and the parser's guards -------------

@test("DQL: a fully parenthesized AND group applies both conditions")
def _():
    expr, warnings = _dql_to_jsonlogic('LIST WHERE (contains(tags,"a") AND contains(tags,"b"))')
    assert_eq(expr, {"and": [{"in": ["a", {"var": "tags"}]}, {"in": ["b", {"var": "tags"}]}]})
    assert_eq(warnings, [])
    expr, warnings = _dql_to_jsonlogic('LIST WHERE ((contains(tags,"a") AND (contains(tags,"b") AND contains(tags,"c"))))')
    assert_eq([c["in"][0] for c in expr["and"]], ["a", "b", "c"])
    assert_eq(warnings, [])


@test("DQL: very deep FROM nesting warns instead of raising RecursionError")
def _():
    for q in ("LIST FROM " + "(" * 100000 + '"x"' + ")" * 100000, "LIST FROM " + "-" * 100000 + '"x"'):
        expr, warnings = _dql_to_jsonlogic(q)
        assert_eq(expr, {"!=": [{"var": "path"}, ""]})
        assert len(warnings) == 1 and "NOT limited" in warnings[0], warnings


@test("DQL: FROM guards: unbalanced parentheses and trailing tokens drop the clause with a warning")
def _():
    for q, why in (('LIST FROM ("a" AND "b"', "unbalanced"), ('LIST FROM "a" "b"', "unexpected"),
                   ('LIST FROM "a" )', "unexpected")):
        expr, warnings = _dql_to_jsonlogic(q)
        assert_eq(expr, {"!=": [{"var": "path"}, ""]}, q)
        assert len(warnings) == 1 and why in warnings[0] and "NOT limited" in warnings[0], (q, warnings)


@test("DQL: AND splitting tracks parenthesis depth")
def _():
    from scripts.dql import _split_and
    assert_eq([p.strip() for p in _split_and("(a AND b) AND c")], ["(a AND b)", "c"])
    assert_eq([p.strip() for p in _split_and("((a AND b) AND c) AND d")], ["((a AND b) AND c)", "d"])
    assert_eq([p.strip() for p in _split_and("(a) AND (b)")], ["(a)", "(b)"])


@test("DQL: file.name is an exact match: foo.md.md and foobar do not match foo")
def _():
    expr, _w = _dql_to_jsonlogic('LIST WHERE file.name = "foo"')
    assert_eq(expr, {"or": [{"==": [{"var": "path"}, "foo.md"]}, {"glob": ["*/foo.md", {"var": "path"}]}]})
    expr, warnings = _dql_to_jsonlogic('LIST WHERE file.name = "foo" extra')
    assert_eq(expr, {"!=": [{"var": "path"}, ""]})
    assert any("NOT limited" in w for w in warnings), warnings



# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main() -> None:
    global PASSED, FAILED
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            PASSED += 1
        except Exception as exc:
            print(f"  FAIL  {name}")
            print(f"        {exc}")
            FAILED += 1

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
