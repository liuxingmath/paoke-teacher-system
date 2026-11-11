"""把本機 .streamlit/secrets.toml 的資料庫與 R2 金鑰設定成 GitHub Actions Secrets（給每日備份用）。

用法（在 teacher_system 資料夾，已用 gh 登入 liuxingmath）：
  python -X utf8 tools/set_backup_secrets.py
金鑰經由 gh 直接送到 GitHub（加密保存），不會顯示在畫面上，也不會寫進程式碼。
"""
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = "liuxingmath/paoke-teacher-system"
KEYS = ["DATABASE_URL", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"]

s = tomllib.loads((Path(__file__).resolve().parents[1] / ".streamlit" / "secrets.toml").read_text(encoding="utf-8"))
missing = [k for k in KEYS if not s.get(k)]
if missing:
    sys.exit(f"secrets.toml 缺少：{'、'.join(missing)}")
for k in KEYS:
    r = subprocess.run(["gh", "secret", "set", k, "--repo", REPO], input=str(s[k]), text=True, capture_output=True)
    print(("✅ " if r.returncode == 0 else "❌ ") + k + ("" if r.returncode == 0 else f"：{r.stderr.strip()}"))
print("完成。到 GitHub → Actions → 每日資料備份 → Run workflow 可以手動試一次。")
