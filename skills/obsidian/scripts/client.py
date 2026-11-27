"""Obsidian Local REST API — config loader and HTTP client.

Stdlib only. Python 3.10+.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

from . import auth
from .settings import LOOPBACK_HOSTS, get_api_url, save_settings, split_url

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_TYPES = {
    "note", "meeting", "decision", "postmortem", "rfc",
    "runbook", "project", "daily", "reference",
}
VALID_STATUSES = {"draft", "active", "review", "archived"}

BRAIN_TYPE_DIRS: dict[str, str] = {
    "decision": "decisions",
    "pattern": "patterns",
    "mistake": "mistakes",
    "question": "questions",
    "learning": "learnings",
}


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------


_KIND_BY_STATUS = {1: "config", 3: "offline", 5: "tls", 401: "auth", 403: "auth"}
FATAL_KINDS = frozenset({"offline", "tls", "auth"})


class ObsidianError(Exception):
    """Raised for HTTP or connectivity failures from the Obsidian REST API.

    ``kind`` says what went wrong; callers branch on it:
      offline  Obsidian is not running or unreachable (status 3, exit 3; hooks key off this)
      tls      TLS pin mismatch or other TLS failure (status 5, exit 5)
      auth     Obsidian rejected the API key (status 401 or 403, exit 4)
      config   bad configuration, such as an invalid API URL (status 1, exit 1)
      http     any other HTTP error; ``status`` is the server's code (exit 1)

    ``kind`` follows from ``status`` alone (1, 3, 5, 401 and 403 are the sentinels).
    Status 1 means bad configuration or a request the client refused to send.
    """

    def __init__(self, status: int, message: str) -> None:
        self.status = status
        self.message = message
        self.kind = _KIND_BY_STATUS.get(status, "http")
        super().__init__(message)

    @property
    def fatal(self) -> bool:
        """True when the whole run should stop: offline, TLS pin mismatch, or a rejected key."""
        return self.kind in FATAL_KINDS


# ---------------------------------------------------------------------------
# TLS certificate pinning (trust on first use)
# ---------------------------------------------------------------------------


class PinMismatchError(ssl.SSLError):
    """The server's certificate no longer matches the pinned fingerprint."""


def fetch_fingerprint(host: str, port: int, timeout: float = 5) -> str:
    """Return the SHA-256 fingerprint (hex) of the certificate *host*:*port* presents."""
    import socket

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
    return hashlib.sha256(der).hexdigest()


