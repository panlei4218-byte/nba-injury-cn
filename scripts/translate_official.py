"""Translate the official injury report and attach cached AI player decisions."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "official-injury-report.raw.json"
PUBLISHED = DATA / "official-injury-report.json"
CACHE = DATA / "official-translation-cache.json"
IMPORTANCE_CACHE = DATA / "official-player-importance-cache.json"
IMPORTANCE_WEB_BATCH_SIZE = 6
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
        searches = sum(
            call.get("type") == "deepseek_web_search" and call.get("status") == "completed"
            for step in message.get("server_tool_calls", [])
            for call in step.get("calls", [])
        )
        if not searches:
            raise ValueError("DeepSeek completed no web search")
        print(f"Player importance web search: {searches} completed search calls")
        fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content.strip(), re.I | re.S)
        if fenced:
            content = fenced[1]
    return json.loads(content)


def importance_entry(cache, player_key):
    item = cache.get(player_key)
    if not isinstance(item, dict) or "important" not in item:
        return None, None
    value = item["important"]
    if value is not None and type(value) is not bool:
        return None, None
    try:
        checked = datetime.fromisoformat(item["checked_at"])
    except (KeyError, ValueError, TypeError):
        return None, None
    return (value, checked) if checked.tzinfo is not None else (None, None)


def apply_player_importance(report, cache, key, now):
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

    offline = [player_key for player_key in candidates if importance_entry(cache, player_key)[1] is None]
    if key:
        assess_importance(offline, candidates, cache, key, now, web_search=False)
        web = [
            player_key for player_key in candidates
            if importance_entry(cache, player_key)[0] is None
            and importance_entry(cache, player_key)[1] is not None
            and cache[player_key].get("web_searched") is not True
        ]
        assess_importance(web[:IMPORTANCE_WEB_BATCH_SIZE], candidates, cache, key, now, web_search=True)
        if len(web) > IMPORTANCE_WEB_BATCH_SIZE:
            print(f"Player importance: {len(web) - IMPORTANCE_WEB_BATCH_SIZE} web candidates deferred")
    else:
        print("Player importance: AI key unavailable; using cached decisions")

    for player, player_key in players:
        value, _ = importance_entry(cache, player_key)
        if value is not None:
            player["important"] = value


def assess_importance(player_keys, candidates, cache, key, now, *, web_search):
    if not player_keys:
        return
    mode = "web" if web_search else "offline"
    instructions = (
        ("请联网查询每位球员在所列球队的当季表现，自行判断他是否是球队的重要球员。"
         if web_search else
         "根据你的知识判断每位球员对所列球队是否重要。")
        + "查不清或无法判断就返回null。只返回JSON对象，键是输入id，值为true、false或null。"
    )
    tasks = [{"id": str(index), **candidates[player_key]} for index, player_key in enumerate(player_keys)]
    try:
        result = request_json(tasks, key, instructions, timeout=60 if web_search else 30, web_search=web_search)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object from DeepSeek")
    except (ValueError, OSError, TypeError, KeyError, IndexError, AttributeError) as exc:
        detail = ""
        if hasattr(exc, "code"):
            detail = f", HTTP {exc.code}"
        elif type(exc) is ValueError:
            detail = f", {exc}"
        print(f"Player importance {mode}: {len(tasks)} candidates failed ({type(exc).__name__}{detail}); cache retained")
        return
    accepted = 0
    for index, player_key in enumerate(player_keys):
        identifier = str(index)
        value = result.get(identifier)
        valid = identifier in result and (type(value) is bool or value is None)
        if valid or not web_search:
            cache[player_key] = {"important": value if valid else None, "checked_at": now.isoformat(),
                                 "web_searched": web_search}
            accepted += valid
    print(f"Player importance {mode}: {len(tasks)} candidates, {accepted} accepted")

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
    if key:
        for start in range(0, len(tasks), 30):
            batch = tasks[start:start+30]
            try:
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
    apply_player_importance(report, importance_cache, key, datetime.now(timezone.utc))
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
