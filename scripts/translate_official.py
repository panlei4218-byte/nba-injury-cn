"""Fill missing Chinese player names and injury reasons for the official report."""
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
    packet = {"model": "deepseek-chat", "temperature": 0, "response_format": {"type": "json_object"},
              "messages": [{"role":"system","content": instructions},
                           {"role":"user","content": json.dumps(tasks, ensure_ascii=False)}]}
    req = Request("https://api.deepseek.com/chat/completions", data=json.dumps(packet).encode(),
                  headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(req, timeout=90) as response:
        content = json.load(response)["choices"][0]["message"]["content"]
    result = json.loads(content)
    if not isinstance(result, dict):
        return {}
    return {k: v.strip() for k,v in result.items() if isinstance(v, str) and HAN.search(v) and len(v) <= 150}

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
    print(f"Prepared Chinese report: {len(players)} player rows, {report['translations_pending']} still pending")

if __name__ == "__main__":
    main()
