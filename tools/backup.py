"""跑課教師系統：自動備份、檢查、還原。

用法：
  python -X utf8 tools/backup.py backup            # 備份（排程每天執行這個）
  python -X utf8 tools/backup.py verify [檔案]      # 檢查備份能否解密、資料庫是否完整（預設最新一份）
  python -X utf8 tools/backup.py restore <檔案>     # 還原到 data/restore_<時間>/（不動正在用的資料）
  python -X utf8 tools/backup.py restore <檔案> --apply   # 直接取代正在用的資料（請先停止系統；舊資料另存）
  python -X utf8 tools/backup.py list              # 列出各地點的備份

做了什麼：
  1. 用 SQLite 內建的安全備份方式複製 data/system.sqlite 與 data/qbank.sqlite（系統運作中也不會複製到一半的資料）
  2. 壓縮成一個檔案，並以「備份密語」加密（AES，經 scrypt 金鑰衍生）→ 副檔名 .tsbk
  3. 存到本機 data/backups/，再複製到設定檔列出的每個地點（外接硬碟、雲端硬碟同步資料夾…）
  4. 每個地點各自保留：最近 N 天每天一份＋最近 M 週每週一份，較舊的自動刪除

設定檔：data/backup_config.json（第一次執行會產生範本）
備份密語：環境變數 TS_BACKUP_PASSPHRASE，或設定檔 passphrase_file 指向的檔案（放在備份地點以外）。
⚠ 密語遺失＝備份無法解密。請另外記在密碼管理器或紙本，不要只存在這台電腦。
"""
from __future__ import annotations
import base64, datetime, io, json, os, shutil, sqlite3, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CONFIG = DATA / "backup_config.json"
DBS = ["system.sqlite", "qbank.sqlite", "audit.sqlite"]
FOLDERS = ["uploads", "handouts"]  # 照片、講義 PDF（handout_pages 是可重建的快取，不備份）
MAGIC = b"TSBK1"
EXT = ".tsbk"

DEFAULT_CONFIG = {
    "local_dir": "data/backups",
    "destinations": [],  # 例：["E:/跑課系統備份", "G:/我的雲端硬碟/跑課系統備份"]
    "keep_daily": 7,
    "keep_weekly": 4,
    "passphrase_env": "TS_BACKUP_PASSPHRASE",
    "passphrase_file": "",
}


# ---------------- 設定與密語 ----------------
def load_config() -> dict:
    if not CONFIG.exists():
        DATA.mkdir(exist_ok=True)
        CONFIG.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已建立設定檔範本：{CONFIG}（請填入 destinations）")
    return {**DEFAULT_CONFIG, **json.loads(CONFIG.read_text(encoding="utf-8"))}


def passphrase(cfg: dict) -> bytes:
    p = os.environ.get(cfg["passphrase_env"], "")
    if not p and cfg.get("passphrase_file"):
        p = Path(cfg["passphrase_file"]).read_text(encoding="utf-8").strip()
    if len(p) < 12:
        raise SystemExit(f"找不到備份密語或太短（至少 12 字）。請設定環境變數 {cfg['passphrase_env']} 或 passphrase_file。")
    return p.encode("utf-8")


# ---------------- 加密（cryptography：Fernet = AES-128-CBC + HMAC-SHA256） ----------------
def _key(pw: bytes, salt: bytes) -> bytes:
    import hashlib
    return base64.urlsafe_b64encode(hashlib.scrypt(pw, salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32))


def encrypt(raw: bytes, pw: bytes) -> bytes:
    from cryptography.fernet import Fernet
    salt = os.urandom(16)
    return MAGIC + salt + Fernet(_key(pw, salt)).encrypt(raw)


def decrypt(blob: bytes, pw: bytes) -> bytes:
    from cryptography.fernet import Fernet, InvalidToken
    if not blob.startswith(MAGIC):
        raise SystemExit("不是本系統的備份檔")
    salt, token = blob[len(MAGIC):len(MAGIC) + 16], blob[len(MAGIC) + 16:]
    try:
        return Fernet(_key(pw, salt)).decrypt(token)
    except InvalidToken:
        raise SystemExit("解密失敗：備份密語不正確，或檔案已損壞")


# ---------------- 備份 ----------------
def snapshot_zip() -> bytes:
    """以 SQLite backup API 取得一致的快照，壓成 zip（記憶體中）。"""
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        manifest = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "files": {}}
        for name in DBS:
            src = DATA / name
            if not src.exists():
                continue
            dst = Path(td) / name
            s, d = sqlite3.connect(src), sqlite3.connect(dst)
            with d:
                s.backup(d)
            s.close(); d.close()
            z.write(dst, name)
            manifest["files"][name] = dst.stat().st_size
        for folder in FOLDERS:
            up = DATA / folder
            if up.exists():
                files = [f for f in sorted(up.iterdir()) if f.is_file()]
                for f in files:
                    z.write(f, f"{folder}/{f.name}")
                manifest[folder] = len(files)
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    return buf.getvalue()


