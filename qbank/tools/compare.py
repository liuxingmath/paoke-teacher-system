"""比較兩個（以上）模型對同一批題目的轉換結果，分出「可直接採用／需 Claude 複核／需使用者審核」。

用法：python -X utf8 qbank/tools/compare.py <A.jsonl> <B.jsonl> [<C.jsonl> ...] [--gold <示範題.jsonl>] [--out <報告.md>]
  - 有 gold（人工示範題）時，另外對 gold 評分。
  - 沒有 gold 時，以「各模型之間是否一致」判斷可信度。

分級規則（可調整，見 THRESH）：
  採用候選：所有輸出格式合格、答案完全一致、題幹兩兩相似度 ≥ 0.95 → 選格式警告最少的那份
  Claude 複核：格式都合格、答案一致，但題幹／選項文字有差異
  使用者審核：答案不一致，或有任一份格式不合格，或缺件
"""
from __future__ import annotations
import argparse, difflib, itertools, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import check, load_chapters  # noqa: E402

THRESH = 0.95


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def flat(item: dict) -> tuple[str, str, list]:
    qs = item.get("questions") or []
    stem = (item.get("preamble") or "") + "｜".join(q.get("stem", "") for q in qs)
    opts = "｜".join("、".join(q.get("options", [])) for q in qs)
    ans = [q.get("answer") for q in qs]
    return stem, opts, ans


def load(p: str) -> dict:
    return {j["id"]: j for j in (json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--gold")
    ap.add_argument("--out")
    a = ap.parse_args()
    chapters = load_chapters()
    runs = {Path(f).stem: load(f) for f in a.files}
    gold = load(a.gold) if a.gold else {}
    ids = sorted(set().union(*[set(r) for r in runs.values()]))
    groups = {"採用候選": [], "Claude 複核": [], "使用者審核": []}
    lines = []
    for i in ids:
        outs = {name: r.get(i) for name, r in runs.items()}
        info = {}
        for name, it in outs.items():
            if it is None:
                info[name] = {"missing": True}
                continue
            err, warn = check(it, chapters)
            info[name] = {"err": err, "warn": warn, "flat": flat(it)}
        missing = [n for n, x in info.items() if x.get("missing")]
        bad = [n for n, x in info.items() if x.get("err")]
        present = [n for n in info if not info[n].get("missing")]
        answers = {json.dumps(info[n]["flat"][2], ensure_ascii=False) for n in present}
        sims = [sim(info[x]["flat"][0], info[y]["flat"][0]) for x, y in itertools.combinations(present, 2)]
        osims = [sim(info[x]["flat"][1], info[y]["flat"][1]) for x, y in itertools.combinations(present, 2)]
        smin = min(sims + osims) if sims else 0.0
        if missing or bad or len(answers) > 1:
            g = "使用者審核"
            why = "；".join(filter(None, [f"缺件：{','.join(missing)}" if missing else "",
                                          f"格式不合格：{','.join(bad)}" if bad else "",
                                          "答案不一致" if len(answers) > 1 else ""]))
            pick = ""
        elif smin >= THRESH:
            g, why = "採用候選", f"一致（最低相似度 {smin:.2f}）"
            pick = min(present, key=lambda n: len(info[n]["warn"]))
        else:
            g, why = "Claude 複核", f"答案一致、文字有差異（最低相似度 {smin:.2f}）"
            pick = ""
        gnote = ""
        if i in gold:
            gs, go, ga = flat(gold[i])
            gnote = "｜對 gold：" + "、".join(
                f"{n} 答案{'✔' if info[n]['flat'][2] == ga else '✘'} 題幹{sim(info[n]['flat'][0], gs):.2f}"
                for n in present)
        groups[g].append(i)
        lines.append(f"| {i} | {g} | {why}{gnote} | {pick} |")
    report = [f"# 轉換結果比較：{'、'.join(runs)}", "",
              "| 分級 | 題數 |", "|---|---|"] + [f"| {k} | {len(v)} |" for k, v in groups.items()] + [
              "", "| 題號 | 分級 | 原因 | 建議採用 |", "|---|---|---|---|"] + lines
    text = "\n".join(report)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
