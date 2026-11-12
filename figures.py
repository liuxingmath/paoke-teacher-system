"""結構化圖形：題庫只存「圖的資料」，預覽與匯出時當場畫成向量圖（SVG）。

目前支援：
- numberline（數線）
  spec = {
    "range": [-3.5, 3.5],      # 顯示範圍（選填；不填依點的位置自動留邊）
    "ticks": true,             # 刻度：false＝不畫；true＝每 1 一格；數字＝自訂間距（例如 0.025）
    "labels": [0, 1],          # 軸下方要標的數字（選填）：數字，或 {"x": 3.1, "text": "3.1"}；
                               #   沒給 labels 且 ticks=true 時，每個刻度都標數字（舊格式相容）
    "points": [                # 點：label 標在上方、below 標在下方（例如 a、b、-2/3）；dot=false 只畫刻度不畫點
      {"label": "A", "x": -2, "below": "a"}, {"label": "O", "x": 0, "dot": false}
    ],
    "minor": [[-2, -1, 0.25]], # 局部細刻度（選填）：[起, 迄, 間距]，例如 -2～-1 分成 4 等分
    "arrow": true              # 右端箭頭（預設 true）
  }
  重點：**原圖沒標的數字不要標**（例如只標 0 和 1 的題目，標滿數字會洩漏答案）；
  原圖有等分刻度就用 ticks 數字間距畫出來（例如 3.1～3.2 四等分 → ticks: 0.025）。

之後可依同樣方式加 coordinate（座標平面）、function（函數圖形）等。
"""
from __future__ import annotations
import base64
import html
import re

KINDS = ("numberline",)


def validate(fig: dict) -> list[str]:
    """回傳錯誤訊息清單（空清單＝正確）。"""
    kind, spec = fig.get("kind"), fig.get("spec") or {}
    if kind is None:
        return []
    if kind not in KINDS:
        return [f"figures.kind 不支援：{kind}（目前支援 {'、'.join(KINDS)}）"]
    err = []
    pts = spec.get("points") or []
    if not isinstance(pts, list):
        err.append("numberline.points 須為清單")
    for p in pts:
        if not isinstance(p, dict) or not isinstance(p.get("x"), (int, float)):
            err.append(f"numberline 的點格式錯誤：{p}（需要數字 x）")
    r = spec.get("range")
    if r is not None and not (isinstance(r, list) and len(r) == 2 and r[0] < r[1]):
        err.append("numberline.range 須為 [最小, 最大]")
    tk = spec.get("ticks", False)
    if not (isinstance(tk, bool) or (isinstance(tk, (int, float)) and tk > 0)):
        err.append("numberline.ticks 須為 true／false 或正數間距（例如 0.025）")
    for lb in spec.get("labels") or []:
        if not (isinstance(lb, (int, float)) or (isinstance(lb, dict) and isinstance(lb.get("x"), (int, float)))):
            err.append(f"numberline.labels 格式錯誤：{lb}（數字，或 {{x, text}}）")
    for seg in spec.get("minor") or []:
        if not (isinstance(seg, list) and len(seg) == 3 and all(isinstance(v, (int, float)) for v in seg) and seg[0] < seg[1] and seg[2] > 0):
            err.append(f"numberline.minor 格式錯誤：{seg}（[起, 迄, 間距]）")
    if not pts and not tk and not spec.get("labels"):
        err.append("numberline 至少要有點、刻度或數字標示")
    return err


