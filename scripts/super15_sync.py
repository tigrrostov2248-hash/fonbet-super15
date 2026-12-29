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

BASE = "https://1x2.su/super15/"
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

def looks_like_live_page(body):
    """Reject proxy shells while allowing full tables without labels for pockets.php fallback."""
    soup = BeautifulSoup(str(body), "html.parser")
    html_rows = len(soup.find_all("tr"))
    markdown_rows = len(re.findall(r"^\|\s*(?:[1-9]|1[0-5])\s*\|", str(body), re.M))
    # The draw label may be stripped by a relay; a full 15-row table is
    # still valid because current_draws() has an independent pockets.php fallback.
    return max(html_rows, markdown_rows) >= 15

def get_page(session, url, proxies_only=False, require_draw_links=False, require_live_draws=False):
    # Add a unique nonce to the origin URL before wrapping it in public relays.
    # This prevents an intermediary from returning an old cached archive page.
    fresh_url = url + ("&" if "?" in url else "?") + "_totolab_cache=" + str(time.time_ns())
    plain = fresh_url.replace("https://", "").replace("http://", "")
    candidates = []
    if not proxies_only:
        candidates.append(fresh_url)
    candidates += [
        "https://api.allorigins.win/raw?url=" + quote(fresh_url, safe=""),
        "https://corsproxy.io/?url=" + quote(fresh_url, safe=""),
        "https://api.codetabs.com/v1/proxy?quest=" + quote(fresh_url, safe=""),
        "https://r.jina.ai/http://" + plain,
    ]
    errors = []
    for candidate in candidates:
        try:
            response = session.get(candidate, headers={"Cache-Control": "no-cache, no-store, max-age=0", "Pragma": "no-cache"}, timeout=(5, 12))
            response.raise_for_status()
            response.encoding = response.apparent_encoding or response.encoding
            body = response.text
            has_rows = len(BeautifulSoup(body, "html.parser").find_all("tr")) > 0
            has_archive_links = bool(re.search(r"tiraj\.php.{0,160}(?:[?&]|%3[fF])id(?:=|%3[dD])\d+", body, re.I))
            if "r.jina.ai" not in candidate and not has_rows and not has_archive_links:
                errors.append(candidate.split("/")[2] + ": no table rows or archive links")
                continue
            if require_draw_links and not has_archive_links:
                errors.append(candidate.split("/")[2] + ": no recognizable draw links")
                continue
            if require_live_draws and not looks_like_live_page(body):
                errors.append(candidate.split("/")[2] + ": incomplete live page (fewer than 15 match rows)")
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
    archive_pages = [body]
    first_soup = BeautifulSoup(body, "html.parser")
    # Follow explicit pagination links to retrieve the complete history.
    page_urls = []
    for link in first_soup.select("a[href]"):
        href = link.get("href", "").replace("&amp;", "&")
        if "tiraj.php" in href and re.search(r"(?:[?&])p=\d+", href):
            page_url = urljoin(BASE, href)
            if page_url != ARCHIVE and page_url not in page_urls:
                page_urls.append(page_url)
    # The mirror currently exposes pagination pages through query parameters
    # but may omit pagination anchors from HTML returned to automation.
    # Probe the known archive pages explicitly as a fallback; duplicate draw IDs
    # are safely de-duplicated by the found map below.
    if not page_urls:
        page_urls = [urljoin(BASE, "tiraj.php?p=1"), urljoin(BASE, "tiraj.php?p=2")]
    for page_url in page_urls:
        page_body, _ = get_page(session, page_url, require_draw_links=True)
        archive_pages.append(page_body)
    soup = first_soup

    # HTML anchors can be outside table rows; use nearby text when no row exists.
    for page_body in archive_pages:
        page_soup = BeautifulSoup(page_body, "html.parser")
        for link in page_soup.select("a[href]"):
            href = link.get("href", "")
            if "tiraj.php" not in href:
                continue
            decoded_href = href.replace("&amp;", "&")
            m = re.search(r"(?:[?&]id=|%3[fF]id%3[dD])(\d+)", decoded_href, re.I)
            draw_number = re.search(r"\d+", clean(link))
            if not m or not draw_number:
                continue
            row = link.find_parent("tr")
            cells = [clean(cell) for cell in row.find_all(["td", "th"])] if row else []
            context = " ".join(cells) if cells else clean(link.parent)
            draw_id = int(m.group(1))
            found[draw_id] = {
                "id": draw_id,
                "number": int(draw_number.group(0)),
                "date": parse_date(context),
                "archiveRow": cells,
                "url": urljoin(BASE, decoded_href),
            }

    # Some relays (notably text renderers) return Markdown instead of HTML.
    if not found:
        for page_body in archive_pages:
            for line in page_body.splitlines():
                for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", line):
                    label, href = m.group(1), m.group(2).replace("&amp;", "&")
                    if "tiraj.php" not in href:
                        continue
                    id_match = re.search(r"(?:[?&]id=|%3[fF]id%3[dD])(\d+)", href, re.I)
                    draw_number = re.search(r"\d+", clean_markdown(label))
                    if not id_match or not draw_number:
                        continue
                    draw_id = int(id_match.group(1))
                    found[draw_id] = {
                        "id": draw_id,
                        "number": int(draw_number.group(0)),
                        "date": parse_date(line),
                        "archiveRow": [],
                        "url": urljoin(BASE, href),
                    }

    if not found:
        sample = re.sub(r"\s+", " ", body[:900])
        raise RuntimeError(
            "В архиве не найдены ссылки на страницы тиражей. "
            f"Ответ: {len(body)} символов; HTML-ссылок: {len(soup.select('a[href]'))}; "
            f"строк таблицы: {len(soup.find_all('tr'))}; фрагмент: {sample!r}"
        )
    return sorted(found.values(), key=lambda d: (d["date"] or "", d["number"]))


