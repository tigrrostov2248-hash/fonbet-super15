#!/usr/bin/env python3
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, quote

import requests
from bs4 import BeautifulSoup

BASE = "https://super15.ru/"
ARCHIVE = urljoin(BASE, "tiraj.php")
OUT = Path("super15-data.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; TotoLabArchiveBot/1.0; +https://github.com/tigrrostov2248-hash/fonbet-super15)"
}

def clean(node):
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()

def number(value):
    value = value.replace("\xa0", "").replace(" ", "").replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", value)
    return float(m.group(0)) if m else None

def parse_date(value):
    m = re.search(r"(\d{2}\.\d{2}\.\d{4})", value)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%d.%m.%Y").date().isoformat()

def parse_score(value):
    m = re.search(r"(\d+)\s*[:：-]\s*(\d+)", value)
    if not m:
        return None, None
    home, away = int(m.group(1)), int(m.group(2))
    return f"{home}:{away}", "1" if home > away else ("2" if home < away else "X")

def get_page(session, url, proxies_only=False, require_draw_links=False):
    plain = url.replace("https://", "").replace("http://", "")
    candidates = []
    if not proxies_only:
        candidates.append(url)
    candidates += [
        "https://api.allorigins.win/raw?url=" + quote(url, safe=""),
        "https://corsproxy.io/?url=" + quote(url, safe=""),
        "https://api.codetabs.com/v1/proxy?quest=" + quote(url, safe=""),
        "https://r.jina.ai/http://" + plain,
    ]
    errors = []
    for candidate in candidates:
        try:
            response = session.get(candidate, timeout=(5, 12))
            response.raise_for_status()
            response.encoding = response.apparent_encoding or response.encoding
            body = response.text
            if "r.jina.ai" not in candidate and len(BeautifulSoup(body, "html.parser").find_all("tr")) == 0:
                errors.append(candidate.split("/")[2] + ": no table rows")
                continue
            if require_draw_links and "tiraj.php?id=" not in body:
                errors.append(candidate.split("/")[2] + ": no draw links")
                continue
            return body, candidate != url
        except Exception as exc:
            errors.append(candidate.split("/")[2] + ": " + str(exc))
    raise RuntimeError("Не удалось получить страницу Super15: " + " | ".join(errors))


def clean_markdown(value):
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    return re.sub(r"\s+", " ", value).strip()


def archive_draws(session):
    body, via_proxy = get_page(session, ARCHIVE, require_draw_links=True)
    found = {}
    soup = BeautifulSoup(body, "html.parser")
    for link in soup.select('a[href*="tiraj.php?id="]'):
        href = link.get("href", "")
        m = re.search(r"[?&]id=(\d+)", href)
        row = link.find_parent("tr")
        if not m or not row:
            continue
        cells = row.find_all(["td", "th"])
        if len(cells) < 2:
            continue
        draw_id = int(m.group(1))
        draw_number = re.search(r"\d+", clean(link))
        if not draw_number:
            continue
        values = [clean(cell) for cell in cells]
        found[draw_id] = {"id": draw_id, "number": int(draw_number.group(0)),
                          "date": parse_date(values[1]), "archiveRow": values,
                          "url": urljoin(BASE, href)}
    if not found:
        for line in body.splitlines():
            m = re.search(r"\[(\d+)\]\((https?://[^)]+tiraj\.php\?id=(\d+))\)\s*\|\s*(\d{2}\.\d{2}\.\d{4})", line)
            if not m:
                continue
            found[int(m.group(3))] = {"id": int(m.group(3)), "number": int(m.group(1)),
                                     "date": parse_date(m.group(4)), "archiveRow": [],
                                     "url": m.group(2)}
    if not found:
        raise RuntimeError("В архиве не найдены ссылки на страницы тиражей.")
    return sorted(found.values(), key=lambda d: (d["date"] or "", d["number"]))


