"""Embed local preview dependencies so each HTML opens without a server."""
import base64
import mimetypes
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app/static"
CACHE = {}


def local_path(url, parent):
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc:
        raise ValueError(f"Unexpected remote dependency: {url}")
    path = unquote(parsed.path)
    target = (ROOT / "app" / path.lstrip("/")) if path.startswith("/static/") else parent / path
    target = target.resolve()
    if not target.is_relative_to(STATIC):
        raise ValueError(f"Dependency outside static assets: {target}")
    return target


def data_url(path):
    if path not in CACHE:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        CACHE[path] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    return CACHE[path]


def inline_css(css, parent):
    def replace(match):
        url = match.group(1).strip().strip("\"'")
        if url.startswith(("data:", "#")):
            return match.group(0)
        return 'url("' + data_url(local_path(url, parent)) + '")'
    if re.search(r"@import\s", css):
        raise ValueError("CSS imports must be bundled explicitly")
    return re.sub(r"url\(([^)]+)\)", replace, css)


for filename in ("ui-concept.html", "ui-concept-guides.html"):
    path = ROOT / "docs" / filename
    html = path.read_text()
    html = re.sub(r"<base\b[^>]*>", "", html, flags=re.I)
    # Process original inline styles before adding stylesheets with embedded URLs.
    html = re.sub(r"<style>(.*?)</style>", lambda m: "<style>" + inline_css(m[1], STATIC) + "</style>", html, flags=re.S)

    def stylesheet(match):
        tag = match[0]
        if 'rel="stylesheet"' not in tag:
            return tag
        href = re.search(r'href="([^"]+)"', tag)[1]
        source = local_path(href, STATIC)
        css = source.read_text()
        if source.name == "all.min.css":
            # The site uses FA6. Its vendor file also declares absent FA4
            # compatibility fonts; exclude those unused legacy faces.
            css = re.sub(r'@font-face\s*\{[^}]+\}', lambda m: m[0] if 'Font Awesome 6 ' in m[0] else '', css)
        return "<style>" + inline_css(css, source.parent) + "</style>"

    html = re.sub(r"<link\b[^>]*>", stylesheet, html)
    html = re.sub(r'(\bsrc=")(/static/[^\"]+)(")', lambda m: m[1] + data_url(local_path(m[2], STATIC)) + m[3], html)
    html = html.replace("现有排版 · 视觉方案预览（动态内容为占位）", "离线视觉方案预览 · 保留现有排版（列表为占位）")
    if "127.0.0.1" in html or re.search(r'(?:src|href)="/static/', html):
        raise ValueError("Unbundled dependency remains")
    path.write_text(html)
    print(f"Bundled {filename}: {path.stat().st_size / 1024 / 1024:.1f} MiB")
