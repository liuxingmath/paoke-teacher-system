"""依《題庫資料規範 v1.0》檢查題目 JSONL。

用法：python -X utf8 qbank/tools/validate.py <檔案.jsonl> [...]
回傳碼：0 全部合格；1 有錯誤。警告不影響合格。
也可在程式中呼叫 check(item, chapters) → (errors, warnings)。
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

QB = Path(__file__).resolve().parents[1]
QTYPES = {"單選", "多選", "是非", "填充", "計算", "證明", "作圖", "題組", "混合"}
DIFFS = {"易", "中", "難", "未分類"}
STATUS = {"草稿", "待審", "正式"}
ALLOWED_CMDS = {"frac", "dfrac", "sqrt", "times", "div", "pm", "le", "ge", "leq", "geq", "ne", "neq", "approx",
                "overline", "angle", "triangle", "parallel", "perp", "cong", "sim", "circ", "pi", "left", "right",
                "begin", "end", "sin", "cos", "tan", "log", "lim", "sum", "int", "cdot", "quad", "qquad", "text",
                "to", "infty", "alpha", "beta", "theta", "Delta", "because", "therefore", "Rightarrow", "ldots",
                "cdots", "vec", "overrightarrow", "mid", "in", "notin", "cup", "cap", "varnothing", "%", ",", "{", "}",
                # 高中常用（2026-11-14 擴充）
                "mu", "sigma", "Sigma", "gamma", "lambda", "omega", "Omega", "phi", "varphi", "rho", "tau", "epsilon",
                "varepsilon", "delta", "mathrm", "mathbb", "binom", "dbinom", "subset", "subseteq", "supset", "cot",
                "sec", "csc", "ln", "exp", "prime", "dots", "square", "checkmark", "lfloor", "rfloor", "lceil",
                "rceil", "langle", "rangle", "overarc", "widehat", "hat", "bar", "cdotp", "neg", "forall", "exists",
                "Leftrightarrow", "Leftarrow", "iff", "leftarrow", "rightarrow", "max", "min", "det", "begin",
                "displaystyle", "boxed", "underline", "not", "equiv", "propto", "nabla", "partial", "star", ";", "!"}
REQUIRED = ["spec_version", "id", "source", "subject", "grade_key", "chapter_code", "qtype", "difficulty",
            "literacy", "questions", "status", "review"]


def load_chapters(path: Path | None = None) -> dict:
    data = json.loads((path or QB / "chapters.json").read_text(encoding="utf-8"))
    idx = {}
    for g in data["grades"]:
        chs = {}
        for c in g["chapters"]:
            chs[c["code"]] = {s["code"] for s in c["sections"]}
        idx[g["key"]] = chs
    return idx


def outside_math(s: str) -> str:
    return re.sub(r"\$[^$]*\$", "", s)


def check_text(label: str, s: str, err: list, warn: list) -> None:
    if not isinstance(s, str):
        err.append(f"{label} 不是文字")
        return
    if s.count("$") % 2:
        err.append(f"{label}：$ 不成對")
    for m in re.findall(r"\$([^$]*)\$", s):
        depth = 0
        for ch in m.replace(r"\{", "").replace(r"\}", ""):
            depth += (ch == "{") - (ch == "}")
            if depth < 0:
                break
        if depth != 0:
            err.append(f"{label}：大括號不成對 → ${m}$")
        for cmd in re.findall(r"\\([A-Za-z]+|.)", m):
            if cmd not in ALLOWED_CMDS:
                warn.append(f"{label}：未列入規範的指令 \\{cmd}")
    if re.search(r"[□�​‌‍]", s):
        err.append(f"{label}：含缺字方塊或特殊字元")
    out = outside_math(s)
    if re.search(r"[０-９＋－＝×÷]", out):
        err.append(f"{label}：$ 外有全形數字或運算符號（應放進 $...$）")
    if re.search(r"(?<![A-Za-z$])[0-9]+(?![A-Za-z])", out) and not re.search(r"\[圖[0-9]+\]", out):
        warn.append(f"{label}：$ 外有半形數字，確認是否應放進 $...$")


def check(item: dict, chapters: dict) -> tuple[list, list]:
    err, warn = [], []
    for k in REQUIRED:
        if k not in item:
            err.append(f"缺少欄位 {k}")
    if err:
        return err, warn
    if item["spec_version"] != "1.0":
        err.append("spec_version 必須為 1.0")
    if not re.fullmatch(r"(HL-JH|HL-SH|OWN)-[0-9A-Za-z]+", item["id"]):
        err.append(f"id 格式錯誤：{item['id']}")
    if item["id"].startswith("HL-") and item["source"] != "翰林題庫":
        err.append("翰林來源的題目 source 必須是「翰林題庫」")
    if item["subject"] != "數學":
        err.append("subject 目前只能是「數學」")
    g = chapters.get(item["grade_key"])
    if g is None:
        err.append(f"grade_key 不存在：{item['grade_key']}")
    elif item["chapter_code"] not in g:
        err.append(f"chapter_code 不存在：{item['chapter_code']}")
    elif item.get("section_code") and item["section_code"] not in g[item["chapter_code"]]:
        err.append(f"section_code 不在該章底下：{item['section_code']}")
    if item["qtype"] not in QTYPES:
        err.append(f"qtype 不合法：{item['qtype']}")
    if item["difficulty"] not in DIFFS:
        err.append(f"difficulty 不合法：{item['difficulty']}")
    if not isinstance(item["literacy"], bool):
        err.append("literacy 必須是 true／false")
    if item["status"] not in STATUS:
        err.append(f"status 不合法：{item['status']}")
    if not (item.get("review") or {}).get("converted_by"):
        err.append("review.converted_by 必填")
    if item.get("preamble"):
        check_text("preamble", item["preamble"], err, warn)
    qs = item["questions"]
    if not isinstance(qs, list) or not qs:
        err.append("questions 至少要有一小題")
        return err, warn
    if item["qtype"] != "題組" and len(qs) > 1:
        warn.append("非題組卻有多個小題")
    for i, q in enumerate(qs):
        p = f"questions[{i}]"
        for k in ("stem", "options", "answer", "solution"):
            if k not in q:
                err.append(f"{p} 缺少 {k}")
        if any(k not in q for k in ("stem", "options", "answer", "solution")):
            continue
        check_text(f"{p}.stem", q["stem"], err, warn)
        if q["solution"]:
            check_text(f"{p}.solution", q["solution"], err, warn)
        opts = q["options"]
        for j, o in enumerate(opts):
            check_text(f"{p}.options[{j}]", o, err, warn)
            if re.match(r"^\s*[\(（][A-Ea-e][\)）]", o):
                err.append(f"{p}.options[{j}] 不可含 (A) 前綴")
            if o.rstrip().endswith("。"):
                err.append(f"{p}.options[{j}] 不可以句號結尾")
        ans = q["answer"]
        if not isinstance(ans, list) or not ans:
            err.append(f"{p}.answer 必須是非空清單")
            continue
        kind = item["qtype"]
        if kind in ("單選", "多選") or (kind in ("題組", "混合") and opts):
            letters = "ABCDE"[:len(opts)]
            if not 2 <= len(opts) <= 5:
                err.append(f"{p} 選擇題選項須 2～5 個")
            if any(a not in letters for a in ans):
                err.append(f"{p}.answer 必須是選項代號 {list(letters)}")
            if kind == "單選" and len(ans) != 1:
                err.append(f"{p} 單選題答案必須恰一個")
        elif kind == "是非" and ans not in (["O"], ["X"]):
            err.append(f"{p} 是非題答案須為 O 或 X")
        elif kind == "填充":
            n_blank = q["stem"].count("【　】")
            if n_blank and n_blank != len(ans):
                err.append(f"{p} 空格 {n_blank} 個、答案 {len(ans)} 個，數量不符")
            if not n_blank:
                warn.append(f"{p} 填充題沒有 【　】 空格")
        for a in ans:
            if isinstance(a, str) and kind not in ("單選", "多選", "是非"):
                check_text(f"{p}.answer", a, err, warn)
    for f in item.get("figures") or []:
        if f.get("place") not in ("stem", "option", "solution"):
            err.append("figures.place 須為 stem／option／solution")
        try:
            import sys as _s, pathlib as _p
            _s.path.insert(0, str(_p.Path(__file__).resolve().parents[2]))
            import figures as _fig
            err += _fig.validate(f)
        except ImportError:
            pass
    return err, warn


def main(paths: list[str]) -> int:
    chapters = load_chapters()
    bad = 0
    for p in paths:
        for n, line in enumerate(Path(p).read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"{p}:{n} JSON 格式錯誤：{e}")
                bad += 1
                continue
            err, warn = check(item, chapters)
            tag = "FAIL" if err else "OK  "
            print(f"{tag} {p}:{n} {item.get('id')}")
            for e in err:
                print("     ✗", e)
            for w in warn:
                print("     ⚠", w)
            bad += bool(err)
    print(f"\n不合格 {bad} 題")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
