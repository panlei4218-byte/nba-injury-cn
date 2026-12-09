"""Translate all ESPN injury-table text fields in GitHub Actions."""
from __future__ import annotations
import json, os, re, sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW, OUTPUT, CACHE = ROOT/"data"/"espn-injuries.raw.json", ROOT/"data"/"injuries.json", ROOT/"data"/"translation-cache.json"
TEAMS = {"Atlanta Hawks":"亚特兰大老鹰","Boston Celtics":"波士顿凯尔特人","Brooklyn Nets":"布鲁克林篮网","Charlotte Hornets":"夏洛特黄蜂","Chicago Bulls":"芝加哥公牛","Cleveland Cavaliers":"克利夫兰骑士","Dallas Mavericks":"达拉斯独行侠","Denver Nuggets":"丹佛掘金","Detroit Pistons":"底特律活塞","Golden State Warriors":"金州勇士","Houston Rockets":"休斯顿火箭","Indiana Pacers":"印第安纳步行者","LA Clippers":"洛杉矶快船","Los Angeles Lakers":"洛杉矶湖人","Memphis Grizzlies":"孟菲斯灰熊","Miami Heat":"迈阿密热火","Milwaukee Bucks":"密尔沃基雄鹿","Minnesota Timberwolves":"明尼苏达森林狼","New Orleans Pelicans":"新奥尔良鹈鹕","New York Knicks":"纽约尼克斯","Oklahoma City Thunder":"俄克拉荷马城雷霆","Orlando Magic":"奥兰多魔术","Philadelphia 76ers":"费城76人","Phoenix Suns":"菲尼克斯太阳","Portland Trail Blazers":"波特兰开拓者","Sacramento Kings":"萨克拉门托国王","San Antonio Spurs":"圣安东尼奥马刺","Toronto Raptors":"多伦多猛龙","Utah Jazz":"犹他爵士","Washington Wizards":"华盛顿奇才"}
STATUS = {"out":"缺阵","questionable":"出战成疑","doubtful":"大概率缺阵","probable":"大概率出战","day-to-day":"每日观察","active":"可出战","suspension":"禁赛"}
POSITIONS = {"point guard":"控球后卫","shooting guard":"得分后卫","small forward":"小前锋","power forward":"大前锋","center":"中锋","guard":"后卫","forward":"前锋","guard/forward":"后卫/前锋","forward/center":"前锋/中锋","g":"后卫","f":"前锋","c":"中锋","pg":"控球后卫","sg":"得分后卫","sf":"小前锋","pf":"大前锋"}
PLAYER_NAMES = {"CJ McCollum": "麦科勒姆"}


def is_chinese_comment(text):
    # NBA is the league abbreviation, not an untranslated name.
    without_nba = re.sub(r"(?<![A-Za-z])NBA(?![A-Za-z])", "", text)
    return bool(re.search(r"[\u3400-\u9fff]", text)) and not any(
        char.isalpha() and not "\u3400" <= char <= "\u9fff" for char in without_nba
    )


def translate(text, key, cache, *, player_name=False, comment=False):
    if not text: return ""
    if player_name and text in PLAYER_NAMES:
        return PLAYER_NAMES[text]
    cache_key = f"player-name:{text}" if player_name else f"comment-zh:{text}" if comment else text
    if comment and cache_key not in cache and is_chinese_comment(cache.get(text, "")):
        cache[cache_key] = cache[text]
    if cache_key not in cache:
        prompt = (
            "将这一个NBA球员姓名写成简体中文，优先用中文体育媒体通用译名，没有通用译名时音译。"
            "只输出一个中文姓名，可用间隔号。不要输出拉丁字母、括号、说明或Markdown。"
            if player_name else
            "将这则NBA伤停说明完整翻译成简体中文。球员、教练、球队、城市等专名都用常见中文译名，"
            "没有通用译名就音译。只允许保留联盟缩写NBA，其他英文缩写写成中文。"
            "保留日期、数字、伤情细节和消息的不确定性。只输出译文。"
            if comment else
            "你是NBA伤停表翻译助手。只翻译英文为准确简洁的中文；保留球员姓名、日期、数字、单位和医学缩写；不要解释或使用Markdown，只输出译文。"
        )
        body = {"model":os.getenv("DEEPSEEK_MODEL","deepseek-chat"),"temperature":0,"messages":[{"role":"system","content":prompt},{"role":"user","content":text}]}
        request = Request("https://api.deepseek.com/chat/completions", data=json.dumps(body).encode(), headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"})
        with urlopen(request, timeout=45) as response:
            result = json.load(response)["choices"][0]["message"]["content"].strip()
        if player_name and not re.fullmatch(r"[\u3400-\u9fff]+(?:[·・\- ][\u3400-\u9fff]+)*", result):
            print(f"No usable Chinese player name for {text!r}; will retry next run.", file=sys.stderr)
            return ""
        if comment and not is_chinese_comment(result):
            body["messages"][0]["content"] += "请检查译文，除NBA以外不得含有英文字母或外文姓名。"
            request.data = json.dumps(body).encode()
            with urlopen(request, timeout=45) as response:
                result = json.load(response)["choices"][0]["message"]["content"].strip()
            if not is_chinese_comment(result):
                raise ValueError("Injury comment still contains untranslated text after retry.")
        cache[cache_key] = result
    return cache[cache_key]
def main():
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key: print("DEEPSEEK_API_KEY is not configured.", file=sys.stderr); return 2
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    translated = []
    for row in raw.get("injuries", []):
        item = dict(row)
        item["player_zh"] = translate(row["player_en"], key, cache, player_name=True)
        item["team_zh"] = TEAMS.get(row["team_en"], translate(row["team_en"], key, cache))
        item["position_zh"] = POSITIONS.get(row["position_en"].lower(), translate(row["position_en"], key, cache))
        item["status_zh"] = STATUS.get(row["status_en"].lower(), translate(row["status_en"], key, cache))
        item["injury_zh"] = translate(row["injury_en"], key, cache)
        item["comment_zh"] = translate(row["long_comment_en"] or row["short_comment_en"], key, cache, comment=True)
        translated.append(item)
    OUTPUT.write_text(json.dumps({"updated_at_utc":raw.get("updated_at_utc"),"injuries":translated},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    CACHE.write_text(json.dumps(cache,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(f"Translated {len(translated)} ESPN records; cache has {len(cache)} entries.")
    return 0
if __name__ == "__main__": raise SystemExit(main())