def parse_detail(session, draw):
    body, via_proxy = get_page(session, draw["url"], proxies_only=True)
    def parse_html(html):
        soup = BeautifulSoup(html, "html.parser")
        title = clean(soup.find("h1")) if soup.find("h1") else ""
        parsed = []
        for tr in soup.find_all("tr"):
            values = [clean(cell) for cell in tr.find_all(["td", "th"])]
            if len(values) < 11:
                continue
            order_match = re.search(r"\d{1,2}", values[0])
            if not order_match:
                continue
            match_text = values[3]
            parts = re.split(r"\s+[—–-]\s+", match_text, maxsplit=1)
            if len(parts) != 2:
                continue
            score, result = parse_score(values[4])
            parsed.append({"order": int(order_match.group()), "time": values[1], "championship": values[2],
                           "name": match_text, "home": parts[0].strip(), "away": parts[1].strip(),
                           "score": score, "result": result,
                           "bookmaker": [number(v) for v in values[5:8]],
                           "pool": [number(v) for v in values[8:11]]})
        return title, parsed
    title, rows = parse_html(body) if "<tr" in body.lower() else ("", [])
    if len(rows) != 15:
        body, via_proxy = get_page(session, draw["url"], proxies_only=True)
        if "<tr" in body.lower():
            title, rows = parse_html(body)
        else:
            rows = []
            for line in body.splitlines():
                if line.count("|") < 10:
                    continue
                values = [clean_markdown(v.strip()) for v in line.strip().strip("|").split("|")[:11]]
                if len(values) < 11:
                    continue
                order_match = re.search(r"\d{1,2}", values[0])
                if not order_match:
                    continue
                match_text = values[3]
                parts = re.split(r"\s+[—–-]\s+", match_text, maxsplit=1)
                if len(parts) != 2:
                    continue
                score, result = parse_score(values[4])
                rows.append({"order": int(order_match.group()), "time": values[1], "championship": values[2],
                             "name": match_text, "home": parts[0].strip(), "away": parts[1].strip(),
                             "score": score, "result": result,
                             "bookmaker": [number(v) for v in values[5:8]],
                             "pool": [number(v) for v in values[8:11]]})
    rows.sort(key=lambda x: x["order"])
    if len(rows) != 15:
        raise RuntimeError(f"Тираж №{draw['number']} (ID {draw['id']}): найдено {len(rows)} матчей; источник {'proxy' if via_proxy else 'direct'}; title={title!r}.")
    for match in rows:
        if not match["home"] or not match["away"]:
            raise RuntimeError(f'Тираж №{draw["number"]}: не удалось разобрать название матча.')
        if any(v is None for v in match["bookmaker"] + match["pool"]):
            raise RuntimeError(f'Тираж №{draw["number"]}: в котировках есть пропуски.')
    return {**draw, "title": title, "status": "completed" if all(m["result"] for m in rows) else "partial",
            "matches": rows}


def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    draws = archive_draws(session)
    print(f"В архиве обнаружено тиражей: {len(draws)}", flush=True)
    parsed = []
    failures = []
    def load_one(draw):
        local_session = requests.Session()
        local_session.headers.update(HEADERS)
        last_error = None
        for attempt in range(2):
            try:
                return parse_detail(local_session, draw)
            except Exception as exc:
                last_error = str(exc)
                time.sleep(1.0 * (attempt + 1))
        raise RuntimeError(last_error or "unknown error")

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(load_one, draw): draw for draw in draws}
        completed = 0
        for future in as_completed(futures):
            draw = futures[future]
            completed += 1
            try:
                parsed.append(future.result())
            except Exception as exc:
                failures.append({"id": draw["id"], "number": draw["number"], "error": str(exc)})
            if completed % 5 == 0 or completed == len(draws):
                print(f"Обработано {completed}/{len(draws)}; успешно {len(parsed)}; ошибок {len(failures)}", flush=True)
    parsed.sort(key=lambda d: (d.get("date") or "", d["number"]))
    payload = {
        "source": "Super15",
        "sourceUrl": ARCHIVE,
        "updatedAt": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "archiveCount": len(draws),
        "parsedCount": len(parsed),
        "failedCount": len(failures),
        "failures": failures,
        "draws": parsed,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Готово: {OUT}, тиражей {len(parsed)}/{len(draws)}, матчей {sum(len(d['matches']) for d in parsed)}, ошибок {len(failures)}")
    if failures:
        print("Проблемные тиражи: " + ", ".join(str(x["number"]) for x in failures), flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise
