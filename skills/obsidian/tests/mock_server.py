#!/usr/bin/env python3
"""Stateful mock of the Obsidian Local REST API.

Starts an HTTP server on a random port.  Maintains an in-memory VAULT dict
so tests can seed content and assert on reads/writes/deletes.

Usage (as a subprocess):
    proc = subprocess.Popen(
        [sys.executable, "mock_server.py"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    port_line = proc.stdout.readline().decode().strip()  # "PORT 54321"
    port = int(port_line.split()[1])

Seed the vault via POST /__test__/seed with a JSON body:
    {"Memory/user/role.md": "# Role\n\ncontent"}
"""
from __future__ import annotations

import json
import re
import socketserver
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class _Handler(BaseHTTPRequestHandler):
    # In-memory vault: path -> raw markdown string
    vault: dict[str, str] = {}
    # Paths explicitly deleted (should 404 on read)
    deleted: set[str] = set()
    lock = threading.Lock()
    # Last raw request path seen — for URL-encoding assertions in tests
    last_request_path: str = ""
    # Every non-introspection request as [method, path], for read-only assertions
    request_log: list = []

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length else b""

    def _send_json(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, code: int, body: str) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/markdown")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _note_envelope(self, path: str, content: str) -> dict:
        """Synthesise the application/vnd.olrapi.note+json envelope."""
        fm: dict = {}
        tags: list[str] = []
        fm_match = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
        if fm_match:
            key = None
            for line in fm_match.group(1).splitlines():
                m = re.match(r"^(\w+):\s*(.+)$", line)
                if m:
                    fm[m.group(1)] = m.group(2).strip().strip('"')
                    key = None
                    continue
                # A block list ("key:" then "  - item"): the real API returns parsed YAML, without the quotes.
                m = re.match(r"^(\w+):\s*$", line)
                if m:
                    key, fm[key] = m.group(1), []
                    continue
                m = re.match(r"^\s+-\s+(.*)$", line)
                if m and key:
                    fm[key].append(m.group(1).strip().strip('"'))
            raw_tags = fm.get("tags", "")
            if isinstance(raw_tags, list):
                tags = raw_tags
            elif raw_tags:
                tags = [t.strip().strip("[]") for t in raw_tags.split(",")]
        return {
            "path": path,
            "content": content,
            "frontmatter": fm,
            "tags": tags,
            "stat": {"mtime": 1748736000000, "ctime": 1748736000000, "size": len(content)},
        }

    def _list_folder(self, folder_prefix: str) -> list[str]:
        """Return vault entries directly under folder_prefix (non-recursive)."""
        with self.lock:
            seen: set[str] = set()
            out: list[str] = []
            for path in self.vault:
                if not path.startswith(folder_prefix):
                    continue
                rest = path[len(folder_prefix):]
                slash = rest.find("/")
                if slash == -1:
                    # Direct child file
                    if rest not in seen:
                        seen.add(rest)
                        out.append(rest)
                else:
                    # Sub-folder — emit the folder name with trailing /
                    subfolder = rest[:slash + 1]
                    if subfolder not in seen:
                        seen.add(subfolder)
                        out.append(subfolder)
            return out

    @staticmethod
    def _headings(content: str) -> list[tuple[tuple[str, ...], int, int]]:
        """Return ``(path, line_index, level)`` for each heading, skipping fenced code.

        *path* is the full chain of ancestor headings, as the real API requires.
        """
        found: list[tuple[tuple[str, ...], int, int]] = []
        stack: list[tuple[int, str]] = []
        fence = None
        for i, line in enumerate(content.split("\n")):
            marker = line.lstrip()[:3]
            if marker in ("```", "~~~"):
                fence = None if fence == marker else (fence or marker)
                continue
            if fence:
                continue
            m = re.match(r"^(#{1,6}) (.+?)\s*$", line)
            if not m:
                continue
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2)))
            found.append((tuple(t for _, t in stack), i, level))
        return found

    def _document_map(self, content: str) -> dict:
        tree: dict = {}
        for path, _i, _l in self._headings(content):
            node = tree
            for name in path:
                node = node.setdefault(name, {})
        fm = re.match(r"^---\n(.*?)\n---\n", content, re.DOTALL)
        fields = re.findall(r"^(\w+):", fm.group(1), re.MULTILINE) if fm else []
        return {"version": "mock", "frontmatterFields": fields, "headings": tree, "blocks": []}

    def _section_bounds(self, content: str, levels: tuple[str, ...]):
        """Return (heading_line, body_start, end) line indexes for the full heading path, or None."""
        lines = content.split("\n")
        heads = self._headings(content)
        for n, (path, i, level) in enumerate(heads):
            if path == levels:
                end = len(lines)
                for _p2, i2, l2 in heads[n + 1:]:
                    if l2 <= level:
                        end = i2
                        break
                return i, i + 1, end
        return None

    def _apply_heading_patch(self, content: str, levels, operation: str, body: str, create: bool = False):
        """Heading-targeted patch with the real API's rules: the target is a full heading path."""
        levels = tuple(levels) if isinstance(levels, (list, tuple)) else (str(levels),)
        bounds = self._section_bounds(content, levels)
        lines = content.split("\n")
        if bounds is None:
            if not create:
                return None
            depth = len(levels)
            return content.rstrip("\n") + f"\n{'#' * depth} {levels[-1]}\n{body}\n"
        head, start, end = bounds
        existing = "\n".join(lines[start:end])
        if operation == "replace":
            new_body = "\n" + body + "\n"
        elif operation == "prepend":
            new_body = "\n" + body + "\n" + existing.lstrip("\n")
        else:
            new_body = existing.rstrip("\n") + "\n" + body + "\n"
        return "\n".join(lines[:start] + new_body.split("\n") + lines[end:])

    config: dict = {"auto_update_links": True}

    def _update_links_like_obsidian(self, old: str, new: str) -> None:
        """Mimic Obsidian's "Automatically update internal links" on a move.

        Links to the old path, and bare links when the name is unique, are rewritten to the
        new full path. Links in code aren't special-cased here.
        """
        old_stem, new_stem = old[:-3] if old.endswith(".md") else old, new[:-3] if new.endswith(".md") else new
        old_name = old_stem.rsplit("/", 1)[-1]
        others = [k[:-3].rsplit("/", 1)[-1] for k in self.vault if k.endswith(".md") and k not in (old, new)]
        for key, text in list(self.vault.items()):
            updated = re.sub(r"\[\[" + re.escape(old_stem) + r"(?=[\]|#^])", "[[" + new_stem, text)
            if old_name not in others:
                updated = re.sub(r"\[\[" + re.escape(old_name) + r"(?=[\]|#^])", "[[" + new_stem, updated)
            if updated != text:
                self.vault[key] = updated

    def _stored_spelling(self, path: str) -> str:
        """On a case-insensitive vault (macOS, Windows) a path resolves to the spelling on disk.

        A folder path (trailing ``/``) resolves to the stored folder prefix. A path that
        matches nothing is returned as typed.
        """
        low = path.lower()
        with self.lock:
            for key in self.vault:
                if path.endswith("/") or path == "":
                    if key.lower().startswith(low):
                        return key[: len(path)]
                elif key.lower() == low:
                    return key
        return path

    def _dispatch(self) -> None:
        p = self.path.split("?")[0]
        # Record the raw path for test introspection (skip the introspection endpoint itself)
        if not p.startswith("/__test__/"):
            with self.lock:
                _Handler.last_request_path = self.path
                _Handler.request_log.append([self.command, p])

        # Test seed endpoint
        if p == "/__test__/seed":
            data = self._read_body()
            with self.lock:
                payload = json.loads(data)
                # {"__config__": {...}} changes server behavior instead of seeding a note.
                _Handler.config.update(payload.pop("__config__", {}))
                self.vault.update(payload)
                # Seeding a path removes it from deleted set
                for k in payload:
                    self.deleted.discard(k)
            return self._send_json(200, {"ok": True})

        # Test introspection — returns the raw path the server received
        if p == "/__test__/last-request":
            with self.lock:
                return self._send_json(200, {"path": _Handler.last_request_path})

        # Test introspection — every request seen since the last reset
        if p == "/__test__/requests":
            with self.lock:
                log = list(_Handler.request_log)
                if self.command == "DELETE":
                    _Handler.request_log.clear()
            return self._send_json(200, {"requests": log})

        # Root health check
        if p == "/":
            return self._send_json(200, {"versions": {"self": "3.0.0", "obsidian": "1.8.0"}})

        # Tag listing
        if p == "/tags/":
            return self._send_json(200, {"tags": [{"name": "test", "count": 1}]})

        # Commands listing
        if p == "/commands/":
            return self._send_json(200, {"commands": [{"id": "cmd:test", "name": "Test"}]})

        # Active note
        if p == "/active/":
            return self._send_json(200, {
                "path": "Active/note.md", "content": "# Active",
                "frontmatter": {}, "tags": [],
            })

        # Search endpoints
        if p.startswith("/search/"):
            raw_body = self._read_body()
            import urllib.parse as _up
            content_type = self.headers.get("Content-Type", "")
            query_param = self.path.split("query=")[-1].split("&")[0] if "query=" in self.path else ""
            query_param = _up.unquote_plus(query_param).lower()

            if "dataview.dql" in content_type:
                # Like a vault without the Dataview plugin
                return self._send_json(400, {"message": "Dataview is not available", "errorCode": 40070})

            with self.lock:
                if "jsonlogic" in content_type or (raw_body and not query_param):
                    # JsonLogic tag query — match notes by tag
                    try:
                        expr = json.loads(raw_body) if raw_body else {}
                    except Exception:
                        expr = {}
                    tag_filter = None
                    if isinstance(expr, dict) and "in" in expr:
                        operands = expr["in"]
                        if isinstance(operands, list) and len(operands) >= 1:
                            tag_filter = str(operands[0])
                    results = []
                    for vpath, vcontent in self.vault.items():
                        envelope = self._note_envelope(vpath, vcontent)
                        note_tags = envelope.get("tags", [])
                        if tag_filter is None or tag_filter in note_tags:
                            results.append({
                                "filename": vpath,
                                "frontmatter": envelope.get("frontmatter", {}),
                                "tags": note_tags,
                            })
                else:
                    # Simple text query
                    results = [
                        {"filename": vpath, "score": 1.0, "matches": []}
                        for vpath, vcontent in self.vault.items()
                        if query_param and query_param in vcontent.lower()
                    ]
                    if not results and not query_param:
                        results = [{"filename": "Projects/test/decisions.md", "score": 1.0, "matches": []}]

            return self._send_json(200, results)

        # Vault CRUD
        if p.startswith("/vault/"):
            vault_path = p[len("/vault/"):]
            import urllib.parse
            vault_path = urllib.parse.unquote(vault_path)
            if _Handler.config.get("case_insensitive"):
                vault_path = self._stored_spelling(vault_path)

            if self.command == "GET":
                if vault_path.endswith("/") or vault_path == "":
                    entries = self._list_folder(vault_path)
                    return self._send_json(200, {"files": entries})
                accept = self.headers.get("Accept", "application/json")
                parts = vault_path.split("/heading/", 1)
                if len(parts) == 2:
                    # Path-element targeting: the full heading path, one URL segment per level.
                    note, levels = parts[0], tuple(urllib.parse.unquote(x) for x in parts[1].split("/"))
                    with self.lock:
                        content = self.vault.get(note)
                    if content is None or note in self.deleted:
                        return self._send_json(404, {"error": f"Not found: {note}"})
                    bounds = self._section_bounds(content, levels)
                    if bounds is None:
                        return self._send_json(404, {"message": "Not Found", "errorCode": 40400})
                    if "note+json" in accept:
                        # The real server ignores the sub-part target for this media type.
                        return self._send_json(200, self._note_envelope(note, content))
                    _h, start, end = bounds
                    return self._send_text(200, "\n".join(content.split("\n")[start:end]))
                with self.lock:
                    content = self.vault.get(vault_path)
                    is_deleted = vault_path in self.deleted
                # Like real Obsidian: paths that were never written, or were deleted, are 404.
                if is_deleted or content is None:
                    return self._send_json(404, {"error": f"Not found: {vault_path}"})
                if "text/markdown" in accept:
                    return self._send_text(200, content)
                if "document-map" in accept:
                    return self._send_json(200, self._document_map(content))
                return self._send_json(200, self._note_envelope(vault_path, content))

            if self.command == "PUT":
                body = self._read_body().decode("utf-8")
                with self.lock:
                    self.vault[vault_path] = body
                    self.deleted.discard(vault_path)
                return self._send_json(204, {})

            if self.command == "POST":
                body = self._read_body().decode("utf-8")
                with self.lock:
                    # Like real Obsidian: a POST to a missing (or deleted) file creates it
                    base = "" if vault_path in self.deleted else self.vault.get(vault_path, "")
                    self.vault[vault_path] = base + body
                    self.deleted.discard(vault_path)
                return self._send_json(200, {"ok": True})

            if self.command == "PATCH":
                body = self._read_body().decode("utf-8")
                with self.lock:
                    if vault_path not in self.vault or vault_path in self.deleted:
                        return self._send_json(404, {"message": "Not Found", "errorCode": 40400})
                    current = self.vault[vault_path]

                    # v2 instruction mode: JSON body with targetType/target/operation
                    content_type = self.headers.get("Content-Type", "")
                    if "application/json" in content_type and body.startswith("{"):
                        try:
                            instr = json.loads(body)
                        except Exception:
                            instr = {}
                        target_type = instr.get("targetType", "")
                        target = instr.get("target", "")
                        operation = instr.get("operation", "replace")
                        if target_type == "frontmatter":
                            # Update the frontmatter field in-place
                            key = target if isinstance(target, str) else ""
                            value = instr.get("value")
                            fm_match = re.match(r"^(---\n)(.*?)(\n---\n)", current, re.DOTALL)
                            if fm_match and key:
                                fm_block = fm_match.group(2)
                                # Replace or add the key
                                # The key's line plus any "  - item" lines under it, so a replace drops the old list.
                                key_re = re.compile(r"^" + re.escape(key) + r":.*(?:\n[ \t]*- .*)*$", re.MULTILINE)
                                if isinstance(value, list):
                                    yaml_val = "\n  - ".join([""] + [str(v) for v in value])
                                    new_line = f"{key}:{yaml_val}"
                                elif isinstance(value, bool):
                                    new_line = f"{key}: {'true' if value else 'false'}"
                                elif value is None:
                                    new_line = f"{key}:"
                                else:
                                    new_line = f"{key}: {value}"
                                if key_re.search(fm_block):
                                    new_fm = key_re.sub(lambda _m: new_line, fm_block)
                                else:
                                    new_fm = fm_block + "\n" + new_line
                                new = fm_match.group(1) + new_fm + fm_match.group(3) + current[fm_match.end():]
                            else:
                                # No frontmatter yet — create it
                                if key:
                                    new = f"---\n{key}: {value}\n---\n{current}"
                                else:
                                    new = current
                        elif target_type == "heading":
                            content_val = instr.get("content", "")
                            new = self._apply_heading_patch(
                                current, target, operation, content_val, bool(instr.get("createTargetIfMissing"))
                            )
                            if new is None:
                                return self._send_json(404, {
                                    "message": f"Not Found\ncould not resolve heading target {json.dumps(target)}",
                                    "errorCode": 40400,
                                })
                        else:
                            new = current + instr.get("content", body)
                    else:
                        # The real server rejects the deprecated Target-Type header mode.
                        return self._send_json(400, {"message": "Header-based targeting is deprecated", "errorCode": 40083})

                    self.vault[vault_path] = new
                return self._send_json(200, {"ok": True})

            if self.command in ("MOVE", "COPY"):
                import urllib.parse as _up
                dest = _up.unquote(self.headers.get("Destination", ""))
                if not dest:
                    return self._send_json(400, {"error": "Missing Destination header"})
                with self.lock:
                    if vault_path not in self.vault:
                        return self._send_json(404, {"error": f"Not found: {vault_path}"})
                    if self.command == "MOVE" and _Handler.config.get("case_insensitive") and any(
                        k.lower() == dest.lower() for k in self.vault
                    ):
                        # Obsidian refuses a rename onto an existing name, itself in another case included.
                        return self._send_json(409, {"message": "Destination file already exists!", "errorCode": 40900})
                    content = self.vault[vault_path]
                    self.vault[dest] = content
                    if self.command == "MOVE" and _Handler.config.get("auto_update_links", True):
                        self._update_links_like_obsidian(vault_path, dest)
                    self.deleted.discard(dest)
                    if self.command == "MOVE":
                        self.vault.pop(vault_path, None)
                        self.deleted.add(vault_path)
                return self._send_json(204, {})

            if self.command == "DELETE":
                with self.lock:
                    if vault_path.endswith("/"):
                        return self._send_json(405, {"message": "Request method is valid only for file paths", "errorCode": 40510})
                    prefix = vault_path + "/"
                    children = [k for k in self.vault if k.startswith(prefix)]
                    if vault_path not in self.vault and not children:
                        return self._send_json(404, {"message": "Not Found", "errorCode": 40400})
                    # Like the real server, deleting a directory is recursive.
                    for k in [vault_path, *children]:
                        self.vault.pop(k, None)
                        self.deleted.add(k)
                return self._send_json(200, {"ok": True})

        # Open endpoint
        if p.startswith("/open/"):
            self._read_body()
            return self._send_json(200, {"ok": True})

        # Periodic notes
        if p.startswith("/periodic/"):
            return self._send_json(200, {
                "path": "Daily/2026-06-01.md", "content": "", "frontmatter": {}, "tags": [],
            })

        self._send_json(404, {"error": f"Not found: {p}"})

    def do_GET(self): self._dispatch()
    def do_POST(self): self._dispatch()
    def do_PUT(self): self._dispatch()
    def do_PATCH(self): self._dispatch()
    def do_DELETE(self): self._dispatch()
    def do_MOVE(self): self._dispatch()
    def do_COPY(self): self._dispatch()

    def log_message(self, *_): pass  # silence default server logging


class QuickHTTPServer(HTTPServer):
    """An HTTPServer that skips the lookup of its own host name (socket.getfqdn).

    That lookup can stall for minutes on a CI runner, and a test waiting for the server to announce its
    port then hangs the whole job.
    """

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class QuickThreadingHTTPServer(socketserver.ThreadingMixIn, QuickHTTPServer):
    daemon_threads = True


def main() -> None:
    server = QuickHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    sys.stdout.write(f"PORT {port}\n")
    sys.stdout.flush()
    server.serve_forever()


if __name__ == "__main__":
    main()