def parse_detail(session, draw):
    body, via_proxy = get_page(session, draw["url"])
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



def parse_live_draw_tables(html, active_draw_number=None):
    """Parse the current and upcoming 15-match tables from the Super15 homepage."""
    soup = BeautifulSoup(html, "html.parser")
    page_text = clean(soup)
    # Homepage labels may repeat in buttons and headings. Count each
    # published draw once; do not require or fabricate a future draw.
    labels = list(re.finditer(
        r"(Текущий|Будущий)\s+тираж\s*(?:№|#|номер)?\s*(\d+)", page_text, re.I
    ))
    numbers = []
    seen_labels = set()
    for match in labels:
        item = (int(match.group(2)), match.group(1).lower())
        if item not in seen_labels:
            seen_labels.add(item)
            numbers.append(item)
    if not numbers:
        # Text relays often strip the "Текущий тираж" button but preserve the
        # page section heading "Тираж №N". Accept it only when exactly one
        # distinct draw number is present; never guess among several draws.
        generic_numbers = []
        for pattern in (r"Тираж(?:а)?\s*(?:№|#|номер)?\s*(\d+)", r"№\s*тиража\s*(\d+)"):
            generic_numbers.extend(int(value) for value in re.findall(pattern, page_text, re.I))
        unique_generic_numbers = sorted(set(generic_numbers))
        if len(unique_generic_numbers) == 1:
            numbers = [(unique_generic_numbers[0], "текущий")]
    used_external_active_number = False
    if not numbers and active_draw_number is not None:
        numbers = [(int(active_draw_number), "текущий")]
        used_external_active_number = True
    if not numbers:
        title = clean(soup.title) if soup.title else ""
        buttons = [clean(node) for node in soup.find_all(["button", "h1", "h2", "h3"]) if clean(node)]
        preview = re.sub(r"\s+", " ", page_text[:700])
        marker_context = [re.sub(r"\s+", " ", page_text[max(0, m.start()-100):m.end()+140]) for m in re.finditer(r"тираж|№\s*\d+|draw", page_text, re.I)][:12]
        tail_preview = re.sub(r"\s+", " ", page_text[-1000:])
        raise RuntimeError(
            "На главной странице Super15 не найдено обозначений тиражей. "
            f"HTML={len(html)} символов; text={len(page_text)} символов; "
            f"title={title!r}; buttons/headings={buttons[:12]!r}; "
            f"marker_context={marker_context!r}; tail_preview={tail_preview!r}; "
            f"text_preview={preview!r}; html_preview={html[:500]!r}"
        )
    candidates = []
    seen = set()

    for table in soup.find_all("table"):
        parsed = []
        for tr in table.find_all("tr"):
            values = [clean(cell) for cell in tr.find_all(["td", "th"])]
            if len(values) < 11 or not re.fullmatch(r"\d{1,2}", values[0]):
                continue
            order = int(values[0])
            if not 1 <= order <= 15:
                continue
            match_text = values[3]
            parts = re.split(r"\s+[—–-]\s+", match_text, maxsplit=1)
            if len(parts) != 2:
                continue
            score, result = parse_score(values[4])
            parsed.append({
                "order": order,
                "time": values[1],
                "championship": values[2],
                "name": match_text,
                "home": parts[0].strip(),
                "away": parts[1].strip(),
                "score": score,
                "liveScore": score,
                "result": None,
                "bookmaker": [number(v) for v in values[5:8]],
                "pool": [number(v) for v in values[8:11]],
            })
        parsed.sort(key=lambda row: row["order"])
        if len(parsed) != 15 or [row["order"] for row in parsed] != list(range(1, 16)):
            continue
        signature = tuple((row["name"], row["time"]) for row in parsed)
        if signature in seen:
            continue
        seen.add(signature)
        candidates.append(parsed)

    # Text relays such as r.jina.ai may return Markdown instead of HTML tables.
    # Parse pipe-delimited rows using the same 11-column schema.
    if len(candidates) < len(numbers):
        markdown_rows = []
        for line in str(html).splitlines():
            line = line.strip()
            if not (line.startswith("|") and line.endswith("|")):
                if markdown_rows:
                    parsed = []
                    for raw_values in markdown_rows:
                        values = [re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value.strip())
                                  for value in raw_values]
                        if len(values) < 11 or not re.fullmatch(r"\d{1,2}", values[0]):
                            continue
                        order = int(values[0])
                        if not 1 <= order <= 15:
                            continue
                        parts = re.split(r"\s+[—–-]\s+", values[3], maxsplit=1)
                        if len(parts) != 2:
                            continue
                        score, _ = parse_score(values[4])
                        parsed.append({
                            "order": order, "time": values[1], "championship": values[2],
                            "name": values[3], "home": parts[0].strip(), "away": parts[1].strip(),
                            "score": score, "liveScore": score, "result": None,
                            "bookmaker": [number(v) for v in values[5:8]],
                            "pool": [number(v) for v in values[8:11]],
                        })
                    parsed.sort(key=lambda row: row["order"])
                    if len(parsed) == 15 and [row["order"] for row in parsed] == list(range(1, 16)):
                        signature = tuple((row["name"], row["time"]) for row in parsed)
                        if signature not in seen:
                            seen.add(signature)
                            candidates.append(parsed)
                    markdown_rows = []
                continue
            values = [value.strip() for value in line.strip("|").split("|")]
            if values and all(re.fullmatch(r":?-{3,}:?", value.replace(" ", "")) for value in values):
                continue
            markdown_rows.append(values)
        if markdown_rows:
            parsed = []
            for raw_values in markdown_rows:
                values = [re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value.strip())
                          for value in raw_values]
                if len(values) < 11 or not re.fullmatch(r"\d{1,2}", values[0]):
                    continue
                order = int(values[0])
                if not 1 <= order <= 15:
                    continue
                parts = re.split(r"\s+[—–-]\s+", values[3], maxsplit=1)
                if len(parts) != 2:
                    continue
                score, _ = parse_score(values[4])
                parsed.append({
                    "order": order, "time": values[1], "championship": values[2],
                    "name": values[3], "home": parts[0].strip(), "away": parts[1].strip(),
                    "score": score, "liveScore": score, "result": None,
                    "bookmaker": [number(v) for v in values[5:8]],
                    "pool": [number(v) for v in values[8:11]],
                })
            parsed.sort(key=lambda row: row["order"])
            if len(parsed) == 15 and [row["order"] for row in parsed] == list(range(1, 16)):
                signature = tuple((row["name"], row["time"]) for row in parsed)
                if signature not in seen:
                    seen.add(signature)
                    candidates.append(parsed)

    if used_external_active_number and len(candidates) != 1:
        raise RuntimeError(
            "Номер активного тиража получен с pockets.php, но на главной странице "
            f"найдено таблиц: {len(candidates)}; для безопасной привязки нужна ровно одна."
        )
    if len(candidates) < len(numbers):
        raise RuntimeError(
            f"На главной Super15 найдено полных таблиц {len(candidates)}, "
            f"ожидалось {len(numbers)} по опубликованным номерам."
        )

    today = datetime.now().date()
    result = []
    for (draw_number, label), matches in zip(numbers, candidates):
        dates = []
        for match in matches:
            date_match = re.search(r"(\d{2}\.\d{2})", match["time"])
            if not date_match:
                continue
            day, month = map(int, date_match.group(1).split("."))
            possible_dates = []
            for year in (today.year - 1, today.year, today.year + 1):
                try:
                    possible_dates.append(datetime(year, month, day).date())
                except ValueError:
                    continue
            if possible_dates:
                dates.append(min(possible_dates, key=lambda value: abs((value - today).days)))
        draw_date = min(dates).isoformat() if dates else today.isoformat()
        has_score = any(match["score"] for match in matches)
        result.append({
            "id": draw_number,
            "number": draw_number,
            "date": draw_date,
            "archiveRow": [],
            "url": BASE,
            "title": "Текущий тираж" if label == "текущий" else "Будущий тираж",
            "status": "ongoing" if has_score else "upcoming",
            "matches": matches,
        })
    return result



def summarize_archive_status(draws):
    """Count statuses from the final merged archive, not transient candidates."""
    completed = sum(1 for draw in draws if draw.get("status") == "completed")
    partial = sum(1 for draw in draws if draw.get("status") == "partial")
    live_draws = [draw for draw in draws if draw.get("status") in ("ongoing", "upcoming")]
    return {"completed": completed, "partial": partial, "live_draws": live_draws}


class StaleSourceError(RuntimeError):
    """The source returned parseable data that is behind the completed archive."""


def validate_live_freshness(archive_entries, live_entries):
    """Require the live page to contain the draw immediately after the completed archive."""
    def draw_number(item):
        if not isinstance(item, dict):
            return None
        value = item.get("number", item.get("id"))
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    archive_numbers = [number for item in archive_entries if (number := draw_number(item)) is not None]
    live_numbers = [number for item in live_entries if (number := draw_number(item)) is not None]
    if not archive_numbers:
        raise StaleSourceError("Нельзя проверить свежесть: архив не содержит номеров тиражей.")
    if not live_numbers:
        raise StaleSourceError("Нельзя проверить свежесть: главная страница не содержит текущего/будущего тиража.")
    latest_completed = max(archive_numbers)
    expected_next = latest_completed + 1
    if expected_next not in live_numbers:
        raise StaleSourceError(
            "Устаревший или неполный источник Super15: "
            f"последний номер архива №{latest_completed}, "
            f"ожидается текущий/будущий №{expected_next}, "
            f"на главной найдены {sorted(set(live_numbers))}. Архив не будет перезаписан."
        )
    return {"latest_archive": latest_completed, "expected_live": expected_next,
            "live_numbers": sorted(set(live_numbers))}


def parse_active_draw_number(html):
    """Return one explicitly published active draw number, or fail closed."""
    page_text = clean(BeautifulSoup(html, "html.parser"))
    hits = {
        int(value)
        for value in re.findall(
            r"Активный\s+тираж\s*(?:№|#)?\s*(\d+)", page_text, re.I
        )
    }
    if len(hits) != 1:
        raise RuntimeError(
            "На pockets.php ожидался ровно один однозначный номер активного тиража; "
            f"найдено: {sorted(hits)}."
        )
    return next(iter(hits))


def current_draws(session):
    # Some relays strip the current-draw label from the homepage but retain
    # its single 15-match table. In that case, use the independently published
    # active draw number from pockets.php. Never infer it from archive order.
    errors = []
    homepage_body = None
    for proxies_only in (False, True):
        try:
            body, _ = get_page(session, BASE, proxies_only=proxies_only, require_live_draws=True)
            homepage_body = body
            try:
                return parse_live_draw_tables(body)
            except Exception as parse_exc:
                errors.append(("proxy" if proxies_only else "direct") + ": " + str(parse_exc))
        except Exception as exc:
            errors.append(("proxy" if proxies_only else "direct") + ": " + str(exc))

    if homepage_body is not None:
        try:
            pockets_body, _ = get_page(
                session, urljoin(BASE, "pockets.php"), proxies_only=True
            )
            active_number = parse_active_draw_number(pockets_body)
            return parse_live_draw_tables(
                homepage_body, active_draw_number=active_number
            )
        except Exception as exc:
            errors.append("pockets.php fallback: " + str(exc))

    raise RuntimeError("Не удалось разобрать текущий и будущий тираж Super15: " + " | ".join(errors))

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
    try:
        live = current_draws(session)
        live_numbers = {int(item["number"]) for item in live}
        completed_archive = [item for item in draws if int(item["number"]) not in live_numbers]
        freshness = validate_live_freshness(completed_archive, live)
        print(
            "FRESHNESS_OK: archive_latest=#{latest_archive}; expected_live=#{expected_live}; live=#{live_numbers}".format(**freshness),
            flush=True,
        )
    except StaleSourceError:
        # Parseable but stale source data must never overwrite the validated archive.
        raise
    except Exception as exc:
        live = []
        live_sync_warning = str(exc)
        print(f"Предупреждение: главная Super15 временно недоступна; сохраняем предыдущие live-данные: {exc}", flush=True)
    print("Текущие/будущие тиражи с главной страницы: " + ", ".join(str(d["number"]) for d in live), flush=True)
    # Merge with the last validated local archive. The website may expose only
    # a rolling page (for example, the latest 30 draws); that is NOT a complete
    # replacement for the historical archive already stored in the repository.
    previous_draws = []
    if OUT.exists():
        try:
            previous_payload = json.loads(OUT.read_text(encoding="utf-8"))
            candidate = previous_payload.get("draws", [])
            if not isinstance(candidate, list):
                raise ValueError("Поле draws в существующем архиве не является списком.")
            for item in candidate:
                if not isinstance(item, dict) or len(item.get("matches", [])) != 15:
                    raise ValueError(
                        f"Существующий архив содержит неполный тираж ID {item.get('id') if isinstance(item, dict) else '?'}; "
                        "отказ от перезаписи."
                    )
            previous_draws = candidate
        except Exception as exc:
            raise RuntimeError(f"Не удалось подтвердить целостность предыдущего архива: {exc}") from exc

    if not live:
        live = [item for item in previous_draws if item.get("status") in ("ongoing", "upcoming")]
    previous_ids = {str(item.get("id", item.get("number", ""))) for item in previous_draws}
    parsed_ids = {str(item.get("id", item.get("number", ""))) for item in parsed}
    unrecoverable = [d for d in draws if str(d.get("id", d.get("number", ""))) not in parsed_ids and str(d.get("id", d.get("number", ""))) not in previous_ids]
    if unrecoverable:
        numbers = ", ".join(str(d.get("number")) for d in unrecoverable)
        raise RuntimeError(f"Нет ранее проверенных записей для тиражей: {numbers}. Архив не перезаписан.")
    if failures:
        print(f"Предупреждение: {len(failures)} страниц тиражей не обновились; сохранены ранее проверенные записи.", flush=True)

    merged_by_id = {}
    for item in previous_draws:
        key = str(item.get("id", item.get("number", "")))
        if key:
            merged_by_id[key] = item
    for item in live:
        key = str(item.get("id", item.get("number", "")))
        if key:
            merged_by_id[key] = item
    for item in parsed:
        key = str(item.get("id", item.get("number", "")))
        if key:
            # Replace only a matching, fully validated draw; retain all other
            # historical records unchanged.
            if len(item.get("matches", [])) != 15:
                raise RuntimeError(f"Неполный тираж {key}; отказ от перезаписи.")
            merged_by_id[key] = item

    merged = sorted(
        merged_by_id.values(),
        key=lambda d: (d.get("date") or "", int(d.get("number") or d.get("id") or 0))
    )
    if len(merged) < len(previous_draws):
        raise RuntimeError(
            f"Защитная проверка: объединённый архив ({len(merged)}) меньше предыдущего "
            f"({len(previous_draws)}). Предыдущий файл сохранён."
        )
    if any(len(d.get("matches", [])) != 15 for d in merged):
        raise RuntimeError("Объединённый архив содержит тираж не из 15 матчей. Предыдущий файл сохранён.")

    retained = max(0, len(merged) - len(parsed) - len(live))
    status_summary = summarize_archive_status(merged)
    payload = {
        "source": "Super15",
        "sourceUrl": ARCHIVE,
        "updatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "archiveCount": len(merged),
        "parsedCount": len(merged),
        "discoveredCount": len(draws),
        "completedArchiveCount": status_summary["completed"],
        "partialArchiveCount": status_summary["partial"],
        "liveDrawCount": len(status_summary["live_draws"]),
        "liveDrawNumbers": [int(d.get("number", d.get("id"))) for d in status_summary["live_draws"]],
        "liveSyncWarning": locals().get("live_sync_warning"),
        "refreshedCount": len(parsed),
        "retainedPreviousCount": retained,
        "failedCount": len(failures),
        "failures": failures,
        "draws": merged,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"Готово: {OUT}, сохранено тиражей {len(merged)}; "
        f"обновлено завершённых {len(parsed)}/{len(draws)}; текущих/будущих {len(live)}; "
        f"сохранено из прежнего архива {retained}; "
        f"матчей {sum(len(d['matches']) for d in merged)}; ошибок {len(failures)}"
    )
    if failures:
        print("Проблемные тиражи: " + ", ".join(str(x["number"]) for x in failures), flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        raise
