"""Measurement files (3GPP TS 32.435 XML, optionally gzip) picked up from an SFTP directory.

Many network management systems deliver performance files by exporting them to a file server instead of listing
them through the TS 28.532 file data reporting MnS (for example the "3GPP XML format PM northbound interfaces" of
established NMS products, and MiniSMO's "send PM files to an SFTP server"). This reader takes those files.

Read only: the connector lists the directory and reads files. It never writes, renames or deletes on the server.
The server's host key must be given as its SHA-256 fingerprint (OpenSSH form "SHA256:<base64>"); a server that
presents another key is refused. Credentials: a password file or a private key file (both mounted from secrets).
"""
from __future__ import annotations

import fnmatch
import gzip
import io
import posixpath
import time
import warnings
from dataclasses import dataclass
from typing import Optional

INTERFACE = "sftp-pm-files"


class HostKeyMismatch(Exception):
    pass


@dataclass
class RemoteFile:
    name: str
    path: str
    size: int
    mtime: float

    @property
    def key(self) -> str:
        return f"sftp:{self.path}:{int(self.mtime)}:{self.size}"


def _asyncssh():
    """asyncssh, imported only when SFTP pick-up is configured (its DSA support warns at import)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            from cryptography.utils import CryptographyDeprecationWarning
            warnings.simplefilter("ignore", CryptographyDeprecationWarning)
        except ImportError:  # pragma: no cover
            pass
        import asyncssh
    return asyncssh


def _fingerprint_ok(key, expected: str) -> bool:
    return key.get_fingerprint("sha256") == expected.strip()


class SftpFiles:
    def __init__(self, cfg, max_file_bytes: int, lookback_s: int, connect=None):
        self.cfg = cfg
        self.max_bytes = max_file_bytes
        self.lookback_s = lookback_s
        self._connect = connect                               # replaceable in tests

    async def _open(self):
        asyncssh = _asyncssh()
        c = self.cfg
        expected = c.host_key_sha256

        class _Client(asyncssh.SSHClient):
            def validate_host_public_key(self, host, addr, port, key):          # noqa: N802 - asyncssh API
                if not _fingerprint_ok(key, expected):
                    raise HostKeyMismatch(f"host key {key.get_fingerprint('sha256')} is not the configured "
                                          f"pm_files.sftp.host_key_sha256")
                return True

        # An empty trusted-key list (not None, which would switch checking off) makes asyncssh ask
        # validate_host_public_key for every host key: only the configured fingerprint is accepted.
        kw = {"port": c.port, "username": c.username, "known_hosts": ([], [], []), "server_host_key_algs": "default",
              "client_factory": _Client, "connect_timeout": 15, "agent_path": None}
        if c.private_key_file:
            kw["client_keys"] = [str(c.private_key_file)]
        else:
            kw["client_keys"] = None
        if c.password_file:
            kw["password"] = c.password_file.read_text(encoding="utf-8").strip()
        conn = await (self._connect or asyncssh.connect)(c.host, **kw)
        return conn

    async def list_and_fetch(self, seen: set[str]):
        """Yield (RemoteFile, bytes or Exception) for new files in the directory within the look-back window."""
        asyncssh = _asyncssh()
        conn = await self._open()
        try:
            async with conn.start_sftp_client() as sftp:
                cutoff = time.time() - self.lookback_s
                entries = await sftp.readdir(self.cfg.directory)
                files = []
                for e in entries:
                    a = e.attrs
                    name = e.filename if isinstance(e.filename, str) else e.filename.decode("utf-8", "replace")
                    if name.startswith(".") or a.type not in (asyncssh.FILEXFER_TYPE_REGULAR, None):
                        continue
                    if not any(fnmatch.fnmatch(name, p) for p in self.cfg.patterns):
                        continue
                    mtime = float(a.mtime or 0)
                    if mtime < cutoff:
                        continue
                    rf = RemoteFile(name, posixpath.join(self.cfg.directory, name), int(a.size or 0), mtime)
                    if rf.key not in seen:
                        files.append(rf)
                for rf in sorted(files, key=lambda f: (f.mtime, f.name)):
                    try:
                        yield rf, await self._read(sftp, rf)
                    except Exception as e:  # noqa: BLE001 - reported per file
                        yield rf, e
        finally:
            conn.close()

    async def _read(self, sftp, rf: RemoteFile) -> bytes:
        if rf.size > self.max_bytes:
            raise ValueError(f"file larger than pm_files.max_file_bytes ({rf.size} bytes)")
        async with sftp.open(rf.path, "rb") as f:
            data = await f.read(self.max_bytes + 1)
        if len(data) > self.max_bytes:
            raise ValueError("file larger than pm_files.max_file_bytes")
        if data[:2] == b"\x1f\x8b":                                        # gzip
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as g:
                out = g.read(self.max_bytes + 1)
            if len(out) > self.max_bytes:
                raise ValueError("decompressed file larger than pm_files.max_file_bytes")
            return out
        return data


def check(cfg) -> Optional[str]:
    """A configuration problem, or None."""
    fp = (cfg.host_key_sha256 or "").strip()
    if not fp.startswith("SHA256:") or len(fp) < 20:
        return "pm_files.sftp.host_key_sha256 must be the server's host key fingerprint, SHA256:<base64>"
    return None
