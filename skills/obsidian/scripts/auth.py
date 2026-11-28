"""Credential storage for the Obsidian skill. Stdlib only.

The API key is looked up in this order, first match wins:

1. A ``.env`` file in the config folder
2. The OS keychain (macOS ``security``, Linux ``secret-tool``, Windows
   Credential Manager)
3. The ``OBSIDIAN_API_KEY`` environment variable

The config folder lives outside the skill folder, so reinstalling or updating
the skill never touches it and the key can't be committed by accident. The key
is never accepted as a command-line argument and never printed.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SERVICE = "obsidian-skill"
ACCOUNT = "api-key"
ENV_VAR = "OBSIDIAN_API_KEY"
CONFIG_DIR_ENV = "OBSIDIAN_CONFIG_DIR"
ENV_FILE = ".env"

GET_KEY_HINT = "Obsidian → Settings → Community plugins → Local REST API → API Key"


class AuthError(Exception):
    """A credential problem the user has to fix. Carries a stable error code.

    obsidian._fail_auth prints {"error": code, "message": message, "fix": fix} as
    JSON on stderr and exits 4. Treat ``code`` as part of the public surface.
    """

    def __init__(self, code: str, message: str, fix: list[str] | None = None) -> None:
        self.code = code
        self.message = message
        self.fix = fix or []
        super().__init__(message)


def no_key_error() -> AuthError:
    script = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path("obsidian.py")
    return AuthError(
        "no_api_key",
        "No Obsidian API key is configured.",
        [
            f"Copy the key from {GET_KEY_HINT}.",
            f"Run this yourself so the key stays out of the chat: python3 {script} auth set",
            "Alternatives: store it in the OS keychain with `auth set --keychain`, "
            f"or export {ENV_VAR}.",
        ],
    )


# ---------------------------------------------------------------------------
# Config folder
# ---------------------------------------------------------------------------


def config_dir() -> Path:
    """Folder that holds credentials and settings, outside the skill folder."""
    override = os.environ.get(CONFIG_DIR_ENV)
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "obsidian-skill"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "obsidian-skill"


def ensure_config_dir() -> Path:
    """Create the config folder. Lock it to the owner unless it is an existing OBSIDIAN_CONFIG_DIR.

    An override can point at a folder the user shares or owns for other reasons, so it keeps its mode.
    """
    d = config_dir()
    existed = d.is_dir()
    d.mkdir(parents=True, exist_ok=True)
    if os.name != "nt" and not (existed and os.environ.get(CONFIG_DIR_ENV)):
        os.chmod(d, 0o700)
    return d


# ---------------------------------------------------------------------------
# Credentials file
# ---------------------------------------------------------------------------


def _check_permissions(path: Path) -> None:
    if os.name == "nt":
        return
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise AuthError(
            "insecure_permissions",
            f"{path} is readable by other users (mode {oct(mode)}).",
            [f"Run: chmod 600 {path}"],
        )


def _parse_key(text: str) -> str | None:
    """Read ``OBSIDIAN_API_KEY=...`` (or a bare single-token line) from *text*."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, value = line.partition("=")
        if sep:
            if name.strip() != ENV_VAR:
                continue
            value = value.strip()
        else:
            value = line
        value = value.strip().strip('"').strip("'")
        if value and not any(c.isspace() for c in value):
            return value
    return None


def write_private(path: Path, text: str) -> None:
    """Write *text* to *path* with mode 0600 by writing a temp file and swapping it in.

    An interrupted write leaves the old file whole instead of truncated. A symlink at *path*
    stays a link and the write lands on its target.
    """
    path = Path(os.path.realpath(path))
    # mkstemp creates the file exclusively (never follows a planted link or reuses a leftover) with
    # mode 0600 and an unpredictable name.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _read_env(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise AuthError(
            "unreadable_env",
            f"Can't read {path} as UTF-8 text.",
            [f"Re-save {path} as UTF-8, or run `auth set` to rewrite it."],
        ) from None


def _file_key() -> tuple[str, str] | None:
    path = config_dir() / ENV_FILE
    if not path.is_file():
        return None
    _check_permissions(path)
    key = _parse_key(_read_env(path))
    return (key, f"file:{path}") if key else None


