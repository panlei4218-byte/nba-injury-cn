"""Download ESPN NBA injuries and write normalized English-only source data."""
from __future__ import annotations
import argparse, hashlib, json, logging, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
ENDPOINT="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ROOT=Path(__file__).resolve().parents[1]; OUTPUT=ROOT/"data"/"espn-injuries.raw.json"
LOGGER=logging.getLogger("espn_sync")
def text(value): return str(value).strip() if value is not None else ""
def first(*values):
    for value in values:
        if isinstance(value,dict):
            for key in ("displayName","name","description","detail","type"):
                if value.get(key): return text(value[key])
        elif value: return text(value)
    return ""
def normalize(payload):
    rows=[]
    for group in payload.get("injuries",[]) if isinstance(payload.get("injuries",[]),list) else []:
        team_data=group.get("team",{}) if isinstance(group,dict) else {}
        team=first(team_data.get("displayName"),team_data.get("name"),team_data.get("abbreviation"),group.get("displayName"),group.get("name"),group.get("abbreviation"))
        for injury in group.get("injuries",[]) if isinstance(group,dict) and isinstance(group.get("injuries",[]),list) else []:
            athlete,details=injury.get("athlete",{}),injury.get("details",{}); player=first(athlete.get("displayName"),athlete.get("fullName"),injury.get("player")); status=first(injury.get("status"),injury.get("type"),details.get("status")); detail=first(injury.get("comment"),details.get("detail"),details.get("type"),injury.get("description"))
            if player:
                key="|".join((team,player,status,detail)); rows.append({"id":hashlib.sha256(key.encode()).hexdigest()[:16],"team":team,"player":player,"status_en":status,"detail_en":detail,"reported_at":first(injury.get("date"),injury.get("lastModified"))})
    return sorted(rows,key=lambda x:(x["team"],x["player"],x["status_en"]))
def canonical(data): return json.dumps({"source":data["source"],"injuries":data["injuries"]},ensure_ascii=False,sort_keys=True)
def configure_logging(log_file):
    handlers=[logging.StreamHandler(sys.stdout)]
    if log_file:
        Path(log_file).parent.mkdir(parents=True,exist_ok=True)
        handlers.append(logging.FileHandler(log_file,encoding="utf-8"))
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",handlers=handlers)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--endpoint",default=ENDPOINT)
    parser.add_argument("--log-file",default=ROOT/"logs"/"espn-sync.log")
    args=parser.parse_args();configure_logging(args.log_file)
    LOGGER.info("Starting ESPN injury sync. endpoint=%s",args.endpoint)
    request=Request(args.endpoint,headers={"User-Agent":"nba-injury-cn/1.0","Accept":"application/json"})
    with urlopen(request,timeout=30) as response:
        LOGGER.info("ESPN response received. status=%s",getattr(response,"status","unknown"))
        payload=json.load(response)
    data={"source":"ESPN","updated_at_utc":datetime.now(timezone.utc).isoformat(),"injuries":normalize(payload)}
    LOGGER.info("Normalized %d injury records across %d teams.",len(data["injuries"]),len({row["team"] for row in data["injuries"]}))
    old=json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"source":"ESPN","injuries":[]}
    if canonical(old)==canonical(data):
        LOGGER.info("No ESPN injury changes; nothing to publish.")
        return 0
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    LOGGER.info("Data changed; saved raw file at %s.",OUTPUT)
if __name__=="__main__":
    try: raise SystemExit(main() or 0)
    except Exception as exc:
        LOGGER.exception("ESPN sync failed: %s",exc)
        raise SystemExit(1)
