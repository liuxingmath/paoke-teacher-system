"""審查 Gemini 國一上第 1 章 50 題：依原圖重填 17 張數線（數線格式 v1.2：labels／minor／below／dot）。

輸入：output/gemini/qbank/國一上_1_gemini.jsonl（Gemini 交付，不修改）
輸出：output/claude/qbank/國一上_1_reviewed.jsonl（審查後版本，供匯入）
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
SRC = ROOT / "output" / "gemini" / "qbank" / "國一上_1_gemini.jsonl"
DST = ROOT / "output" / "claude" / "qbank" / "國一上_1_reviewed.jsonl"


def P(label, x, below=None, dot=True):
    p = {"label": label, "x": x}
    if below is not None:
        p["below"] = below
    if not dot:
        p["dot"] = False
    return p


ALL = None  # ticks=true 且不給 labels → 每個整數都標
SPECS = {  # (題號, 第幾張圖) → spec
    ("HL-JH-00385969", 1): {"ticks": False, "range": [-3400, 3400], "width": 380, "arrow": True,
                            "points": [P("夜市", -2800), P("遊樂園", -1200), P("市政府", 0), P("火車站", 1200), P("花燈公園", 2800)]},
    ("HL-JH-005e4168", 1): {"ticks": True, "range": [-4.4, 4.6], "points": []},
    ("HL-JH-005e4168", 2): {"ticks": True, "range": [-4.4, 4.6], "points": [P("", x) for x in (-2, -1, 0, 1, 2)]},
    ("HL-JH-0075a3a9", 1): {"ticks": False, "range": [-3, 3], "labels": [0],
                            "points": [P("A", -2, "a"), P("B", 2, "b")]},
    ("HL-JH-0099edc2", 1): {"ticks": True, "range": [-3.4, 3.6], "minor": [[-3, -2, 0.25], [-2, -1, 0.5], [0, 1, 1 / 3]],
                            "points": [P("A", -2.75), P("B", -1.5), P("C", 2 / 3)]},
    ("HL-JH-00af9ac3", 1): {"ticks": True, "range": [-5.4, 5.6], "minor": [[2, 3, 1 / 3]],
                            "points": [P("A", -5), P("B", 8 / 3)]},
    ("HL-JH-00b87d63", 1): {"ticks": True, "range": [-1.4, 3.6], "points": []},
    ("HL-JH-00b87d63", 2): {"ticks": True, "range": [-1.4, 3.6], "minor": [[-1, 0, 1 / 3], [2, 3, 0.1]],
                            "points": [P("A", -2 / 3, "-2/3"), P("B", 2.6, "2.6")]},
    ("HL-JH-00b91a44", 1): {"ticks": True, "range": [-3.4, 3.6], "labels": [0, 1], "points": []},
    ("HL-JH-00b91a44", 2): {"ticks": True, "range": [-3.4, 3.6], "width": 460,
                            "minor": [[-3, -2, 0.25], [-2, -1, 0.2], [1, 2, 0.1]],
                            "points": [P("D", -3), P("A", -2.25, "-2 1/4"), P("C", -1.6, "-1 3/5"), P("B", 1.9)]},
    ("HL-JH-00cc3737", 1): {"ticks": True, "range": [-7.4, 7.6], "width": 360, "points": [P("", -5), P("", 5)]},
    ("HL-JH-00da1df6", 1): {"ticks": True, "range": [-5.6, 6.6], "labels": [0, 1],
                            "points": [P("D", -5), P("B", -1), P("A", 3), P("C", 6)]},
    ("HL-JH-00daa918", 1): {"ticks": True, "range": [-4.4, 3.6], "minor": [[-2, -1, 0.1], [1, 2, 0.25]],
                            "points": [P("A", -3), P("C", -2.5, "-2 1/2"), P("B", -1.2, "-1.2"), P("D", 1.75, "1 3/4")]},
    ("HL-JH-00e17a7b", 1): {"ticks": True, "range": [-14.5, 9.5], "width": 380, "labels": [0, 1],
                            "points": [P("P", -12, "a"), P("Q", -5, "b"), P("O", 0, dot=False), P("R", 5, "c"), P("S", 8, "d")]},
    ("HL-JH-00ead73e", 1): {"ticks": True, "range": [-2.4, 2.6], "minor": [[-2, -1, 0.1], [0, 1, 0.1]],
                            "points": [P("C", -1.8), P("B", 0.7), P("A", 1.5)]},
    ("HL-JH-00f126de", 1): {"ticks": True, "range": [-3.4, 3.6], "minor": [[-2, -1, 0.25]], "points": [P("B", -1.75)]},
    ("HL-JH-00f55e6f", 1): {"ticks": 0.025, "range": [3.08, 3.24], "labels": [3.1, 3.2], "points": [P("A", 3.175)]},
}


# 題幹圖的文字說明不可寫出答案（原說明直接寫了坐標）
NOTES = {("HL-JH-00da1df6", 1): "數線只標 0、1，D、B、A、C 四點由左到右",
         ("HL-JH-00e17a7b", 1): "數線只標 0、1，點 P、Q、O、R、S 由左到右，下方分別標 a、b、c、d"}


def main() -> None:
    out, done = [], set()
    for line in SRC.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        for i, f in enumerate(item.get("figures") or [], 1):
            key = (item["id"], i)
            if key in SPECS:
                f["kind"], f["spec"] = "numberline", SPECS[key]
                if key in NOTES:
                    f["note"] = NOTES[key]
                done.add(key)
        if any((item["id"], i) in SPECS for i in range(1, 10)):
            item["review"]["notes"] = (item["review"].get("notes", "") + "｜Claude 審查：依原圖重填數線（格式 v1.2）").strip("｜")
        item["review"]["checked_by"] = "Claude（格式與抽查）"
        out.append(json.dumps(item, ensure_ascii=False))
    miss = set(SPECS) - done
    if miss:
        raise SystemExit(f"找不到這些圖：{sorted(miss)}")
    DST.parent.mkdir(parents=True, exist_ok=True)
    DST.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"已輸出 {DST}（{len(out)} 題，重填 {len(done)} 張數線）")


if __name__ == "__main__":
    main()
