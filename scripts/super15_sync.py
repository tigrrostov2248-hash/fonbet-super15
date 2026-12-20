#!/usr/bin/env python3
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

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

def get_soup(session, url):
    response = session.get(url, timeout=35)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or response.encoding
    return BeautifulSoup(response.text, "html.parser")

def archive_draws(session):
    soup = get_soup(session, ARCHIVE)
    found = {}
    for link in soup.select('a[href*="tiraj.php?id="]'):
        href = link.get("href", "")
        m = re.search(r"[?&]id=(\d+)", href)
        if not m:
            continue
        row = link.find_parent("tr")
        if not row:
            continue
        cells = row.find_all(["td", "th"], recursive=False)
        if len(cells) < 2:
            continue
        draw_id = int(m.group(1))
        draw_number = re.search(r"\d+", clean(link))
        if not draw_number:
            continue
        values = [clean(c) for c in cells]
        found[draw_id] = {
            "id": draw_id,
            "number": int(draw_number.group(0)),
            "date": parse_date(values[1]),
            "archiveRow": values,
            "url": urljoin(BASE, href),
        }
    if not found:
        raise RuntimeError("В архиве не найдены ссылки на страницы тиражей.")
    return sorted(found.values(), key=lambda d: (d["date"] or "", d["number"]))

def parse_detail(session, draw):
    soup = get_soup(session, draw["url"])
    title = clean(soup.find("h1")) if soup.find("h1") else ""
    rows = []
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) < 11:
            continue
        order_text = clean(cells[0])
        if not re.fullmatch(r"\d{1,2}", order_text):
            continue
        match_text = clean(cells[3])
        # Team names are separated by an em dash on the public detail page.
        parts = re.split(r"\s+[—–-]\s+", match_text, maxsplit=1)
        if len(parts) != 2:
            continue
        score, result = parse_score(clean(cells[4]))
        rows.append({
            "order": int(order_text),
            "time": clean(cells[1]),
            "championship": clean(cells[2]),
            "name": match_text,
            "home": parts[0].strip(),
            "away": parts[1].strip(),
            "score": score,
            "result": result,
            "bookmaker": [number(clean(c)) for c in cells[5:8]],
            "pool": [number(clean(c)) for c in cells[8:11]],
        })
    rows.sort(key=lambda x: x["order"])
    if len(rows) != 15:
        raise RuntimeError(
            f"Тираж №{draw['number']} (ID {draw['id']}): ожидалось 15 матчей, найдено {len(rows)}; HTML-строк {len(soup.find_all('tr'))}; ячеек {len(soup.find_all(['td', 'th']))}; таблиц {len(soup.find_all('table'))}; title={title!r}."
        )
    for match in rows:
        if not match["home"] or not match["away"]:
            raise RuntimeError(f'Тираж №{draw["number"]}: не удалось разобрать название матча.')
        if len(match["bookmaker"]) != 3 or len(match["pool"]) != 3:
            raise RuntimeError(f'Тираж №{draw["number"]}: некорректная структура котировок.')
    return {
        **draw,
        "title": title,
        "status": "completed" if all(m["result"] for m in rows) else "partial",
        "matches": rows,
    }

def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    draws = archive_draws(session)
    print(f"В архиве обнаружено тиражей: {len(draws)}", flush=True)
    parsed = []
    for index, draw in enumerate(draws, 1):
        parsed.append(parse_detail(session, draw))
        if index % 5 == 0 or index == len(draws):
            print(f"Загружено {index}/{len(draws)}", flush=True)
        time.sleep(0.25)
    payload = {
        "source": "Super15",
        "sourceUrl": ARCHIVE,
        "updatedAt": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "archiveCount": len(draws),
        "parsedCount": len(parsed),
        "draws": parsed,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Готово: {OUT}, тиражей {len(parsed)}, матчей {sum(len(d['matches']) for d in parsed)}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise
