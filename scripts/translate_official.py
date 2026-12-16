"""Translate the official injury report and attach cached AI player decisions."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "official-injury-report.raw.json"
PUBLISHED = DATA / "official-injury-report.json"
CACHE = DATA / "official-translation-cache.json"
IMPORTANCE_CACHE = DATA / "official-player-importance-cache.json"
IMPORTANCE_WEB_BATCH_SIZE = 6
IMPORTANCE_REVIEW_VERSION = 1
IMPORTANCE_RETRY_DELAY = timedelta(hours=24)
IMPORTANCE_MAX_FAILURES = 3
TEAM_ALIASES = {"BRK": "BKN", "PHO": "PHX", "NOL": "NOP", "UTH": "UTA"}
COMMON_NAMES = {"hansen yang": "杨瀚森", "pj washington": "PJ·华盛顿", "goga bitadze": "戈加·比塔泽"}
GLOSSARY = json.loads(Path(__file__).with_name("official-glossary.json").read_text(encoding="utf-8"))
TERMS = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(x) for x in sorted(GLOSSARY, key=len, reverse=True)) + r")(?![a-z0-9])", re.I)
HAN = re.compile(r"[\u3400-\u9fff]")

def read(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

def save(path, value):
    body = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != body:
        path.write_text(body, encoding="utf-8")

def name_key(name):
    name = unicodedata.normalize("NFKD", name).casefold()
    return " ".join("".join(c for c in name if c.isascii() and (c.isalnum() or c == " ")).split())

def glossary_reason(raw):
    text = re.sub(r"^Injury\s*/\s*Illness\s*-\s*", "", raw, flags=re.I)
    translated = TERMS.sub(lambda match: GLOSSARY[match[0].lower()], text)
    translated = re.sub(r"\s*;\s*", "；", translated)
    translated = re.sub(r"([\u3400-\u9fff]) +(?=[\u3400-\u9fff])", r"\1", translated)
    return translated if HAN.search(translated) and not re.search("[a-z]", translated, re.I) else ""

def request_batch(tasks, key):
    instructions = (
        "你负责翻译 NBA 官方伤病报告。输入 JSON 数组，每项含 id、kind 和 text。"
        "name 使用中文体育媒体通用球员名，没有通用译名时音译。"
        "reason 准确翻译成简体中文，保留左右侧、部位、手术、恢复和不确定性。"
        "只返回 JSON 对象，键是原始 id，值是对应中文译文。不得省略或添加条目。"
    )
    result = request_json(tasks, key, instructions, timeout=90)
    if not isinstance(result, dict):
        return {}
    return {k: v.strip() for k,v in result.items() if isinstance(v, str) and HAN.search(v) and len(v) <= 150}


def request_json(tasks, key, instructions, *, timeout, web_search=False):
    packet = {"model": "deepseek-chat", "temperature": 0, "response_format": {"type": "json_object"},
              "messages": [{"role":"system","content": instructions},
                           {"role":"user","content": json.dumps(tasks, ensure_ascii=False)}]}
    if web_search:
        packet.update(model="deepseek-flash", tools=[{"type": "deepseek_web_search"}],
                      thinking={"type": "disabled"})
        # DeepSeek web tools support text responses. The prompt requests JSON text.
        del packet["response_format"]
    req = Request("https://api.deepseek.com/chat/completions", data=json.dumps(packet).encode(),
                  headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as response:
        reply = json.load(response)
    if "error" in reply:
        raise ValueError("DeepSeek returned an API error")
    message = reply["choices"][0]["message"]
    content = message["content"]
    if web_search:
        searches = [
            call
            for step in message.get("server_tool_calls", [])
            for call in step.get("calls", [])
            if call.get("type") == "deepseek_web_search"
            and call.get("kind") in {"search", "deep_search"}
            and call.get("status") == "completed"
        ]
        if not searches:
            raise ValueError("DeepSeek completed no web search")
        sources = {
            source["url"]
            for call in searches
            for source in call.get("sources", [])
            if isinstance(source.get("url"), str) and source["url"].startswith(("https://", "http://"))
        }
        queries = [
            name_key(query)
            for call in searches for query in call.get("action", {}).get("queries", [])
            if isinstance(query, str)
        ]
        print(f"Player importance web search: {len(searches)} completed search calls")
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content.strip(), re.I | re.S)
        if fenced:
            content = fenced[1]
        return json.loads(content), sources, queries
    return json.loads(content)


def reviewed_importance(item):
    return (
        isinstance(item, dict) and item.get("review_version") == IMPORTANCE_REVIEW_VERSION
        and item.get("web_searched") is True and "important" in item
        and (item["important"] is None or type(item["important"]) is bool)
    )


def importance_retry_state(item, now):
    if not isinstance(item, dict):
        return "ready"
    if item.get("failure_count", 0) >= IMPORTANCE_MAX_FAILURES:
        return "paused"
    last_failure = item.get("last_failure_at")
    if last_failure:
        elapsed = now - datetime.fromisoformat(last_failure)
        if elapsed < IMPORTANCE_RETRY_DELAY:
            return "cooldown"
    return "ready"


def apply_player_importance(report, cache, key, now, *, allow_web=False):
    players = []
    candidates = {}
    for game in report["games"]:
        teams = game["matchup"].upper().split("@")
        if len(teams) != len(game["teams"]):
            print(f"Player importance skipped: unexpected team order for {game['matchup']!r}")
            continue
        for raw_code, team in zip(teams, game["teams"]):
            code = raw_code.strip()
            code = TEAM_ALIASES.get(code, code)
            for player in team["players"]:
                normalized_name = name_key(player["player_en"])
                if not code or not normalized_name:
                    continue
                player_key = f"{code}:{normalized_name}"
                players.append((player, player_key))
                if player_key not in candidates:
                    candidates[player_key] = {
                        "name": player["player_en"],
                        "team": team["name_en"],
                        "game_date": game["game_date"],
                    }

    current_count = len(candidates)
    latest_game = max((game["game_date"] for game in report["games"]), default=now.date().isoformat())
    for player_key in sorted(cache):
        code, separator, name = player_key.partition(":")
        if separator and re.fullmatch(r"[A-Z]{2,3}", code) and name:
            candidates.setdefault(player_key, {"name": name.title(), "team": code, "game_date": latest_game})

    pending = [player_key for player_key in candidates if not reviewed_importance(cache.get(player_key))]
    states = {player_key: importance_retry_state(cache.get(player_key), now) for player_key in pending}
    ready = [player_key for player_key, state in states.items() if state == "ready"]
    cooldown = sum(state == "cooldown" for state in states.values())
    paused = sum(state == "paused" for state in states.values())
    print(f"Player importance {now.isoformat()}: {current_count} current, "
          f"{len(candidates) - len(pending)} cache hits, {len(ready)} ready, "
          f"{cooldown} cooling down, {paused} paused")
    requests = 0
    if not allow_web:
        print("Player importance web search disabled for this run; using cached decisions")
    elif not key:
        print("Player importance: AI key unavailable; using cached decisions")
    elif not ready:
        print("Player importance manual review: no eligible players")
    else:
        batch = ready[:IMPORTANCE_WEB_BATCH_SIZE]
        requests = 1
        failed = assess_importance(batch, candidates, cache, key, 1)
        failure_time = datetime.now(timezone.utc)
        for player_key in failed:
            item = cache.get(player_key)
            item = dict(item) if isinstance(item, dict) else {}
            failures = item.get("failure_count", 0) + 1
            item.update(failure_count=failures, last_failure_at=failure_time.isoformat())
            cache[player_key] = item
            retry = ("retry paused" if failures >= IMPORTANCE_MAX_FAILURES
                     else f"next eligible at {(failure_time + IMPORTANCE_RETRY_DELAY).isoformat()}")
            print(f"Player importance {player_key}: failure {failures}/{IMPORTANCE_MAX_FAILURES}, {retry}")
        print(f"Player importance manual review complete: {len(batch) - len(failed)} saved, "
              f"{len(failed)} failed, {len(ready) - len(batch)} eligible players remaining")

    for player, player_key in players:
        player.pop("important", None)
        item = cache.get(player_key)
        if reviewed_importance(item) and item["important"] is not None:
            player["important"] = item["important"]
    return requests


def assess_importance(player_keys, candidates, cache, key, batch_no):
    context = f"Player importance batch {batch_no}, {len(player_keys)} players"
    print(f"{datetime.now(timezone.utc).isoformat()} {context}: starting")
    instructions = (
        "必须逐一联网搜索每位球员的姓名和所列球队，每位球员至少有一条搜索词包含输入中的完整英文姓名。"
        "用当季首发、轮换、上场时间等证据判断其重要性。"
        "不要用名气代替球队角色，也不要将无法确认该球队角色当成不重要。"
        "只返回JSON对象，键为输入id，值为对象，包含important（true、false或null）、"
        "source_url（该球员证据对应的实际搜索结果原始URL，资料不足可填空字符串）、"
        "以及evidence（关联到该球员及所列球队的简短中文依据）。查不清或无法判断时important填null。"
    )
    tasks = [{"id": str(index), **candidates[player_key]} for index, player_key in enumerate(player_keys)]
    try:
        result, sources, queries = request_json(tasks, key, instructions, timeout=60, web_search=True)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object from DeepSeek")
    except (ValueError, OSError, TypeError, KeyError, IndexError, AttributeError) as exc:
        detail = ""
        if hasattr(exc, "code"):
            detail = f", HTTP {exc.code}"
        elif type(exc) is ValueError:
            detail = f", {exc}"
        print(f"{context}: failed ({type(exc).__name__}{detail}); results remain pending")
        return player_keys
    pending = []
    for index, player_key in enumerate(player_keys):
        item = result.get(str(index))
        if not isinstance(item, dict) or "important" not in item:
            pending.append(player_key)
            continue
        value = item["important"]
        source = item.get("source_url")
        evidence = item.get("evidence")
        name = name_key(candidates[player_key]["name"])
        searched_player = any(f" {name} " in f" {query} " for query in queries)
        verified_source = source if isinstance(source, str) and source in sources else None
        if (not searched_player or not isinstance(evidence, str) or not evidence.strip()
                or (value is not None and (type(value) is not bool or not verified_source))):
            pending.append(player_key)
            continue
        cache[player_key] = {
            "important": value, "checked_at": datetime.now(timezone.utc).isoformat(),
            "web_searched": True, "review_version": IMPORTANCE_REVIEW_VERSION,
            "source_url": verified_source, "evidence": evidence.strip()[:300],
        }
    print(f"{context}: {len(player_keys) - len(pending)} saved, {len(pending)} pending")
    if pending:
        print(f"{context}: incomplete evidence for {', '.join(pending)}")
    return pending

def main():
    report = read(RAW, {})
    if not report:
        raise RuntimeError("No official report queued for publishing")
    report.pop("requested_at", None)
    espn_cache = read(DATA / "translation-cache.json", {})
    names = {name_key(k.removeprefix("player-name:")): v for k,v in espn_cache.items()
             if k.startswith("player-name:") and isinstance(v,str) and HAN.search(v)}
    names.update(COMMON_NAMES)
    cache = read(CACHE, {})
    players = [player for game in report["games"] for team in game["teams"] for player in team["players"]]
    pending = {}
    for player in players:
        raw_name = player["player_en"]
        nk = name_key(raw_name)
        if nk not in names and f"name:{nk}" not in cache:
            pending[f"name:{nk}"] = ("name", raw_name)
        raw_reason = player["reason_en"]
        if raw_reason and not glossary_reason(raw_reason) and f"reason:{raw_reason}" not in cache:
            pending[f"reason:{raw_reason}"] = ("reason", raw_reason)
    key = os.getenv("DEEPSEEK_API_KEY", "")
    tasks = list(pending.items())
    translation_requests = 0
    if key:
        for start in range(0, len(tasks), 30):
            batch = tasks[start:start+30]
            try:
                translation_requests += 1
                result = request_batch([{"id": str(i), "kind": kind, "text": raw}
                                        for i, (_, (kind, raw)) in enumerate(batch)], key)
                for i, (cache_key, _) in enumerate(batch):
                    if str(i) in result:
                        cache[cache_key] = result[str(i)]
            except (ValueError, OSError, TypeError, KeyError, IndexError) as exc:
                print(f"Translation will retry ({type(exc).__name__})")
                break
    for player in players:
        nk = name_key(player["player_en"])
        raw_reason = player["reason_en"]
        player["player_zh"] = names.get(nk) or cache.get(f"name:{nk}", "")
        player["reason_zh"] = glossary_reason(raw_reason) or cache.get(f"reason:{raw_reason}", "")
    report["translations_pending"] = sum(k not in cache for k in pending)
    try:
        importance_cache = read(IMPORTANCE_CACHE, {})
        if not isinstance(importance_cache, dict):
            raise ValueError("Expected an object")
    except (OSError, ValueError) as exc:
        print(f"Player importance cache unavailable ({type(exc).__name__}); rebuilding on successful responses")
        importance_cache = {}
    importance_requests = apply_player_importance(
        report, importance_cache, key, datetime.now(timezone.utc),
        allow_web=os.getenv("REVIEW_PLAYER_IMPORTANCE") == "true",
    )
    print(f"DeepSeek API requests this run: translation={translation_requests}, "
          f"player importance web={importance_requests}")
    previous = read(PUBLISHED, {})
    previous_update = previous.pop("website_updated_at", None)
    if previous_update and previous == report:
        report["website_updated_at"] = previous_update
        print(f"Website report unchanged; keeping update time {previous_update}")
    else:
        report["website_updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(f"Website report prepared for publishing at {report['website_updated_at']}")
    save(PUBLISHED, report)
    if cache:
        save(CACHE, dict(sorted(cache.items())))
    if importance_cache:
        save(IMPORTANCE_CACHE, dict(sorted(importance_cache.items())))
    print(f"Prepared Chinese report: {len(players)} player rows, {report['translations_pending']} still pending")

if __name__ == "__main__":
    main()
