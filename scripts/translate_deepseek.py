"""Translate normalized ESPN injury descriptions in GitHub Actions."""
from __future__ import annotations
import json,os,sys
from pathlib import Path
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1];RAW=ROOT/"data"/"espn-injuries.raw.json";OUTPUT=ROOT/"data"/"injuries.json";CACHE=ROOT/"data"/"translation-cache.json"
STATUS={"out":"缺阵","questionable":"出战成疑","doubtful":"大概率缺阵","probable":"大概率出战","day-to-day":"每日观察","active":"可出战"}
def ask(english,key):
    body={"model":os.getenv("DEEPSEEK_MODEL","deepseek-chat"),"temperature":0,"messages":[{"role":"system","content":"你是NBA伤停信息翻译助手。只翻译英文伤病说明为简洁准确的中文；保留姓名、日期、数字、单位和医学缩写；不要解释、不要使用Markdown；只输出译文。"},{"role":"user","content":english}]}
    request=Request("https://api.deepseek.com/chat/completions",data=json.dumps(body).encode(),headers={"Authorization":f"Bearer {key}","Content-Type":"application/json"})
    with urlopen(request,timeout=45) as response:return json.load(response)["choices"][0]["message"]["content"].strip()
def main():
    key=os.getenv("DEEPSEEK_API_KEY")
    if not key:print("DEEPSEEK_API_KEY is not configured.",file=sys.stderr);return 2
    raw=json.loads(RAW.read_text(encoding="utf-8"));cache=json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for row in raw.get("injuries",[]):
        english=row.get("detail_en","").strip()
        if english and english not in cache:cache[english]=ask(english,key)
        row["status_zh"]=STATUS.get(row.get("status_en","").lower().strip(),row.get("status_en",""));row["detail_zh"]=cache.get(english,"")
    OUTPUT.write_text(json.dumps({"source":"ESPN","updated_at_utc":raw.get("updated_at_utc"),"injuries":raw.get("injuries",[])},ensure_ascii=False,indent=2)+"\n",encoding="utf-8");CACHE.write_text(json.dumps(cache,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8");print(f"Translated {len(raw.get('injuries',[]))} injury records; cache has {len(cache)} entries.")
if __name__=="__main__":raise SystemExit(main())
