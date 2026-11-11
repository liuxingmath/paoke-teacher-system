"""用 AI 模型把一批題目轉成規範格式（可重複執行；已轉過的題目會略過）。

用法：
  地端（Ollama）：python -X utf8 qbank/tools/run_model.py --batch 國一上_1_示範 --model qwen2.5vl:7b
  雲端（Gemini）：python -X utf8 qbank/tools/run_model.py --batch 國一上_1_示範 --provider gemini --model <模型名稱>
                  （需先設定環境變數 GEMINI_API_KEY；**送出前請確認翰林授權允許把題目傳到雲端**）

輸出：qbank/inbox/<批次>__<模型>.jsonl（一行一題）。接著跑 validate.py → ingest.py。
狀態：尚未在有 Ollama／Gemini 的電腦實測。
"""
from __future__ import annotations
import argparse, base64, json, os, re, sys, urllib.request
from pathlib import Path

QB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import check, load_chapters  # noqa: E402

FEWSHOT_IDS = ["HL-JH-0015cd63", "HL-JH-001605d7", "HL-JH-000a9013"]
CONTENT_KEYS = ("preamble", "questions", "figures")


def system_prompt() -> str:
    md = (QB / "prompt" / "轉換提示詞.md").read_text(encoding="utf-8")
    m = re.search(r"## 系統提示（System）\n(.*?)\n## ", md, re.S)
    return m.group(1).strip()


def fewshot() -> list[dict]:
    ex = [json.loads(l) for l in (QB / "examples" / "國一上_1_示範10題.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return [e for e in ex if e["id"] in FEWSHOT_IDS]


def user_msg(rec: dict, item_json: str) -> str:
    return f"<manifest>\n{json.dumps(rec, ensure_ascii=False)}\n</manifest>\n<item_json>\n{item_json}\n</item_json>\n（附圖：content.webp）"


def call_ollama(model: str, sys_p: str, shots: list[dict], rec: dict, item_json: str, img: bytes) -> str:
    msgs = [{"role": "system", "content": sys_p}]
    for s in shots:
        man = {k: v for k, v in s.items() if k not in CONTENT_KEYS}
        msgs.append({"role": "user", "content": user_msg(man, "（略）")})
        msgs.append({"role": "assistant", "content": json.dumps(s, ensure_ascii=False)})
    msgs.append({"role": "user", "content": user_msg(rec, item_json), "images": [base64.b64encode(img).decode()]})
    body = json.dumps({"model": model, "messages": msgs, "stream": False, "format": "json",
                       "options": {"temperature": 0}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/chat", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())["message"]["content"]


def call_gemini(model: str, sys_p: str, shots: list[dict], rec: dict, item_json: str, img: bytes) -> str:
    key = os.environ["GEMINI_API_KEY"]
    parts = [{"text": "示範：\n" + "\n".join(json.dumps(s, ensure_ascii=False) for s in shots)},
             {"text": user_msg(rec, item_json)},
             {"inline_data": {"mime_type": "image/webp", "data": base64.b64encode(img).decode()}}]
    body = json.dumps({"system_instruction": {"parts": [{"text": sys_p}]}, "contents": [{"role": "user", "parts": parts}],
                       "generationConfig": {"temperature": 0, "response_mime_type": "application/json"}}).encode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--provider", choices=["ollama", "gemini"], default="ollama")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", help="輸出檔路徑（預設 qbank/inbox/<批次>__<模型>.jsonl）；其他 AI 請指定到自己的 output/<agent>/")
    a = ap.parse_args()
    bdir = QB / "batches" / a.batch
    out = Path(a.out) if a.out else QB / "inbox" / f"{a.batch}__{re.sub(r'[^0-9A-Za-z._-]', '_', a.model)}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in out.read_text(encoding="utf-8").splitlines() if l.strip()} if out.exists() else set()
    sys_p, shots, chapters = system_prompt(), fewshot(), load_chapters()
    call = call_ollama if a.provider == "ollama" else call_gemini
    n = 0
    for line in (bdir / "manifest.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["id"] in done or rec["id"] in FEWSHOT_IDS and a.batch.endswith("示範"):
            continue
        d = bdir / "items" / rec["source_ref"]["item_id"]
        try:
            raw = call(a.model, sys_p, shots, rec, (d / "item.json").read_text(encoding="utf-8"), (d / "content.webp").read_bytes())
            got = json.loads(raw)
        except Exception as e:  # 單題失敗不中斷整批
            print("ERR ", rec["id"], type(e).__name__, e); continue
        item = {**rec, **{k: got.get(k, rec[k]) for k in CONTENT_KEYS}}
        item["review"] = {**rec["review"], "converted_by": f"{a.provider}:{a.model}",
                          "notes": (got.get("review") or {}).get("notes", "")}
        err, _ = check(item, chapters)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
        print("OK  " if not err else "FAIL", rec["id"], "；".join(err[:3]))
        n += 1
        if a.limit and n >= a.limit:
            break
    print("輸出：", out)


if __name__ == "__main__":
    main()