def _txt(x, y, s, size, italic=None, anchor="middle", color="#111"):
    s = str(s)
    it = italic if italic is not None else bool(re.fullmatch(r"[A-Za-z]['′]?\d*", s))  # 字母（含 A'、P1）用斜體
    style = ' font-style="italic"' if it else ""
    return (f'<text x="{x:.1f}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{color}"'
            f'{style} font-family="Times New Roman,serif">{html.escape(s)}</text>')


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def numberline_svg(spec: dict, width: int | None = None, height: int = 72) -> str:
    """數線（spec 說明見檔頭）。"""
    pts = spec.get("points") or []
    labels = [lb if isinstance(lb, dict) else {"x": lb, "text": _num(lb)} for lb in (spec.get("labels") or [])]
    tk = spec.get("ticks", False)
    xs = [float(p["x"]) for p in pts] + [float(l["x"]) for l in labels] or [0.0]
    if spec.get("range"):
        lo, hi = map(float, spec["range"])
    else:
        lo, hi = min(xs), max(xs)
        pad = max((hi - lo) * 0.12, 0.6 if not isinstance(tk, (int, float)) or isinstance(tk, bool) else tk)
        lo, hi = lo - pad, hi + pad
    width = width or int(spec.get("width") or 300)
    has_nums = bool(labels) or (tk is True and "labels" not in spec)  # 軸下方已經有數字
    below_y = 40 + (37 if has_nums else 21)  # 點下方的字：有數字時往下一行，避免重疊
    if has_nums and any(p.get("below") not in (None, "") for p in pts):
        height = max(height, 88)
    x0, x1, y = 10, width - 14, 40
    sx = lambda v: x0 + (float(v) - lo) / (hi - lo) * (x1 - x0)  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" stroke="#111" stroke-width="1.5"/>']
    if spec.get("arrow", True):
        out.append(f'<polygon points="{x1 + 8},{y} {x1 - 2},{y - 4.5} {x1 - 2},{y + 4.5}" fill="#111"/>')
    # 刻度：true＝每 1 一格；數字＝自訂間距；只畫刻度線，數字由 labels 決定（舊資料 ticks=true 且沒給 labels → 每格都標）
    if tk:
        import math
        step = 1.0 if tk is True else float(tk)
        k0, k1 = math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9)
        for k in range(k0, k1 + 1):
            v = k * step
            out.append(f'<line x1="{sx(v):.1f}" y1="{y - 5}" x2="{sx(v):.1f}" y2="{y + 5}" stroke="#111" stroke-width="1"/>')
            if tk is True and "labels" not in spec:
                out.append(_txt(sx(v), y + 20, _num(v), 13, italic=False))
    for seg in spec.get("minor") or []:  # 局部細刻度：[起, 迄, 間距]，例如 [-2, -1, 0.25]
        a, b, s = map(float, seg)
        n = round((b - a) / s)
        for k in range(1, n):
            v = a + k * s
            out.append(f'<line x1="{sx(v):.1f}" y1="{y - 3.5}" x2="{sx(v):.1f}" y2="{y + 3.5}" stroke="#111" stroke-width="0.8"/>')
    for lb in labels:
        out.append(f'<line x1="{sx(lb["x"]):.1f}" y1="{y - 5}" x2="{sx(lb["x"]):.1f}" y2="{y + 5}" stroke="#111" stroke-width="1"/>')
        out.append(_txt(sx(lb["x"]), y + 20, lb.get("text", _num(lb["x"])), 13))
    for p in pts:
        x = sx(p["x"])
        if p.get("dot", True):
            out.append(f'<circle cx="{x:.1f}" cy="{y}" r="3.3" fill="{p.get("color", "#111")}"/>')
        else:
            out.append(f'<line x1="{x:.1f}" y1="{y - 5}" x2="{x:.1f}" y2="{y + 5}" stroke="#111" stroke-width="1"/>')
        if p.get("label") not in (None, ""):
            out.append(_txt(x, y - 11, p["label"], 16))
        if p.get("below") not in (None, ""):
            out.append(_txt(x, below_y, p["below"], 14, color="#B42318" if has_nums else "#111"))
    out.append("</svg>")
    return "".join(out)


def svg(fig: dict) -> str | None:
    if fig.get("kind") == "numberline":
        return numberline_svg(fig.get("spec") or {})
    return None


def img_html(fig: dict, max_width: int = 260) -> str | None:
    """給 st.markdown(unsafe_allow_html=True) 用的 <img>。"""
    s = svg(fig)
    if not s:
        return None
    b64 = base64.b64encode(s.encode("utf-8")).decode()
    return (f'<img src="data:image/svg+xml;base64,{b64}" style="max-width:{max_width}px;width:100%;'
            f'vertical-align:middle;border-radius:4px">')
