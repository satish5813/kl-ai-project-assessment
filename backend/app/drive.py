"""Download a dataset from a Google Drive share link.

Works with files shared as "Anyone with the link", and with Google Sheets (saved as CSV). The server only ever asks
Google's own download addresses, built here from the file id; it never fetches an address the student typed.
"""
import os
import re
import tempfile
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from . import config

ALLOWED_HOSTS = ("drive.google.com", "drive.usercontent.google.com", "docs.google.com")
ALLOWED_SUFFIX = ".googleusercontent.com"
ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")


class DriveError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def parse(link: str) -> dict:
    """Work out what the link points at. Returns {kind: file|sheet, id, gid?}."""
    text = link.strip()
    if ID.match(text):
        return {"kind": "file", "id": text}
    url = urlparse(text if "://" in text else "https://" + text)
    if url.hostname not in ALLOWED_HOSTS:
        raise DriveError("Paste a Google Drive or Google Sheets link, for example "
                         "https://drive.google.com/file/d/…/view")
    path = url.path
    if "/folders/" in path:
        raise DriveError("Folders can't be imported by link. Zip the folder in Drive and share the zip file, "
                         "or import each file.")
    if re.search(r"/(document|presentation|forms)/d/", path):
        raise DriveError("Only files and Google Sheets can be imported as data.")
    sheet = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", path)
    if sheet:
        gid = parse_qs(url.query).get("gid", [None])[0] or (re.search(r"gid=(\d+)", url.fragment) or [None, None])[1]
        return {"kind": "sheet", "id": sheet.group(1), "gid": gid if gid and gid.isdigit() else None}
    found = re.search(r"/file/d/([A-Za-z0-9_-]+)", path) or re.search(r"/d/([A-Za-z0-9_-]+)", path)
    file_id = found.group(1) if found else parse_qs(url.query).get("id", [""])[0]
    if not ID.match(file_id or ""):
        raise DriveError("That Google Drive link has no file id in it. Use Share → Copy link in Drive.")
    return {"kind": "file", "id": file_id}


def _allowed(url: httpx.URL) -> bool:
    host = url.host or ""
    return url.scheme == "https" and (host in ALLOWED_HOSTS or host.endswith(ALLOWED_SUFFIX))


def _filename(disposition: str) -> str | None:
    star = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", disposition)
    if star:
        return unquote(star.group(1).strip().strip('"'))
    plain = re.search(r'filename\s*=\s*"([^"]+)"', disposition) or re.search(r"filename\s*=\s*([^;]+)", disposition)
    return plain.group(1).strip() if plain else None


def safe_name(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._@+ ()-]", "_", name).strip(" .")
    name = re.sub(r"^[^A-Za-z0-9_.]+", "", name)[:100]
    return name or "dataset"


def client() -> httpx.Client:
    """Replaced in tests."""
    return httpx.Client(timeout=httpx.Timeout(30, read=120), follow_redirects=False)


def download(link: str, limit: int, folder: str) -> tuple[str, str, int]:
    """Download to a temporary file. Returns (temporary path, file name, size)."""
    target = parse(link)
    if target["kind"] == "sheet":
        url = f"https://docs.google.com/spreadsheets/d/{target['id']}/export?format=csv"
        if target.get("gid"):
            url += f"&gid={target['gid']}"
        fallback = "sheet.csv"
    else:
        url = f"https://drive.usercontent.google.com/download?id={target['id']}&export=download&confirm=t"
        fallback = "dataset"
    handle, temp = tempfile.mkstemp(prefix="pa-drive-", dir=folder)
    os.close(handle)
    try:
        with client() as http:
            for _ in range(6):  # follow redirects, but only to Google's own download hosts
                request = http.build_request("GET", url)
                if not _allowed(request.url):
                    raise DriveError("Google sent the download somewhere unexpected, so it was stopped.")
                response = http.send(request, stream=True)
                if response.is_redirect:
                    url = str(response.url.join(response.headers.get("location", "")))
                    response.close()
                    continue
                break
            else:
                raise DriveError("Google redirected too many times.")
            try:
                if response.status_code in (401, 403, 404) or (
                        response.status_code == 200 and "text/html" in response.headers.get("content-type", "")):
                    raise DriveError("The file could not be downloaded. In Google Drive, open Share and set "
                                     "General access to \"Anyone with the link\", then try again.")
                if response.status_code != 200:
                    raise DriveError(f"Google answered {response.status_code}. Try again in a few minutes.", 502)
                declared = int(response.headers.get("content-length") or 0)
                if declared > limit:
                    raise DriveError(f"The file is larger than {config.WORKSPACE_DATASET_MAX_MB} MB.", 413)
                size = 0
                with open(temp, "wb") as out:
                    for chunk in response.iter_bytes(1 << 20):
                        size += len(chunk)
                        if size > limit:
                            raise DriveError(f"The file is larger than {config.WORKSPACE_DATASET_MAX_MB} MB.", 413)
                        out.write(chunk)
                name = _filename(response.headers.get("content-disposition", "")) or fallback
            finally:
                response.close()
    except httpx.HTTPError as exc:
        os.unlink(temp)
        raise DriveError("Google Drive could not be reached. Try again in a few minutes.", 503) from exc
    except BaseException:
        os.unlink(temp)
        raise
    if target["kind"] == "sheet" and not name.lower().endswith(".csv"):
        name += ".csv"
    return temp, safe_name(name), size
