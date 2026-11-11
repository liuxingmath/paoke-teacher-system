"""產生示範講義 PDF（國一數學 第一次段考範圍，2 頁，內容為示意），並發布為該講義的 v1。
用法：python -X utf8 tools/make_demo_handout.py
"""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def build_pdf() -> bytes:
    import pymupdf
    font = next((str(p) for p in (Path("C:/Windows/Fonts/msjh.ttc"), Path("C:/Windows/Fonts/mingliu.ttc")) if p.exists()), None)
    doc = pymupdf.open()
    pages = [
        ("國一數學｜第一次段考範圍講義（示範）", [
            "一、正數與負數",
            "1. 以 80 分為基準，84 分記為 +4 分，則 75 分記為 -5 分。",
            "2. 數線上，原點右邊的數為正數，左邊的數為負數。",
            "",
            "二、絕對值",
            "1. 一個數在數線上與原點的距離，稱為這個數的絕對值。",
            "2. |-3| = 3，|0| = 0。",
            "",
            "例題 1　比較 -2、3又1/2、4.6、-1/3 的大小。",
            "答：-2 < -1/3 < 3又1/2 < 4.6",
        ]),
        ("練習題", [
            "1. 絕對值不大於 7 的整數有幾個？",
            "2. 若 |a| < |b|，在數線上 A、B、O 的位置可能為何？",
            "3. 甲的相反數等於甲本身，則甲 = ？",
            "",
            "（本頁為示意內容，正式講義待建檔）",
        ]),
    ]
    for title, lines in pages:
        p = doc.new_page(width=595, height=842)  # A4
        kw = {"fontname": "cjk", "fontfile": font} if font else {"fontname": "china-t"}
        p.insert_text((60, 80), title, fontsize=20, **kw)
        y = 130
        for ln in lines:
            p.insert_text((60, y), ln, fontsize=13, **kw)
            y += 28
    return doc.tobytes()


if __name__ == "__main__":
    import services
    import store
    sch = store.set_actor(store.load_school(), "admin")
    h = next(x for x in sch["handouts"] if x["grade"] == "國一" and x["segment"] == 1)
    if h.get("file"):
        print("已有電子檔，略過：", h["title"], h.get("version"))
    else:
        ver = services.save_handout_version(sch, h["id"], build_pdf(), "示範講義（內容為示意）", "admin", [])
        store.save_school(sch)
        print("已發布：", h["title"], ver)

