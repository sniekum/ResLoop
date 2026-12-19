"""Shared assets for the viewer, offline snapshots and rendered review."""
import base64
import os
import re
from pathlib import Path

from .config import BASE_DIR

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".svg": "image/svg+xml"}  # what /api/file serves from a project
FILE_MAX = 20_000_000


def project_image(repo: Path, rel: str) -> Path:
    """An image inside a project, for the page to show (never outside it, never in .git)."""
    root = repo.resolve()
    f = (root / rel).resolve()  # follows links, so a link can't lead outside the project
    if (not str(f).startswith(str(root) + os.sep) or ".git" in f.relative_to(root).parts or not f.is_file()
            or f.suffix.lower() not in IMAGE_TYPES or f.stat().st_size > FILE_MAX):
        raise FileNotFoundError(rel)
    return f


def inline_katex_css() -> str:
    """KaTeX's style sheet with its fonts inlined (the woff2 ones, which every browser it runs in reads)."""
    d = BASE_DIR / "vendor" / "katex"

    def font(m):
        b = (d / "fonts" / f"{m.group(1)}.woff2").read_bytes()
        return f'url(data:font/woff2;base64,{base64.b64encode(b).decode()}) format("woff2")'
    return re.sub(r'url\(fonts/([\w-]+)\.woff2\) format\("woff2"\)(?:,url\(fonts/[\w-]+\.woff\) format\("woff"\))?'
                  r'(?:,url\(fonts/[\w-]+\.ttf\) format\("truetype"\))?', font, (d / "katex.min.css").read_text())
