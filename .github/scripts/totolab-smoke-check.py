#!/usr/bin/env python3
"""Static and deployed smoke checks for the TotoLab GitHub Pages app."""
from __future__ import annotations

import argparse
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request, urlopen

REQUIRED_IDS = {
    "draw", "coupon", "analysis", "history",
    "history-analysis", "stage7-backtest", "strategy-510",
}

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.assets = []
        self.title_seen = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "title":
            self.title_seen = True
        for key in ("src", "href"):
            value = attrs.get(key)
            if value:
                self.assets.append(value)

def read_url(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "TotoLab-Stage8-HealthCheck/1.0"})
    with urlopen(request, timeout=30) as response:
        if response.status < 200 or response.status >= 300:
            raise RuntimeError(f"HTTP {response.status}: {url}")
        return response.read()

def check_markup(html: bytes, label: str):
    parser = PageParser()
    parser.feed(html.decode("utf-8", errors="replace"))
    missing = sorted(REQUIRED_IDS - parser.ids)
    if missing:
        raise RuntimeError(f"{label}: отсутствуют обязательные разделы: {', '.join(missing)}")
    return parser.assets

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--url", help="Проверить опубликованную страницу и её локальные ресурсы")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError("index.html не найден")
    assets = check_markup(index.read_bytes(), "Исходный index.html")

    missing = []
    for ref in assets:
        parsed = urlsplit(ref)
        if parsed.scheme or parsed.netloc or ref.startswith("#"):
            continue
        rel = unquote(parsed.path).lstrip("/")
        if not rel:
            continue
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            missing.append(ref)
        elif not target.is_file():
            missing.append(ref)
    if missing:
        raise RuntimeError("Отсутствуют локальные ресурсы: " + ", ".join(sorted(set(missing))))

    print(f"OK: index.html, {len(REQUIRED_IDS)} обязательных разделов, локальные ресурсы: {len(assets)} ссылок.")

    if args.url:
        base = args.url.rstrip("/") + "/"
        live_html = read_url(base)
        live_assets = check_markup(live_html, "Опубликованный index.html")
        checked = 0
        for ref in live_assets:
            parsed = urlsplit(ref)
            if parsed.scheme or parsed.netloc or ref.startswith("#"):
                continue
            if not parsed.path:
                continue
            asset_url = urljoin(base, ref)
            read_url(asset_url)
            checked += 1
        print(f"OK: GitHub Pages доступен: {base}; проверено локальных ресурсов: {checked}.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}")
        raise