def stamp_of(p: Path) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(p.stem.removeprefix("ts_backup_"), "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def rotate(folder: Path, keep_daily: int, keep_weekly: int) -> list[Path]:
    """保留最近 keep_daily 天每天最新一份，與最近 keep_weekly 週每週最新一份；回傳刪除的檔案。"""
    files = sorted((p for p in folder.glob(f"ts_backup_*{EXT}") if stamp_of(p)), key=stamp_of, reverse=True)
    keep, days, weeks = set(), [], []
    for p in files:
        t = stamp_of(p)
        d, w = t.date(), tuple(t.isocalendar()[:2])
        if d not in days and len(days) < keep_daily:
            days.append(d); keep.add(p)
        if w not in weeks and len(weeks) < keep_weekly:
            weeks.append(w); keep.add(p)
    removed = [p for p in files if p not in keep]
    for p in removed:
        p.unlink()
    return removed


def do_backup(now: datetime.datetime | None = None) -> Path:
    cfg = load_config()
    pw = passphrase(cfg)
    now = now or datetime.datetime.now()
    blob = encrypt(snapshot_zip(), pw)
    name = f"ts_backup_{now:%Y%m%d_%H%M%S}{EXT}"
    local = (ROOT / cfg["local_dir"]) if not Path(cfg["local_dir"]).is_absolute() else Path(cfg["local_dir"])
    local.mkdir(parents=True, exist_ok=True)
    out = local / name
    out.write_bytes(blob)
    report = [f"{now:%Y-%m-%d %H:%M:%S} 備份 {name}（{len(blob):,} bytes）"]
    for folder in [local] + [Path(d) for d in cfg["destinations"]]:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if folder != local:
                shutil.copy2(out, folder / name)
            removed = rotate(folder, cfg["keep_daily"], cfg["keep_weekly"])
            report.append(f"  ✔ {folder}" + (f"（清除舊備份 {len(removed)} 份）" if removed else ""))
        except OSError as e:  # 外接硬碟沒插、雲端資料夾不存在：記錄後繼續，不中斷
            report.append(f"  ✘ {folder}：{e}")
    log = DATA / "backup_log.txt"
    with open(log, "a", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    print("\n".join(report))
    return out


# ---------------- 檢查與還原 ----------------
def latest() -> Path:
    cfg = load_config()
    local = ROOT / cfg["local_dir"]
    files = sorted(local.glob(f"ts_backup_*{EXT}"), key=lambda p: stamp_of(p) or datetime.datetime.min)
    if not files:
        raise SystemExit("找不到備份")
    return files[-1]


def unpack(path: Path, dest: Path) -> dict:
    cfg = load_config()
    raw = decrypt(path.read_bytes(), passphrase(cfg))
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        z.extractall(dest)
    result = {}
    for name in DBS:
        p = dest / name
        if p.exists():
            con = sqlite3.connect(p)
            ok = con.execute("pragma integrity_check").fetchone()[0]
            tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
            counts = {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
            con.close()
            result[name] = {"integrity": ok, "rows": counts}
    return result


def do_verify(path: Path) -> bool:
    with tempfile.TemporaryDirectory() as td:
        res = unpack(path, Path(td))
    good = bool(res) and all(v["integrity"] == "ok" for v in res.values())
    print(f"{'✔' if good else '✘'} {path.name}")
    for k, v in res.items():
        print(f"   {k}：完整性 {v['integrity']}，資料表筆數 {v['rows']}")
    return good


def do_restore(path: Path, apply: bool) -> Path:
    t = f"{datetime.datetime.now():%Y%m%d_%H%M%S}"
    dest = DATA / f"restore_{t}"
    res = unpack(path, dest)
    print(f"已還原到 {dest}：{ {k: v['integrity'] for k, v in res.items()} }")
    if apply:
        keep = DATA / f"before_restore_{t}"
        keep.mkdir()
        for name in DBS:
            for suffix in ("", "-wal", "-shm"):
                cur = DATA / (name + suffix)
                if cur.exists():
                    shutil.move(str(cur), keep / cur.name)
            if (dest / name).exists():
                shutil.copy2(dest / name, DATA / name)
        for folder in FOLDERS:
            if (dest / folder).exists():
                if (DATA / folder).exists():
                    shutil.move(str(DATA / folder), keep / folder)
                shutil.copytree(dest / folder, DATA / folder)
        print(f"已取代正在使用的資料；原本的資料另存在 {keep}")
    return dest


def do_list() -> None:
    cfg = load_config()
    for folder in [ROOT / cfg["local_dir"]] + [Path(d) for d in cfg["destinations"]]:
        files = sorted(folder.glob(f"ts_backup_*{EXT}")) if folder.exists() else []
        print(f"{folder}：{len(files)} 份" + (f"，最新 {files[-1].name}" if files else "（無或無法存取）"))


if __name__ == "__main__":
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    if cmd == "backup":
        do_backup()
    elif cmd == "verify":
        sys.exit(0 if do_verify(Path(args[1]) if len(args) > 1 else latest()) else 1)
    elif cmd == "restore" and len(args) > 1:
        do_restore(Path(args[1]), apply="--apply" in args)
    elif cmd == "list":
        do_list()
    else:
        print(__doc__)
