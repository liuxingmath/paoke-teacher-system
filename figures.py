"""結構化圖形：題庫只存「圖的資料」，預覽與匯出時當場畫成向量圖（SVG）。

目前支援：
- numberline（數線）
  spec = {
    "points": [{"label": "B", "x": -3}, {"label": "O", "x": -2.4}, {"label": "A", "x": 1}],
    "arrow": true,          # 右端箭頭（預設 true）
    "ticks": false,         # 是否畫整數刻度與數字（預設 false：只畫點，像基測題）
    "range": [-5, 5]        # 選填；不填就依點的位置自動留邊
  }
  x 只需要「相對位置」：要表達「B、O 相近、A 較遠」，給 x = -3、-2.4、1 即可，不必是真實坐標。
  label 可用 LaTeX 以外的純文字（A、B、O、P₁…），畫成斜體。

之後可依同樣方式加 coordinate（座標平面）、function（函數圖形）等。
"""
from __future__ import annotations
import base64
import html

KINDS = ("numberline",)


def validate(fig: dict) -> list[str]:
    """回傳錯誤訊息清單（空清單＝正確）。"""
    kind, spec = fig.get("kind"), fig.get("spec") or {}
    if kind is None:
        return []
    if kind not in KINDS:
        return [f"figures.kind 不支援：{kind}（目前支援 {'、'.join(KINDS)}）"]
    err = []
    pts = spec.get("points")
    if not isinstance(pts, list) or not pts:
        err.append("numberline 需要 points（至少一個點）")
    else:
        for p in pts:
            if not isinstance(p, dict) or "label" not in p or not isinstance(p.get("x"), (int, float)):
                err.append(f"numberline 的點格式錯誤：{p}（需要 label 與數字 x）")
    r = spec.get("range")
    if r is not None and not (isinstance(r, list) and len(r) == 2 and r[0] < r[1]):
        err.append("numberline.range 須為 [最小, 最大]")
    return err


def numberline_svg(spec: dict, width: int = 260, height: int = 64) -> str:
    pts = spec.get("points") or []
    xs = [float(p["x"]) for p in pts] or [0.0]
    lo, hi = spec.get("range") or (min(xs), max(xs))
    pad = max((hi - lo) * 0.18, 0.6)
    lo, hi = lo - pad, hi + pad
    x0, x1, y = 8, width - 10, height - 22
    sx = lambda v: x0 + (float(v) - lo) / (hi - lo) * (x1 - x0)  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" stroke="#111" stroke-width="1.6"/>']
    if spec.get("arrow", True):
        out.append(f'<polygon points="{x1 + 6},{y} {x1 - 4},{y - 4.5} {x1 - 4},{y + 4.5}" fill="#111"/>')
    if spec.get("ticks"):
        import math
        for v in range(math.ceil(lo), math.floor(hi) + 1):
            out.append(f'<line x1="{sx(v):.1f}" y1="{y - 4}" x2="{sx(v):.1f}" y2="{y + 4}" stroke="#111" stroke-width="1"/>')
            out.append(f'<text x="{sx(v):.1f}" y="{y + 17}" font-size="12" text-anchor="middle" fill="#111" '
                       f'font-family="Times New Roman,serif">{v}</text>')
    for p in pts:
        x = sx(p["x"])
        out.append(f'<circle cx="{x:.1f}" cy="{y}" r="3.2" fill="#111"/>')
        out.append(f'<text x="{x:.1f}" y="{y - 10}" font-size="17" text-anchor="middle" fill="#111" font-style="italic" '
                   f'font-family="Times New Roman,serif">{html.escape(str(p["label"]))}</text>')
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
