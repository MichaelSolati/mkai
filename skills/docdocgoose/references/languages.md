# Doc syntax by language

Every language splits docs into the same three layers, but each has its own syntax and its own tools that read it. Edit within the repo's convention, and check for a config file (`typedoc.json`, `pyproject.toml`, `clippy.toml`, `.golangci.yml`, `checkstyle.xml`) that says which one applies.

## Contents

- [The three layers](#the-three-layers)
- [TypeScript and JavaScript](#typescript-and-javascript)
- [Python](#python)
- [Go](#go)
- [Rust](#rust)
- [Java and Kotlin](#java-and-kotlin)
- [C#](#c)
- [Languages not listed](#languages-not-listed)

## The three layers

| Layer | What it holds | Test for a good one |
|---|---|---|
| Module, package, or file | What the unit is for and how it fits with its neighbors | A newcomer knows whether this is the file they need |
| Declaration: function, method, class, type, constant | The contract: inputs, outputs, errors, side effects, units, ordering | A caller can use it without reading the body |
| Inline | Why a line or block exists, when the code can't show it | A future editor doesn't undo something on purpose |

Put each fact in the layer that matches it. A contract written as an inline comment above a function belongs in the declaration doc, where tools and editors surface it. A "why" written in a declaration doc that only matters to one line belongs next to that line. When you find a true fact in the wrong layer, move it in the same edit instead of deleting it.

Types change what's redundant. In a typed signature, a doc that only repeats a parameter's type is noise. In an untyped one, the same sentence is the only record of the type, so it's a fact.

## TypeScript and JavaScript

- **Declaration docs:** `/** ... */` block (JSDoc or TSDoc) directly above the declaration. The first sentence is the summary.
- **Sections the tools read:** `@param name`, `@returns`, `@throws`, `@example`, `@deprecated`, `@see`. TSDoc tags carry no `{type}` braces; JSDoc in `.js` files uses them. Match the repo.
- **Redundant in `.ts`:** types inside `@param {string}`. The signature already has them.
- **Inline:** `//`. Leave `// eslint-disable`, `// @ts-expect-error`, `// prettier-ignore`, and `/// <reference ...>` alone.
- **Tools:** typedoc, API Extractor, `eslint-plugin-jsdoc`. A lint rule such as `jsdoc/require-param` makes an apparently redundant `@param` required.

## Python

- **Declaration docs:** a string literal as the first statement inside the function, class, or module (a docstring, PEP 257). The doc goes below the `def` line, not above it. A `#` comment above a `def` isn't a docstring and tools ignore it.
- **Formats:** Google style (`Args:`, `Returns:`, `Raises:`), NumPy style (underlined section headers), or Sphinx/reST (`:param x:`). Detect which one the repo uses from sibling docstrings and keep it.
- **Redundant with type hints:** the type in `Args:` entries. The description stays.
- **Doctests:** `>>>` lines run under `pytest --doctest-modules` or similar. Don't touch their expected output unless the code changed.
- **Inline:** `#`. Leave `# noqa`, `# type: ignore`, `# pragma: no cover`, `# fmt: off`, and `# pylint: disable` alone.
- **Tools:** Sphinx autodoc, mkdocstrings, `pydocstyle` or ruff's `D` rules. Check `pyproject.toml` for enabled `D` rules before deleting a docstring.

## Go

- **Declaration docs:** a `//` comment block directly above an exported declaration, with no blank line between. It starts with the identifier's name: `// Parse reads ...`. That form is a convention that `revive`, `staticcheck`, and `go doc` rely on, so don't reword the opening to drop the name.
- **No tags.** Go has no `@param` or `@return`. Parameters and results are described in prose, in the sentences. Don't add tag syntax.
- **Package docs:** a comment above the `package` clause, starting `// Package name ...`. Large packages put it in `doc.go`.
- **Formatting:** headings, lists, and code blocks use gofmt's doc comment syntax (a line starting `# ` is a heading, an indented line is a code block). `gofmt` rewrites comments, so run it after editing.
- **Deprecation:** a paragraph starting `Deprecated:` is machine-read.
- **Inline:** `//`. Leave `//go:generate`, `//go:build`, `//nolint`, and `//lint:ignore` alone.
- **Unexported identifiers** need no doc. Don't add any unless a hidden fact is at stake.

## Rust

- **Declaration docs:** `///` above an item, Markdown inside. `//!` inside a module or crate root documents the enclosing item. `/** */` and `/*! */` exist but are rare.
- **Conventional sections:** `# Errors` (when it returns `Err`, and which variants), `# Panics` (when it panics), `# Safety` (required for `unsafe fn`, states the caller's obligations), and `# Examples`. These are conventions that Clippy checks (`missing_errors_doc`, `missing_panics_doc`, `missing_safety_doc`), so a section that looks redundant may be required.
- **Doctests:** code blocks in `///` run under `cargo test`. A changed signature can break them, so treat a stale example as a FIX.
- **Redundant:** a `# Arguments` list that only repeats typed parameter names.
- **Inline:** `//`. Leave `#[allow(...)]`, `#[cfg(...)]`, and `// SAFETY:` comments alone. A `// SAFETY:` comment above an `unsafe` block states why the block is sound, and it is always a KEEP unless it's wrong.
- **Tools:** rustdoc, `#![warn(missing_docs)]`, Clippy.

## Java and Kotlin

- **Declaration docs:** Javadoc `/** ... */` above the class, method, or field. KDoc is the same syntax with Markdown inside. The first sentence is the summary shown in indexes.
- **Tags:** `@param`, `@return`, `@throws` (Javadoc) or `@throws`/`@exception` (KDoc), `@see`, `@since`, `@deprecated`. HTML is allowed in Javadoc (`<p>`, `{@code x}`, `{@link Type}`).
- **Overrides:** `{@inheritDoc}` or no doc at all on a method that carries `@Override`. Don't copy the parent's doc into the override.
- **Redundant:** `@param` text that only repeats a parameter name, but see tooling below.
- **Inline:** `//`. Leave `@SuppressWarnings`, `// NOSONAR`, and `// CHECKSTYLE:OFF` alone.
- **Tools:** javadoc and Dokka. Checkstyle's `JavadocMethod` and the `-Xdoclint` compiler flag fail the build on missing or malformed tags, so check the build config before cutting a tag.

## C#

- **Declaration docs:** XML doc comments with `///` above the member: `<summary>`, `<param name="x">`, `<returns>`, `<exception cref="T">`, `<remarks>`, `<example>`. Keep the XML well-formed, since a broken tag becomes a compiler warning.
- **Tools:** the compiler with `GenerateDocumentationFile`, DocFX, and analyzers CS1591 (missing doc on public member) and CS1573. Check the project file before deleting docs on a public member.
- **Inline:** `//`. Leave `#pragma warning`, `#region`, and `// ReSharper disable` alone.

## Languages not listed

For any other language, work out four things from the repo before judging a doc: the syntax for the declaration layer, whether it uses tags or prose, what tool consumes it (a generator, a linter, an IDE), and what directive comments the repo uses. Sibling docs and the build config answer all four. Then apply the same three layers and the same three questions from [the docdocgoose steps](../SKILL.md).
