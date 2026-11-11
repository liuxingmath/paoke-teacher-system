"""上傳檔案（講義回報照片、講義 PDF）的存放：本機 data/ 資料夾，或雲端 Cloudflare R2。

rel 一律是相對路徑，例如 "uploads/R2026....jpg"、"handouts/H001_v2.pdf"（與資料庫裡存的值相同）。
- put(rel, data)：存檔（照片會先壓縮，見 shrink_image）
- get(rel)：讀檔，找不到回傳 None
- local_path(rel)：需要實體檔案的地方（例如 PyMuPDF 開講義）用；R2 模式會下載到 data/cache/ 暫存
雲端主機（Streamlit Cloud）的磁碟重開就清空，所以 R2 模式下 data/cache/ 只當快取，正本永遠在 R2。
"""
from __future__ import annotations
import io
from pathlib import Path

import cloud

DATA = Path(__file__).resolve().parent / "data"
CACHE = DATA / "cache"
MAX_SIDE = 2000  # 照片最長邊（像素）


def _safe(rel: str) -> str:
    parts = [p for p in Path(rel).as_posix().split("/") if p not in ("", ".", "..")]
    return "/".join(parts)


def shrink_image(data: bytes, ext: str) -> tuple[bytes, str]:
    """手機原圖常有 3～5 MB：縮到最長邊 2000 像素、轉成 JPEG 品質 82（約 200～500 KB）。失敗就原樣保留。"""
    try:
        from PIL import Image, ImageOps
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=82, optimize=True)
        out = buf.getvalue()
        return (out, ".jpg") if len(out) < len(data) else (data, ext)
    except Exception:
        return data, ext


def put(rel: str, data: bytes) -> None:
    rel = _safe(rel)
    if cloud.r2_on():
        cloud.r2().put_object(Bucket=cloud.setting("R2_BUCKET"), Key=rel, Body=data)
        c = CACHE / rel
        if c.exists():
            c.unlink()
        return
    p = DATA / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def get(rel: str) -> bytes | None:
    rel = _safe(rel)
    if not rel:
        return None
    if cloud.r2_on():
        try:
            return cloud.r2().get_object(Bucket=cloud.setting("R2_BUCKET"), Key=rel)["Body"].read()
        except Exception:
            return None
    p = DATA / rel
    return p.read_bytes() if p.is_file() else None


def exists(rel: str) -> bool:
    rel = _safe(rel)
    if not rel:
        return False
    if cloud.r2_on():
        try:
            cloud.r2().head_object(Bucket=cloud.setting("R2_BUCKET"), Key=rel)
            return True
        except Exception:
            return False
    return (DATA / rel).is_file()


def local_path(rel: str) -> Path | None:
    rel = _safe(rel)
    if not rel:
        return None
    if not cloud.r2_on():
        p = DATA / rel
        return p if p.is_file() else None
    c = CACHE / rel
    if not c.exists():
        data = get(rel)
        if data is None:
            return None
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_bytes(data)
    return c


def list_local(folder: str) -> list[str]:
    """本機某資料夾下所有檔案的 rel（搬上 R2 用）。"""
    base = DATA / folder
    return [f"{folder}/{p.relative_to(base).as_posix()}" for p in base.rglob("*") if p.is_file()] if base.exists() else []


# ---------------- 用量（R2 檔案空間＋資料庫） ----------------
R2_FREE_GB = 10.0     # Cloudflare R2 免費額度
DB_FREE_GB = 0.5      # Neon 免費方案資料庫上限（保守以 0.5 GB 計）
WARN_RATIO = 0.8      # 用到八成就提醒


def usage() -> dict:
    """回傳 {'files': 位元組, 'files_n': 檔案數, 'db': 位元組, 'files_where', 'db_where'}；查不到的欄位為 None。"""
    out = {"files": None, "files_n": None, "db": None,
           "files_where": "Cloudflare R2" if cloud.r2_on() else "本機資料夾",
           "db_where": "Neon（雲端）" if cloud.db_url() else "本機 SQLite"}
    try:
        if cloud.r2_on():
            total = n = 0
            for page in cloud.r2().get_paginator("list_objects_v2").paginate(Bucket=cloud.setting("R2_BUCKET")):
                for o in page.get("Contents", []):
                    total += o["Size"]; n += 1
            out["files"], out["files_n"] = total, n
        else:
            fs = [p for p in DATA.rglob("*") if p.is_file() and CACHE not in p.parents and p.suffix != ".sqlite"]
            out["files"], out["files_n"] = sum(p.stat().st_size for p in fs), len(fs)
    except Exception:
        pass
    try:
        if cloud.db_url():
            import psycopg
            with psycopg.connect(cloud.db_url(), connect_timeout=10) as c:
                out["db"] = c.execute("select pg_database_size(current_database())").fetchone()[0]
        else:
            out["db"] = sum(p.stat().st_size for p in DATA.glob("*.sqlite"))
    except Exception:
        pass
    return out
