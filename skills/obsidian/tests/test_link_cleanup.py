#!/usr/bin/env python3
"""Tests for delete backlink reporting, link-health, and relate injection.

Updated for the modular skill: cmd_delete now reports backlinks for manual
review (does not auto-fix them), and cmd_link_health outputs a plain text
report (no --json or --fix-unresolved flags in the modular version).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, harness_full

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _ref_note(target: str) -> str:
    """A note whose Related Notes section points at target (stem-only link)."""
    stem = Path(target).stem
    return (
        f"---\ntitle: Referrer\ntype: note\ntags: [memory, feedback]\n---\n\n"
        f"# Referrer\n\nSome body text.\n\n"
        f"## Related Notes\n\n- [[{target}|{stem}]]\n"
    )


def _target_note() -> str:
    return (
        "---\ntitle: Target\ntype: note\ntags: [memory, feedback]\n---\n\n"
        "# Target\n\nThis is the target note.\n"
    )


# ---------------------------------------------------------------------------
# delete — backlink reporting (report but don't auto-rewrite)
# ---------------------------------------------------------------------------

@test("delete removes the target note from the vault")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/project/target.md": _target_note(),
        })
        r = run("delete", "Memory/project/target.md")
        assert_eq(r.returncode, 0, "delete should succeed")

        # Target should be gone (404 → expect_ok=False)
        ra = run("read", "Memory/project/target.md", expect_ok=False)
        assert ra.returncode != 0, "deleted note should no longer be readable"


@test("delete reports backlinks in output")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/project/target.md": _target_note(),
            "Memory/feedback/ref-a.md": _ref_note("Memory/project/target"),
        })
        r = run("delete", "Memory/project/target.md")
        assert_eq(r.returncode, 0, "delete should succeed")
        # The new delete reports backlinks for manual review rather than rewriting
        # _ref_note puts the link on line 13
        assert_in("Backlinks pointing at Memory/project/target.md (manual review needed):\n"
                  "  Memory/feedback/ref-a.md:13  - [[Memory/project/target|target]]\n"
                  "Deleted: Memory/project/target.md\n", r.stdout)


@test("delete: deleted note is gone, referrer backlink noted")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/project/target.md": _target_note(),
            "Memory/feedback/ref-a.md": _ref_note("Memory/project/target"),
            "Memory/feedback/ref-b.md": _ref_note("Memory/project/target"),
        })
        r = run("delete", "Memory/project/target.md")
        assert_eq(r.returncode, 0, "delete should succeed")

        # Target should be gone
        ra = run("read", "Memory/project/target.md", expect_ok=False)
        assert ra.returncode != 0, "deleted note should no longer be readable"

        # Both referrers are reported, one line each
        for name in ("ref-a", "ref-b"):
            assert_in(f"  Memory/feedback/{name}.md:13  - [[Memory/project/target|target]]\n", r.stdout)
        assert_eq(r.stdout.count("Memory/feedback/"), 2, "one entry per referrer")


# ---------------------------------------------------------------------------
# link-health — plain text output
# ---------------------------------------------------------------------------

@test("link-health returns zero exit code and prints report")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/feedback/orphan.md": (
                "---\ntitle: Orphan\ntype: note\ntags: [memory]\n---\n\n# Orphan\n\nNo one links here.\n"
            ),
        })
        r = run("link-health")
        assert_eq(r.returncode, 0, "link-health should succeed")
        # Output should include the two section headers from cmd_link_health
        combined = r.stdout + r.stderr
        assert_in("Broken links", combined, "Output should have 'Broken links' section")
        assert_in("Orphaned notes", combined, "Output should have 'Orphaned notes' section")


@test("link-health reports orphaned notes")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/feedback/truly-orphan.md": (
                "---\ntitle: Orphan\ntype: note\ntags: [memory]\n---\n\n# Orphan\n\nNo one links here.\n"
            ),
        })
        r = run("link-health")
        assert_eq(r.returncode, 0)
        assert_in("truly-orphan", r.stdout,
                  "truly-orphan.md should appear in orphans output")


@test("link-health reports broken wikilinks")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/feedback/broken-ref.md": (
                "---\ntitle: Broken ref\ntype: note\ntags: [memory]\n---\n\n"
                "# Broken ref\n\n## Related Notes\n\n- [[Memory/project/missing-note|missing-note]]\n"
            ),
        })
        r = run("link-health")
        assert_eq(r.returncode, 0)
        assert_in("missing-note", r.stdout,
                  "missing-note should appear in broken links output")


# ---------------------------------------------------------------------------
# relate — injects Related Notes bullets
# ---------------------------------------------------------------------------

@test("relate runs successfully and prints output")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/feedback/note-a.md": (
                "---\ntitle: Note A\ntype: note\ntags: [memory, feedback]\n---\n\n# Note A\n\nContent A.\n"
            ),
            "Memory/feedback/note-b.md": (
                "---\ntitle: Note B\ntype: note\ntags: [memory, feedback]\n---\n\n# Note B\n\nContent B.\n"
            ),
        })
        r = run("relate", "Memory/feedback/note-a.md")
        assert_eq(r.returncode, 0, "relate should succeed")
        # relate should mention the path it's operating on
        combined = r.stdout + r.stderr
        assert_in("note-a", combined,
                  "relate output should mention the source note")


@test("relate --dry-run does not fail")
def _():
    with harness_full() as (run, seed):
        seed({
            "Memory/feedback/note-a.md": (
                "---\ntitle: Note A\ntype: note\ntags: [memory, feedback]\n---\n\n# Note A\n\nContent A.\n"
            ),
        })
        r = run("relate", "Memory/feedback/note-a.md", "--dry-run")
        assert_eq(r.returncode, 0, "relate --dry-run should succeed")
        # Either "dry run / no changes" message (when related notes found)
        # or "No related notes found." (when vault is sparse) — both are valid
        combined = r.stdout + r.stderr
        has_expected = (
            "dry run" in combined.lower()
            or "no changes" in combined.lower()
            or "no related notes" in combined.lower()
            or "related to:" in combined.lower()
        )
        assert has_expected, f"Expected some relate output, got: {combined!r}"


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