def _is_key_line(line: str) -> bool:
    stripped = line.strip()
    if stripped.startswith("export "):
        stripped = stripped[len("export "):].strip()
    return stripped.partition("=")[0].strip() == ENV_VAR


def file_has_key() -> bool:
    """True when the ``.env`` file holds a key (which then outranks the keychain)."""
    path = config_dir() / ENV_FILE
    return path.is_file() and _parse_key(_read_env(path)) is not None


def _write_file(key: str) -> Path:
    """Set OBSIDIAN_API_KEY in ``.env``, keeping any other lines that are already there."""
    d = ensure_config_dir()
    path = d / ENV_FILE
    lines = _read_env(path).splitlines() if path.is_file() else []
    lines = [ln for ln in lines if not _is_key_line(ln)]
    lines.append(f"{ENV_VAR}={key}")
    write_private(path, "\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------------------
# OS keychain
# ---------------------------------------------------------------------------


def _backend() -> str | None:
    if sys.platform == "darwin" and shutil.which("security"):
        return "macos"
    if sys.platform.startswith("linux") and shutil.which("secret-tool"):
        return "linux"
    if os.name == "nt":
        return "windows"
    return None


def keychain_available() -> bool:
    return _backend() is not None


def _run(cmd: list[str], *, stdin: str | None = None, timeout: float = 10) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, input=stdin, capture_output=True, text=True, timeout=timeout, check=False
    )


# Seconds a keychain lookup may take before it counts as "no key". macOS gets longer so a person
# can answer the access prompt the first time; Linux gets the same because a locked login keyring
# asks to be unlocked, and a timeout reads as "no key".
LOOKUP_TIMEOUT = {"macos": 10, "linux": 10}
DEFAULT_LOOKUP_TIMEOUT = 5
_lookup_cache: list[str | None] = []  # one entry once looked up: the answer for this process


def keychain_get() -> str | None:
    """The stored key, or None. Asked once per process, so a slow keychain costs one wait per command."""
    if not _lookup_cache:
        _lookup_cache.append(_keychain_lookup())
    return _lookup_cache[0]


