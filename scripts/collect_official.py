"""Publish the latest NBA game-by-game injury report as structured data."""
from __future__ import annotations

import argparse
import io
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "official-injury-report.json"
INDEX = "https://www.nba.com/players/injury-report"
PDF_LINK = re.compile(
    r"https://(?:ak-static\.cms\.nba\.com|official\.nba\.com)/referee/injury/"
    r"Injury-Report_(\d{4}-\d{2}-\d{2}_\d{2}_\d{2}[AP]M)\.pdf", re.I
)
COLS = (19, 116, 196, 260, 421, 582, 662, 824)
ET = ZoneInfo("America/New_York")
TEAMS = {"Atlanta Hawks":"亚特兰大老鹰","Boston Celtics":"波士顿凯尔特人","Brooklyn Nets":"布鲁克林篮网","Charlotte Hornets":"夏洛特黄蜂","Chicago Bulls":"芝加哥公牛","Cleveland Cavaliers":"克利夫兰骑士","Dallas Mavericks":"达拉斯独行侠","Denver Nuggets":"丹佛掘金","Detroit Pistons":"底特律活塞","Golden State Warriors":"金州勇士","Houston Rockets":"休斯顿火箭","Indiana Pacers":"印第安纳步行者","LA Clippers":"洛杉矶快船","Los Angeles Lakers":"洛杉矶湖人","Memphis Grizzlies":"孟菲斯灰熊","Miami Heat":"迈阿密热火","Milwaukee Bucks":"密尔沃基雄鹿","Minnesota Timberwolves":"明尼苏达森林狼","New Orleans Pelicans":"新奥尔良鹈鹕","New York Knicks":"纽约尼克斯","Oklahoma City Thunder":"俄克拉荷马城雷霆","Orlando Magic":"奥兰多魔术","Philadelphia 76ers":"费城76人","Phoenix Suns":"菲尼克斯太阳","Portland Trail Blazers":"波特兰开拓者","Sacramento Kings":"萨克拉门托国王","San Antonio Spurs":"圣安东尼奥马刺","Toronto Raptors":"多伦多猛龙","Utah Jazz":"犹他爵士","Washington Wizards":"华盛顿奇才"}
CODES = dict(zip("ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split(), TEAMS))
CODES.update(BRK=CODES["BKN"], PHO=CODES["PHX"], NOL=CODES["NOP"], UTH=CODES["UTA"])


def fetch(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    with urlopen(req, timeout=30) as response:
        return response.read()

def locate_latest(html):
    links = [(datetime.strptime(m[1].upper(), "%Y-%m-%d_%I_%M%p").replace(tzinfo=ET), m[0])
             for m in PDF_LINK.finditer(html.replace(r"\/", "/"))]
    if not links:
        raise ValueError("No official PDF links in the NBA index")
    return max(links)

def cell(chars):
    return " ".join(pdfplumber.utils.extract_text(chars, x_tolerance=2).split())

def page_rows(page):
    # These reports have cells with row spans; the rightmost separator
    # identifies each player row even where the team/date cells are merged.
    scale = page.width / 841.95
    cols = [n * scale for n in COLS]
    cuts = {round(e["top"], 2) for e in page.edges
            if e["orientation"] == "h" and e["x0"] <= 670 * scale
            and e["x1"] >= 815 * scale and 73 * scale < e["top"] < 520 * scale}
    if len(cuts) < 2:
        raise ValueError("Unknown NBA PDF table layout")
    bounds = [73 * scale, *sorted(cuts), 525 * scale]
    columns = [[] for _ in range(7)]
    chars = sorted(page.chars, key=lambda char: char["top"] + char["bottom"])
    row_index = 0
    for char in chars:
        y = (char["top"] + char["bottom"]) / 2
        if not bounds[0] <= y < bounds[-1]:
            continue
        while y >= bounds[row_index + 1]:
            yield [cell(col) for col in columns]
            columns = [[] for _ in range(7)]
            row_index += 1
        x = (char["x0"] + char["x1"]) / 2
        for col, (left, right) in enumerate(zip(cols, cols[1:])):
            if left <= x < right:
                columns[col].append(char)
                break
    yield [cell(col) for col in columns]

def parse(pdf_bytes):
    games = []
    game = team = previous = None
    day = clock = ""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for date_str, time_str, matchup, team_name, player, status, reason in page_rows(page):
                if date_str in {"Game Date", "GameDate"}:
                    continue
                if date_str:
                    day = datetime.strptime(date_str, "%m/%d/%Y").date().isoformat()
                if time_str:
                    clock = time_str
                if matchup:
                    if "@" not in matchup or not day:
                        raise ValueError(f"Unable to classify game {matchup!r}")
                    game = {"game_date": day, "matchup": matchup, "time_et": clock, "teams": []}
                    games.append(game)
                    team = previous = None
                if team_name:
                    if game is None:
                        raise ValueError("Team before first game")
                    team = {"name_en": team_name, "state": "reported", "players": []}
                    game["teams"].append(team)
                    previous = None
                if not any((player, status, reason)):
                    continue
                if team is None:
                    raise ValueError("Injury without a team")
                if reason == "NOT YET SUBMITTED":
                    team["state"] = "pending"
                elif reason == "NOTHING TO REPORT":
                    team["state"] = "clear"
                elif player and status:
                    last, comma, first = player.partition(",")
                    name = f"{first.strip()} {last.strip()}" if comma else player
                    previous = {"player_en": name, "status_en": status, "reason_en": reason}
                    team["players"].append(previous)
                elif reason and previous is not None and not player and not status:
                    previous["reason_en"] = f"{previous['reason_en']} {reason}".strip()
                else:
                    raise ValueError(f"Unable to classify row for {team['name_en']}")
    if not games:
        raise ValueError("No NBA matchups found")
    for game in games:
        expected = [CODES[code.strip()] for code in game["matchup"].split("@")]
        reported = {team["name_en"]: team for team in game["teams"]}
        if reported.keys() - set(expected) or not reported:
            raise ValueError(f"Unexpected teams in {game['matchup']}")
        game["teams"] = []
        for name in expected:
            team = reported.get(name, {"name_en": name, "state": "not_listed", "players": []})
            team["name_zh"] = TEAMS[name]
            game["teams"].append(team)
    return games

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--pdf", type=Path, help="Parse an already downloaded official PDF")
    cli.add_argument("--source-url", help="Original URL when using --pdf")
    args = cli.parse_args()
    if args.pdf:
        found = PDF_LINK.fullmatch(args.source_url or "")
        if not found:
            cli.error("--pdf requires the original official --source-url")
        reported, url = locate_latest(args.source_url)
    else:
        reported, url = locate_latest(fetch(INDEX).decode())
    old = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {}
    cache_file = ROOT / "data" / "translation-cache.json"
    names = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    if old.get("pdf_url") == url and not args.pdf:
        print("Report already published")
        return
    games = parse(args.pdf.read_bytes() if args.pdf else fetch(url))
    for game in games:
        for team in game["teams"]:
            for player in team["players"]:
                chinese = names.get(f"player-name:{player['player_en']}")
                if chinese:
                    player["player_zh"] = chinese
    DATA.write_text(json.dumps({"reported_at": reported.isoformat(), "pdf_url": url, "games": games},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Parsed {len(games)} games")

if __name__ == "__main__":
    main()
