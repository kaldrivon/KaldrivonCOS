"""3GPP TS 28.532 file data reporting MnS consumer: list PM files, fetch them.

GET {MnSRoot}/fileDataReportingMnS/{version}/files?fileDataType=Performance&beginTime=..&endTime=..
→ list of FileInfo {fileLocation, fileSize, fileReadyTime, fileExpirationTime, fileCompression, fileFormat,
  fileDataType}. Each fileLocation is fetched with GET (same TLS and token) when it is on the same host as the
MnSRoot; other hosts are skipped (the connector does not follow file locations to arbitrary servers).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from ...configuration.settings import Settings
from ...security.http import GuardedClient

INTERFACE = "3gpp-file-data-reporting-mns"


class FileDataReporting:
    def __init__(self, settings: Settings, client: GuardedClient):
        self.s = settings
        self.c = client
        self.root = httpx.URL(str(settings.source.mns_root))
        self.base = settings.source.mns_base("file_data_reporting")

    async def list_files(self, since: datetime | None = None) -> list[dict]:
        now = datetime.now(timezone.utc)
        begin = since or now - timedelta(seconds=self.s.pm_files.lookback_s)
        r = await self.c.get(f"{self.base}/files", params={"fileDataType": "Performance",
                                                           "beginTime": begin.isoformat(), "endTime": now.isoformat()})
        r.raise_for_status()
        body = r.json()
        return [f for f in (body if isinstance(body, list) else []) if isinstance(f, dict) and f.get("fileLocation")]

    def same_origin(self, url: str) -> bool:
        u = httpx.URL(url)
        if u.scheme != "https":
            return False
        return (u.host, u.port) == (self.root.host, self.root.port) or u.host in self.s.pm_files.allowed_file_hosts

    def resolve(self, url: str) -> str:
        u = httpx.URL(url)
        if u.host in self.s.pm_files.rewrite_file_hosts:
            return str(u.copy_with(scheme=self.root.scheme, host=self.root.host, port=self.root.port))
        return url

    async def fetch(self, info: dict) -> bytes:
        url = self.resolve(info["fileLocation"])
        if not self.same_origin(url):
            raise PermissionError(f"file location on another host is not followed: {httpx.URL(url).host}")
        size = info.get("fileSize")
        if isinstance(size, int) and size > self.s.pm_files.max_file_bytes:
            raise ValueError(f"file larger than pm_files.max_file_bytes ({size} bytes)")
        r = await self.c.get(url, headers={"Accept": "application/xml, */*"})
        r.raise_for_status()
        if len(r.content) > self.s.pm_files.max_file_bytes:
            raise ValueError("file larger than pm_files.max_file_bytes")
        if (info.get("fileCompression") or "No").lower() not in ("no", "none", ""):
            import gzip
            import io
            with gzip.GzipFile(fileobj=io.BytesIO(r.content)) as g:      # bounded: no decompression bomb
                data = g.read(self.s.pm_files.max_file_bytes + 1)
            if len(data) > self.s.pm_files.max_file_bytes:
                raise ValueError("decompressed file larger than pm_files.max_file_bytes")
            return data
        return r.content