def ensure_pin(host: str, port: int, cfg: dict) -> str:
    """Return the pinned fingerprint, pinning the current certificate on first use."""
    pinned = cfg.get("cert_sha256")
    if pinned:
        return str(pinned).lower()
    try:
        fp = fetch_fingerprint(host, port)
    except OSError as e:
        raise ObsidianError(3, f"Cannot connect to Obsidian: {e}") from None
    save_settings({"cert_sha256": fp})
    cfg["cert_sha256"] = fp
    print(
        f"Pinned Obsidian's TLS certificate (sha256:{fp[:16]}…) on first use. "
        "Run `auth trust --reset` if you regenerate the certificate.",
        file=sys.stderr,
    )
    return fp


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that checks the server certificate against a pin before any request is sent."""

    def __init__(self, *args, fingerprint: str, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._fingerprint = fingerprint

    def connect(self) -> None:
        super().connect()
        der = self.sock.getpeercert(binary_form=True) or b""
        got = hashlib.sha256(der).hexdigest()
        if not hmac.compare_digest(got, self._fingerprint):
            self.close()
            raise PinMismatchError(
                "Obsidian's TLS certificate does not match the pinned fingerprint. "
                "If you regenerated it, run: auth trust --reset"
            )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: urllib would re-send the Authorization header to wherever it points.

    The Local REST API does not redirect, so a 3xx surfaces as an HTTPError.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)


class _PinnedHandler(urllib.request.HTTPSHandler):
    def __init__(self, fingerprint: str) -> None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # identity is enforced by the pin, not the CA chain
        super().__init__(context=ctx)
        self._fingerprint = fingerprint

    def https_open(self, req):
        return self.do_open(
            lambda host, **kw: _PinnedHTTPSConnection(host, fingerprint=self._fingerprint, **kw),
            req,
            context=self._context,
        )


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------


# Statuses behind ``ObsidianError.fatal``: offline (3), TLS pin mismatch (5), rejected key
# (401, 403). Callers that swallow errors check ``.fatal``; this constant stays for tests.
FATAL_STATUSES = (3, 5, 401, 403)


class ObsidianClient:
    """Zero-dependency HTTP client for the Obsidian Local REST API."""

    def __init__(self, api_url: str, api_key: str, fingerprint: str | None = None) -> None:
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        if urllib.parse.urlparse(self.api_url).scheme.lower() == "https":
            if not fingerprint:
                raise ValueError("https URLs require a pinned certificate fingerprint")
            handlers = [_PinnedHandler(fingerprint)]
        else:
            handlers = []
        # No proxy: the key goes to Obsidian only, never to an HTTP(S)_PROXY from the environment.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect, *handlers)

    # ------------------------------------------------------------------
    # Core request method
    # ------------------------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        *,
        body: dict | str | bytes | None = None,
        headers: dict[str, str] | None = None,
        accept: str = "application/json",
        content_type: str | None = None,
        timeout: float = 30,
        _preencoded: bool = False,
    ) -> dict | str:
        """Execute an HTTP request against the Obsidian Local REST API.

        Encodes *path* per-segment (split on '/') so that each path component
        has its special characters encoded while '/' separators are preserved.
        Query strings (after '?') are passed through unchanged.

        Pass ``_preencoded=True`` when the path is already fully encoded and
        must not be re-encoded (e.g. subpart URLs where the target was encoded
        with safe="" to preserve %2F within a single segment).

        Raises
        ------
        ObsidianError
            status=HTTP code on HTTP 4xx/5xx.
            status=3 on URLError (Obsidian offline / unreachable) — exit
            code 3 is the sentinel that callers and hooks use to detect
            "Obsidian is not running".
            status=5 when the TLS certificate doesn't match the pinned fingerprint.
            status=401 or 403 when Obsidian rejects the API key.
        """
        if _preencoded:
            url = f"{self.api_url}{path}"
        else:
            # Encode per-segment so that '/' separators are preserved but
            # any '/' or special characters *within* a segment are encoded.
            # Split on '?' first to protect query strings.
            path_part, sep, query = path.partition("?")
            encoded_path = "/".join(
                urllib.parse.quote(seg, safe="") for seg in path_part.split("/")
            )
            url = f"{self.api_url}{encoded_path}{sep}{query}"

        hdrs: dict[str, str] = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": accept,
        }
        if headers:
            hdrs.update(headers)

        # Serialize body and set Content-Type
        data: bytes | None = None
        if body is not None:
            if isinstance(body, dict):
                data = json.dumps(body).encode()
                hdrs.setdefault("Content-Type", "application/json")
            elif isinstance(body, str):
                data = body.encode()
                hdrs.setdefault("Content-Type", "text/markdown")
            else:
                data = body
        if content_type:
            hdrs["Content-Type"] = content_type

        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)

        try:
            with self._opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode(errors="replace") if e.fp else ""
            except (OSError, http.client.HTTPException):
                err_body = ""
            raw_err = auth.redact(err_body, self.api_key)
            if 300 <= e.code < 400:
                where = auth.redact(e.headers.get("Location", "") if e.headers else "", self.api_key)
                raise ObsidianError(
                    e.code,
                    f"Obsidian answered with a redirect (HTTP {e.code}{' to ' + where if where else ''}). "
                    "The skill does not follow redirects, so the API key stays on this host.",
                ) from None
            if e.code in (401, 403):
                raise ObsidianError(
                    e.code,
                    "Obsidian rejected the API key. Check it in Obsidian → Local REST API, "
                    "then run `auth set` to update it.",
                ) from None
            raise ObsidianError(e.code, f"HTTP {e.code}: {raw_err[:500]}") from None
        except PinMismatchError as e:
            raise ObsidianError(5, str(e)) from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, PinMismatchError):
                raise ObsidianError(5, str(e.reason)) from None
            raise ObsidianError(3, f"Cannot connect to Obsidian: {e.reason}") from None
        except TimeoutError:
            raise ObsidianError(
                3, f"Obsidian did not answer within {timeout:g} seconds. It may be busy; try again."
            ) from None
        except http.client.InvalidURL as e:  # a space or control character in the path or query
            raise ObsidianError(1, f"Invalid request URL: {e}") from None
        except (OSError, http.client.HTTPException) as e:
            raise ObsidianError(3, f"Lost the connection to Obsidian: {e}") from None

        if "json" not in accept:
            return raw  # a note's text is never parsed, even when the whole note looks like JSON
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return raw

    def request_or(self, method: str, path: str, *, default, **kw):
        """Like request() but returns `default` on non-fatal errors.

        Always re-raises fatal errors (offline, TLS pin mismatch, rejected key),
        so the top-level handler can exit with the right code instead of the caller
        reporting an empty result.
        """
        try:
            return self.request(method, path, **kw)
        except ObsidianError as e:
            if e.fatal:
                raise
            return default

    # ------------------------------------------------------------------
    # Typed read methods
    # ------------------------------------------------------------------

    def read_note_json(self, path: str) -> dict:
        """GET /vault/{path} as application/vnd.olrapi.note+json. Returns dict."""
        return self.request(  # type: ignore[return-value]
            "GET", f"/vault/{path}",
            accept="application/vnd.olrapi.note+json",
        )

    def read_document_map(self, path: str) -> dict:
        """GET /vault/{path} as application/vnd.olrapi.document-map+json."""
        return self.request(  # type: ignore[return-value]
            "GET", f"/vault/{path}",
            accept="application/vnd.olrapi.document-map+json",
        )

    def resolve_heading(self, path: str, target: str, *, must_exist: bool = True) -> list[str]:
        """Return the full heading path for *target*, as the Local REST API requires.

        The API addresses a heading by every level from the top, so ``Alpha`` under ``Top``
        is ``["Top", "Alpha"]``. *target* can be a bare heading (``Alpha``), a tail of the
        path, or the whole path joined with ``::`` (``Top::Alpha``). Matching ignores case.
        It must name one heading. With *must_exist* false, an unknown target is returned
        as given, so the API can create it.
        """
        wanted = [lvl.strip() for lvl in target.split("::")]
        doc_map = self.read_document_map(path)
        tree = doc_map.get("headings", {}) if isinstance(doc_map, dict) else {}
        paths: list[tuple[str, ...]] = []

        def walk(node: dict, prefix: tuple[str, ...]) -> None:
            for name, child in node.items():
                paths.append(prefix + (name,))
                walk(child, prefix + (name,))

        walk(tree, ())
        low = [w.lower() for w in wanted]
        exact = [p for p in paths if [x.lower() for x in p] == low]
        tails = [p for p in paths if len(p) >= len(low) and [x.lower() for x in p[-len(low):]] == low]
        matches = exact or tails
        if len(matches) == 1:
            return list(matches[0])
        if not matches and not must_exist:
            return wanted
        if not matches:
            have = ", ".join("::".join(p) for p in paths) or "(no headings)"
            raise SystemExit(f"Heading not found: {target!r}. Headings in {path}: {have}")
        options = ", ".join("::".join(p) for p in matches)
        raise SystemExit(f"Heading {target!r} is ambiguous in {path}. Use the full path: {options}")

    def read_subpart(
        self,
        path: str,
        target_type: str,
        target: str,
        scope: str = "content",
    ) -> str | dict:
        """GET a sub-part of a note using URL path segments.

        target_type: "heading" | "frontmatter" | "block"
        target: the heading text, frontmatter key, or block id (raw, unencoded)
        scope: "content" (default) | "marker" | "markerAndContent"

        Builds: /vault/{encoded-note-path}/{target_type}/{encoded-target}
        Encoding: each note path segment and the target are encoded with
        safe="" so that any '/' within a segment (e.g. a heading named
        "TODO/DONE") becomes %2F and is not treated as a path separator.

        Returns str for heading/block, dict for frontmatter field.
        """
        # Encode each segment of the note path individually (preserving '/' as separator).
        encoded_path = "/".join(
            urllib.parse.quote(seg, safe="") for seg in path.split("/")
        )
        # Headings may be nested: the target can be a '::' separated path of
        # heading texts (as returned by the document map), or a single heading
        # text.  Each level becomes its own URL path segment so the API can
        # locate the heading at any depth. Encode each level with safe="" so
        # any literal '/' within a heading name becomes %2F.
        if target_type == "heading":
            levels = self.resolve_heading(path, target)
            encoded_target = "/".join(urllib.parse.quote(lvl, safe="") for lvl in levels)
        else:
            encoded_target = urllib.parse.quote(target, safe="")
        url_path = f"/vault/{encoded_path}/{target_type}/{encoded_target}"
        hdrs: dict[str, str] = {}
        if scope != "content":
            hdrs["Target-Scope"] = scope
        # The server only honors a sub-part target for text/markdown or application/json.
        # With note+json it ignores the target and returns the whole note.
        accept = "text/markdown" if target_type in ("heading", "block") else "application/json"
        return self.request("GET", url_path, headers=hdrs or None, accept=accept, _preencoded=True)

    # ------------------------------------------------------------------
    # Typed write methods
    # ------------------------------------------------------------------

    def write_file(self, path: str, content: str) -> None:
        """PUT /vault/{path} with text/markdown body."""
        self.request("PUT", f"/vault/{path}", body=content, content_type="text/markdown")

    def append_file(self, path: str, content: str) -> None:
        """POST /vault/{path} with text/markdown body."""
        self.request("POST", f"/vault/{path}", body=content, content_type="text/markdown")

    def move_file(self, path: str, destination: str, allow_overwrite: bool = False) -> None:
        """MOVE /vault/{path} with Destination header.

        Whether Obsidian also updates links itself isn't relied on: `links.rewrite_links` does it.

        Headers: Destination: {destination}, optionally Allow-Overwrite: true
        """
        hdrs: dict[str, str] = {"Destination": destination}
        if allow_overwrite:
            hdrs["Allow-Overwrite"] = "true"
        self.request("MOVE", f"/vault/{path}", headers=hdrs)

    def delete_file(self, path: str, permanent: bool = False) -> None:
        """DELETE /vault/{path}. permanent=True skips trash."""
        hdrs: dict[str, str] = {}
        if permanent:
            hdrs["Permanent"] = "true"
        self.request("DELETE", f"/vault/{path}", headers=hdrs or None)

    def list_folder(self, folder: str = "") -> list[str]:
        """GET /vault/{folder}/ — returns list of filenames (dirs end with /)."""
        # The server rejects "/vault//", so the vault root has no folder segment.
        result = self.request("GET", f"/vault/{folder}/" if folder else "/vault/")
        if isinstance(result, dict):
            return result.get("files", [])
        return []

    # ------------------------------------------------------------------
    # Typed PATCH methods (JSON instruction body)
    # ------------------------------------------------------------------

    def patch_frontmatter(
        self,
        path: str,
        key: str,
        value,
        *,
        operation: str = "replace",
        create_if_missing: bool = True,
    ) -> None:
        """PATCH a frontmatter field using a JSON instruction body.

        Body: {"targetType":"frontmatter","target":"<key>","operation":"<op>",
               "value":<value>,"createTargetIfMissing":<bool>}
        Content-Type: application/json
        """
        self.request(
            "PATCH",
            f"/vault/{path}",
            body={
                "targetType": "frontmatter",
                "target": key,
                "operation": operation,
                "value": value,
                "createTargetIfMissing": create_if_missing,
            },
        )

    def patch_instruction(self, path: str, instruction: dict) -> None:
        """PATCH with a full instruction dict body.

        For cmd_patch passthrough where all fields are user-specified.
        Content-Type: application/json
        """
        self.request("PATCH", f"/vault/{path}", body=instruction)


# ---------------------------------------------------------------------------
# Factory helper
# ---------------------------------------------------------------------------


def validate_url(api_url: str) -> tuple[str, str, int]:
    """Return ``(scheme, host, port)`` for *api_url*, or raise ``ObsidianError(1, ...)``.

    Rejects malformed URLs, non-http(s) schemes, and plain HTTP to a non-loopback host
    (the API key would cross the network in clear text).
    """
    if "://" not in api_url:
        raise ObsidianError(1, f"Invalid URL {api_url!r}: it must start with http:// or https://")
    try:
        scheme, host, port = split_url(api_url)
    except ValueError as e:
        raise ObsidianError(1, f"Invalid URL {api_url!r}: {e}") from None
    if scheme not in ("http", "https"):
        raise ObsidianError(1, f"Unsupported URL scheme: {scheme}")
    if scheme == "http" and host not in LOOPBACK_HOSTS:
        raise ObsidianError(1, "Refusing to send the API key over plain HTTP to a non-local host.")
    return scheme, host, port


def make_client(args, cfg: dict) -> ObsidianClient:
    """Build an :class:`ObsidianClient` from parsed args + settings.

    Raises :class:`auth.AuthError` when no API key is configured and
    :class:`ObsidianError` when the URL is not safe to send the key to.
    """
    api_url = get_api_url(cfg, getattr(args, "api_url", None))
    scheme, host, port = validate_url(api_url)
    api_key, _source = auth.require_key()
    fingerprint = ensure_pin(host, port, cfg) if scheme == "https" else None
    return ObsidianClient(api_url, api_key, fingerprint)
