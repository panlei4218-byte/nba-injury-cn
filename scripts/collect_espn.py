"""Collect every display-relevant field from ESPN's NBA injury table."""
from __future__ import annotations
import argparse, hashlib, json, logging, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ENDPOINT = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "espn-injuries.raw.json"
LOG = logging.getLogger("espn_sync")

def clean(value): return str(value).strip() if value is not None else ""
def first(*values):
    for value in values:
        if value: return clean(value)
    return ""
def configure_logging(log_file):
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
def injury_text(details):
    parts = [clean(details.get(key)) for key in ("side", "location", "type", "detail")]
    return " ".join(part for part in parts if part)
def normalize(payload):
    records = []
    for group in payload.get("injuries", []):
        team = clean(group.get("displayName"))
        for injury in group.get("injuries", []):
            athlete, details = injury.get("athlete", {}), injury.get("details", {})
            position = athlete.get("position", {}) or {}
            player = clean(athlete.get("displayName"))
            if not player: continue
            record = {
                "team_en": team,
                "player_en": player,
                "position_en": first(position.get("displayName"), position.get("abbreviation")),
                "status_en": clean(injury.get("status")),
                "injury_en": injury_text(details),
                "short_comment_en": clean(injury.get("shortComment")),
                "long_comment_en": clean(injury.get("longComment")),
                "reported_at": clean(injury.get("date")),
                "return_date": clean(details.get("returnDate")),
                "source": clean(injury.get("source")),
            }
            identity = "|".join(str(record[key]) for key in ("team_en", "player_en", "status_en", "injury_en", "long_comment_en", "return_date"))
            record["id"] = hashlib.sha256(identity.encode()).hexdigest()[:16]
            records.append(record)
    return sorted(records, key=lambda row: (row["team_en"], row["player_en"]))
def comparable(data): return json.dumps({"source": data["source"], "injuries": data["injuries"]}, ensure_ascii=False, sort_keys=True)
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default=ENDPOINT)
    parser.add_argument("--log-file", default=ROOT / "logs" / "espn-sync.log")
    args = parser.parse_args()
    configure_logging(args.log_file)
    LOG.info("Starting ESPN injury sync. endpoint=%s", args.endpoint)
    request = Request(args.endpoint, headers={"User-Agent": "nba-injury-cn/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        LOG.info("ESPN response received. status=%s", getattr(response, "status", "unknown"))
        payload = json.load(response)
    data = {"source": "ESPN NBA injuries", "updated_at_utc": datetime.now(timezone.utc).isoformat(), "injuries": normalize(payload)}
    LOG.info("Normalized %d records across %d teams.", len(data["injuries"]), len({r["team_en"] for r in data["injuries"]}))
    old = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"source": "", "injuries": []}
    if comparable(old) == comparable(data):
        LOG.info("No ESPN injury changes; nothing to publish.")
        return
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    LOG.info("Data changed; saved raw file at %s.", OUTPUT)
if __name__ == "__main__":
    try: main()
    except Exception as exc:
        LOG.exception("ESPN sync failed: %s", exc)
        raise SystemExit(1)
