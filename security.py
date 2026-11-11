"""密碼與登入安全（只用 Python 內建函式庫，不需額外套件）。

- 密碼雜湊：PBKDF2-HMAC-SHA256、每人隨機鹽、20 萬次迭代（故意算得慢，外流也難以暴力破解）。
  格式：pbkdf2_sha256$<次數>$<鹽 hex>$<雜湊 hex>
- 舊格式（sha256(鹽:密碼)）仍可登入，登入成功時自動升級成新格式。
- 密碼規則：至少 8 碼、不可與帳號相同、不可是常見弱密碼。
- 登入失敗鎖定：連續失敗 5 次，鎖定 15 分鐘。
"""
from __future__ import annotations
import datetime, hashlib, hmac, secrets
from datetime import timedelta

ALGO, ITER = "pbkdf2_sha256", 200_000
MAX_FAIL, LOCK_MINUTES = 5, 15
WEAK = {"12345678", "123456789", "1234567890", "password", "11111111", "00000000", "abcd1234", "qwerty123", "88888888"}


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), ITER).hex()
    return f"{ALGO}${ITER}${salt}${h}"


def verify(user: dict, pw: str) -> tuple[bool, bool]:
    """回傳（是否正確, 是否需要升級雜湊格式）。"""
    stored = user.get("password_hash", "")
    if stored.startswith(ALGO + "$"):
        _, it, salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(it)).hex()
        return hmac.compare_digest(calc, h), int(it) < ITER
    legacy = hashlib.sha256(f"{user.get('salt', '')}:{pw}".encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy, stored), True


def policy_error(user_id: str, pw: str) -> str | None:
    if len(pw) < 8:
        return "密碼至少 8 碼"
    if pw.lower() == (user_id or "").lower():
        return "密碼不可與帳號相同"
    if pw.lower() in WEAK or len(set(pw)) <= 2:
        return "密碼太容易被猜到，請換一個"
    return None


def now() -> datetime.datetime:
    return datetime.datetime.now()


def locked_minutes(user: dict) -> int:
    """仍在鎖定中則回傳剩餘分鐘數（至少 1），否則 0。"""
    until = user.get("locked_until")
    if not until:
        return 0
    left = (datetime.datetime.fromisoformat(until) - now()).total_seconds()
    return max(1, int(left // 60) + 1) if left > 0 else 0


def register_failure(user: dict) -> None:
    user["failed"] = int(user.get("failed", 0)) + 1
    if user["failed"] >= MAX_FAIL:
        user["locked_until"] = (now() + datetime.timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")
        user["failed"] = 0


def register_success(user: dict, pw: str, upgrade: bool) -> None:
    user["failed"] = 0
    user.pop("locked_until", None)
    if upgrade:
        user["password_hash"] = hash_password(pw)
        user.pop("salt", None)


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def find_user(users: list, ident: str) -> dict | None:
    """以帳號或手機號碼找使用者（手機號碼只比對數字，09xx-xxx-xxx 與 09xxxxxxxx 都可）。"""
    ident = (ident or "").strip()
    u = next((x for x in users if x["user_id"] == ident), None)
    if u or len(_digits(ident)) < 8:
        return u
    d = _digits(ident)
    hits = [x for x in users if _digits((x.get("profile") or {}).get("phone", "")) == d]
    return hits[0] if len(hits) == 1 else None  # 號碼重複時不允許用號碼登入


def authenticate(uid: str, pw: str) -> tuple[dict | None, str]:
    """網頁版與 App 共用的登入：可用帳號或手機號碼；失敗鎖定、舊雜湊自動升級。回傳（使用者或 None, 錯誤訊息）。"""
    import audit
    import store
    for _ in range(3):  # 與他人同時存檔衝突時重試
        doc = store.load_users()
        u = find_user(doc["users"], uid)
        if not u or not u.get("active", True):
            audit.log(uid, "登入失敗", "", "帳號不存在或已停用")
            return None, "帳號或密碼錯誤，或帳號已停用"
        store.set_actor(doc, u["user_id"])
        left = locked_minutes(u)
        if left:
            return None, f"登入失敗次數過多，請 {left} 分鐘後再試"
        ok, upgrade = verify(u, pw)
        if ok:
            register_success(u, pw, upgrade)
        else:
            register_failure(u)
        try:
            store.save_users(doc)
        except store.Conflict:
            continue
        if ok:
            audit.log(u["user_id"], "登入", "", "以手機號碼登入" if uid.strip() != u["user_id"] else "")
            return u, ""
        audit.log(u["user_id"], "登入失敗", "", "密碼錯誤")
        if locked_minutes(u):
            return None, f"登入失敗 {MAX_FAIL} 次，帳號鎖定 {LOCK_MINUTES} 分鐘"
        return None, "帳號或密碼錯誤，或帳號已停用"
    return None, "系統忙碌，請再試一次"


def request_reset(ident: str) -> str:
    """忘記密碼：通知系統管理員重設。不論帳號是否存在都回同樣訊息（避免被用來猜帳號）；同一人 1 小時內只送一次。"""
    import audit
    import store
    msg = "已通知管理員，請等候管理員重設密碼後與您聯絡。"
    users_doc = store.load_users()
    u = find_user(users_doc["users"], ident)
    if not u or not u.get("active", True):
        audit.log(ident, "忘記密碼申請", "", "帳號不存在")
        return msg
    sch = store.set_actor(store.load_school(), u["user_id"])
    reqs = sch.setdefault("pw_requests", [])
    recent = (now() - timedelta(hours=1)).isoformat(timespec="seconds")
    if any(r["user_id"] == u["user_id"] and r["status"] == "待處理" and r["ts"] > recent for r in reqs):
        return msg
    ts = now().isoformat(timespec="seconds")
    reqs.append({"id": store.uid("W"), "user_id": u["user_id"], "ts": ts, "status": "待處理"})
    from perms import has
    for a in users_doc["users"]:
        if a.get("active", True) and has(a, "perm_admin"):
            sch.setdefault("notifs", []).append({"id": store.uid("N"), "user_id": a["user_id"], "ts": ts,
                                                 "title": "忘記密碼申請", "body": f"{u['name']}（{u['user_id']}）申請重設密碼",
                                                 "page": "🔐 系統管理（權限）", "read": False})
    try:
        store.save_school(sch)
    except store.Conflict:
        pass
    return msg


def set_password(user: dict, pw: str, must_change: bool) -> None:
    user["password_hash"] = hash_password(pw)
    user.pop("salt", None)
    user["must_change"] = must_change
    user["failed"] = 0
    user.pop("locked_until", None)


# ---------------- 記住登入（重新整理、切 App 回來不用再登入） ----------------
SESSION_DAYS = 30
COOKIE = "ts_session"


def _h(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def create_session(user: dict) -> str:
    """登入成功時建立一組隨機憑證；資料庫只存雜湊，瀏覽器 cookie 存原文。每人最多保留 5 台裝置。"""
    tok = secrets.token_urlsafe(32)
    exp = (now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    keep = [s for s in user.get("sessions", []) if s["exp"] > now().isoformat()][-4:]
    user["sessions"] = keep + [{"h": _h(tok), "exp": exp}]
    return tok


def resolve_session(users: list, tok: str) -> dict | None:
    if not tok:
        return None
    h, t = _h(tok), now().isoformat()
    for u in users:
        if u.get("active", True) and any(hmac.compare_digest(s["h"], h) and s["exp"] > t for s in u.get("sessions", [])):
            return u
    return None


def revoke_session(user: dict, tok: str) -> None:
    user["sessions"] = [s for s in user.get("sessions", []) if s["h"] != _h(tok or "")]
