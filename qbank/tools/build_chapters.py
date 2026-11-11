"""從翰林分類資料庫產生各年級章節架構 qbank/chapters.json（可重複執行，結果相同）。

用法：python -X utf8 qbank/tools/build_chapters.py
輸入：data/hanlin/jh-data.sqlite（國中）、data/hanlin/sh-data.sqlite（高中）——只含分類，不含題目內容。
輸出：qbank/chapters.json

代碼規則（題庫資料規範第 3 節）：
  年級學期 key：國一上 … 國三下、高一上 … 高三下；高二起依數A／數B、數甲／數乙分開，例：高二上A、高三上甲
  章 code：<key>/<章序>          例：國一上/1
  節 code：<key>/<章序>/<節序>    例：國一上/1/2
  知識點：節底下的名稱清單（國中才有第三層）
"""
from __future__ import annotations
import json, re, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "hanlin"
OUT = ROOT / "qbank" / "chapters.json"

# 翰林冊次 → (學制, 年級, 學期, key)
VOLUME_MAP = {
    "jh": {"第一冊": ("國中", "國一", "上", "國一上"), "第二冊": ("國中", "國一", "下", "國一下"),
           "第三冊": ("國中", "國二", "上", "國二上"), "第四冊": ("國中", "國二", "下", "國二下"),
           "第五冊": ("國中", "國三", "上", "國三上"), "第六冊": ("國中", "國三", "下", "國三下")},
    "sh": {"第一冊": ("高中", "高一", "上", "高一上"), "第二冊": ("高中", "高一", "下", "高一下"),
           "第三冊A": ("高中", "高二", "上", "高二上A"), "第三冊B": ("高中", "高二", "上", "高二上B"),
           "第四冊A": ("高中", "高二", "下", "高二下A"), "第四冊B": ("高中", "高二", "下", "高二下B"),
           "選修數學甲(上)": ("高中", "高三", "上", "高三上甲"), "選修數學甲(下)": ("高中", "高三", "下", "高三下甲"),
           "選修數學乙(上)": ("高中", "高三", "上", "高三上乙"), "選修數學乙(下)": ("高中", "高三", "下", "高三下乙")},
}
# 歷屆試題類（不屬於單一年級章節）
SPECIAL = {"jh": {"教育會考(全)": "教育會考", "基本學力測驗(全)": "基本學力測驗", "特色招生(全)": "特色招生"},
           "sh": {"歷年學測模擬試題": "歷年學測模擬試題"}}


def clean(name: str) -> str:
    """去掉「第一章_」「1-1_」「1-1 」等前綴與多餘空白。"""
    s = re.sub(r"^(第[一二三四五六七八九十0-9]+章[_ ]*|[0-9]+-[0-9]+[_ ]+)", "", name.strip())
    return s.strip(" _")


def kind_of(name: str) -> str:
    if "素養題" in name:
        return "素養專區"
    if "綜合演練" in name:
        return "綜合演練"
    return "一般"


def build() -> dict:
    out = {"spec_version": "1.0", "generated_from": "翰林題庫 115 上學期版分類資料（只含章節，不含題目）",
           "grades": [], "special": []}
    for bank in ("jh", "sh"):
        con = sqlite3.connect(f"file:{SRC / (bank + '-data.sqlite')}?mode=ro", uri=True)
        rows = con.execute('select id, name, parentId, "order", depth, volumeId from Sections').fetchall()
        kids: dict = {}
        for r in rows:
            kids.setdefault((r[5], r[2] if r[2] not in (None, "None") else None), []).append(r)
        for v in kids.values():
            v.sort(key=lambda r: r[3])
        vol_order = [v for (v,) in con.execute('select name from Volumes order by "order"')]
        for vol in vol_order:
            if vol in VOLUME_MAP[bank]:
                stage, grade, term, key = VOLUME_MAP[bank][vol]
                g = {"key": key, "stage": stage, "grade": grade, "term": term, "hanlin_volume": vol, "chapters": []}
                ci = 0
                for ch in kids.get((vol, None), []):
                    kind = kind_of(ch[1])
                    if kind == "一般":
                        ci += 1
                        ccode = f"{key}/{ci}"
                    else:
                        ccode = f"{key}/{kind}"
                    c = {"code": ccode, "no": ci if kind == "一般" else None, "name": clean(ch[1]), "kind": kind,
                         "hanlin_section_ids": [ch[0]], "sections": []}
                    si = 0
                    for se in kids.get((vol, ch[0]), []):
                        sk = kind_of(se[1])
                        if sk == "一般":
                            si += 1
                            scode = f"{ccode}/{si}"
                        else:
                            scode = f"{ccode}/{sk}"
                        c["sections"].append({"code": scode, "name": clean(se[1]), "kind": sk,
                                              "hanlin_section_ids": [se[0]],
                                              "knowledge": [{"name": clean(k[1]), "hanlin_section_id": k[0]}
                                                            for k in kids.get((vol, se[0]), [])]})
                    g["chapters"].append(c)
                out["grades"].append(g)
            elif vol in SPECIAL[bank]:
                out["special"].append({"key": SPECIAL[bank][vol], "stage": "國中" if bank == "jh" else "高中",
                                       "hanlin_volume": vol,
                                       "papers": [{"name": p[1], "hanlin_section_id": p[0]} for p in kids.get((vol, None), [])]})
        con.close()
    return out


if __name__ == "__main__":
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for g in data["grades"]:
        print(g["key"], "｜", "、".join(f"{c['code'].split('/')[-1]}.{c['name']}" for c in g["chapters"]))
    print("特殊：", [(s["key"], len(s["papers"])) for s in data["special"]])