def _keychain_lookup() -> str | None:
    backend = _backend()
    timeout = LOOKUP_TIMEOUT.get(backend, DEFAULT_LOOKUP_TIMEOUT)
    try:
        if backend == "macos":
            r = _run(["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                     timeout=timeout)
            return r.stdout.strip() or None if r.returncode == 0 else None
        if backend == "linux":
            r = _run(["secret-tool", "lookup", "service", SERVICE, "account", ACCOUNT],
                     timeout=timeout)
            return r.stdout.strip() or None if r.returncode == 0 else None
        if backend == "windows":
            return _win_read()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def keychain_set(key: str) -> None:
    _lookup_cache.clear()
    backend = _backend()
    if backend is None:
        raise AuthError(
            "keychain_unavailable",
            "No supported OS keychain found.",
            ["Use the .env file instead: `auth set` (without --keychain)."],
        )
    try:
        if backend == "macos":
            # `security -i` reads commands from stdin, so the key never appears in argv.
            cmd = (
                f"add-generic-password -U -s {shlex.quote(SERVICE)} "
                f"-a {shlex.quote(ACCOUNT)} -w {shlex.quote(key)}\n"
            )
            r = _run(["security", "-i"], stdin=cmd)
        elif backend == "linux":
            r = _run(
                ["secret-tool", "store", "--label=Obsidian skill API key",
                 "service", SERVICE, "account", ACCOUNT],
                stdin=key,
            )
        else:
            _win_write(key)
            return
    except subprocess.TimeoutExpired:
        raise AuthError(
            "keychain_failed",
            "The OS keychain did not answer in time.",
            ["Unlock it or answer its prompt and try again, or use the .env file: `auth set` (without --keychain)."],
        ) from None
    except (OSError, subprocess.SubprocessError) as e:
        raise AuthError(
            "keychain_failed",
            f"Can't run the OS keychain tool: {redact(str(e), key)}",
            ["Use the .env file instead: `auth set` (without --keychain)."],
        ) from None
    if r.returncode != 0:
        raise AuthError("keychain_failed", "The OS keychain rejected the key.", [redact(r.stderr.strip(), key)[:200]])


def keychain_delete() -> bool:
    _lookup_cache.clear()
    backend = _backend()
    try:
        if backend == "macos":
            return _run(["security", "delete-generic-password", "-s", SERVICE, "-a", ACCOUNT]).returncode == 0
        if backend == "linux":
            return _run(["secret-tool", "clear", "service", SERVICE, "account", ACCOUNT]).returncode == 0
        if backend == "windows":
            return _win_delete()
    except (OSError, subprocess.SubprocessError):
        return False
    return False


# -- Windows Credential Manager (ctypes, no extra tools needed) --------------


def _win_target() -> str:
    return f"{SERVICE}:{ACCOUNT}"


def _credential_type():  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    return CREDENTIAL


def _win_read() -> str | None:  # pragma: no cover - Windows only
    import ctypes

    CREDENTIAL = _credential_type()

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    ptr = ctypes.POINTER(CREDENTIAL)()
    if not adv.CredReadW(_win_target(), 1, 0, ctypes.byref(ptr)):
        return None
    try:
        blob = ctypes.string_at(ptr.contents.CredentialBlob, ptr.contents.CredentialBlobSize)
        return blob.decode("utf-16-le") or None
    finally:
        adv.CredFree(ptr)


def _win_write(key: str) -> None:  # pragma: no cover - Windows only
    import ctypes

    CREDENTIAL = _credential_type()

    blob = key.encode("utf-16-le")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    cred = CREDENTIAL()
    cred.Type = 1  # CRED_TYPE_GENERIC
    cred.TargetName = _win_target()
    cred.UserName = ACCOUNT
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
    cred.Persist = 2  # CRED_PERSIST_LOCAL_MACHINE
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    if not adv.CredWriteW(ctypes.byref(cred), 0):
        raise AuthError("keychain_failed", "Windows Credential Manager rejected the key.")


def _win_delete() -> bool:  # pragma: no cover - Windows only
    import ctypes

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    return bool(adv.CredDeleteW(_win_target(), 1, 0))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def resolve_key() -> tuple[str, str] | None:
    """Return ``(key, source)`` for the first credential found, or None."""
    found = _file_key()
    if found:
        return found
    key = keychain_get()
    if key:
        return key, "keychain"
    key = os.environ.get(ENV_VAR, "").strip()
    if key:
        return key, f"env:{ENV_VAR}"
    return None


def require_key() -> tuple[str, str]:
    found = resolve_key()
    if not found:
        raise no_key_error()
    return found


def validate_key(key: str) -> str:
    key = key.strip()
    if not key or any(c.isspace() for c in key):
        raise AuthError("invalid_key", "The key is empty or contains whitespace.", [f"Copy it again from {GET_KEY_HINT}."])
    return key


def set_key(key: str, *, keychain: bool = False) -> str:
    """Store *key*. Returns a description of where it went."""
    key = validate_key(key)
    if keychain:
        keychain_set(key)
        return "keychain"
    return f"file:{_write_file(key)}"


def clear_key() -> list[str]:
    """Remove the stored key. Returns what was removed."""
    removed: list[str] = []
    path = config_dir() / ENV_FILE
    if path.is_file():
        lines = _read_env(path).splitlines()
        kept = [ln for ln in lines if not _is_key_line(ln)]
        if len(kept) != len(lines):
            if any(ln.strip() for ln in kept):
                write_private(path, "\n".join(kept) + "\n")
            else:
                path.unlink()
            removed.append(f"file:{path}")
    if keychain_delete():
        removed.append("keychain")
    return removed


def mask(key: str) -> str:
    return f"…{key[-4:]}" if len(key) > 8 else "…"


def redact(text: str, key: str | None) -> str:
    """Remove *key* from text destined for output."""
    if key:
        text = text.replace(key, "[redacted]")
    return text


def status() -> dict:
    """Describe where the key comes from without revealing it."""
    try:
        found = resolve_key()
    except AuthError as e:
        return {"configured": False, "error": e.code, "message": e.message, "fix": e.fix}
    if not found:
        return {"configured": False, "error": "no_api_key", "keychain_available": keychain_available()}
    key, source = found
    return {"configured": True, "source": source, "key": mask(key), "keychain_available": keychain_available()}
