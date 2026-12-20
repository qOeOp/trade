"""The built page of ide/web, which `ide.py serve` serves.

The page is index.html and the hashed files under assets/ it names; it reads its view from the service. It is
rebuilt with npm whenever the web sources differ from the ones it was built from, so the service never shows a
stale page.
"""
from __future__ import annotations

import gzip
import hashlib
import shutil
import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
PAGE = WEB / "dist" / "index.html"
BUILT_FROM = "source.sha256"  # beside the page: the digest of the sources it was built from
INSTALLED_FROM = ".research-graph-lock.sha256"  # in node_modules: the digest of the lockfile installed
GZIP_FROM = 1024  # below this a file gains little from compressing
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
         ".png": "image/png", ".woff2": "font/woff2", ".otf": "font/otf"}


def digest(paths: list[Path]) -> str:
    """One digest over the files' paths (relative to web/) and contents."""
    sha = hashlib.sha256()
    for path in sorted(paths):
        sha.update(str(path.relative_to(WEB)).encode() + b"\0" + path.read_bytes() + b"\0")
    return sha.hexdigest()


def sources() -> list[Path]:
    """Every file the page is built from: src/, the fonts and the top-level configuration (no dotfiles). scripts/ (the
    web tests and the rules check) is left out: the build runs it, but the page does not change with it."""
    return [p for p in WEB.rglob("*") if p.is_file() and not p.name.startswith(".")
            and p.relative_to(WEB).parts[0] not in ("node_modules", "dist", "scripts")]


def stamped(stamp: Path, value: str) -> bool:
    return stamp.exists() and stamp.read_text().strip() == value


def built_page() -> str:
    """The built page, (re)building it first when it is missing or older than the sources."""
    source = digest(sources())
    if not (PAGE.exists() and stamped(PAGE.parent / BUILT_FROM, source)):
        npm = shutil.which("npm")
        if npm is None:
            raise RuntimeError(f"{PAGE} is missing or stale and npm is not on PATH; put npm on PATH and start serve "
                               f"again: it installs and builds {WEB} and stamps the build it serves")
        lock = digest([WEB / "package-lock.json"])
        installed = WEB / "node_modules" / INSTALLED_FROM
        if not stamped(installed, lock):
            subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=WEB, check=True, stdout=subprocess.DEVNULL)
            installed.write_text(lock + "\n")
        subprocess.run([npm, "run", "build"], cwd=WEB, check=True, stdout=subprocess.DEVNULL)
        (PAGE.parent / BUILT_FROM).write_text(source + "\n")
    return PAGE.read_text()



def built_assets() -> dict[str, tuple[str, bytes, bytes | None]]:
    """Each file under the built page's assets/, read after built_page() builds them, by the path it is served at:
    its type, its bytes and, from GZIP_FROM bytes on, those bytes gzipped once."""
    folder = PAGE.parent / "assets"
    files = sorted(path for path in folder.iterdir() if path.is_file()) if folder.is_dir() else []
    return {f"/assets/{path.name}": (TYPES.get(path.suffix, "application/octet-stream"), body := path.read_bytes(),
                                     gzip.compress(body, 6, mtime=0) if len(body) >= GZIP_FROM else None)
            for path in files}
