"""雲端模式設定：資料庫（PostgreSQL，例如 Neon／Supabase）與檔案空間（Cloudflare R2）。

沒有設定時一律用本機模式（data/*.sqlite、data/ 資料夾），在家測試不需要任何帳號。

設定來源（先找環境變數，再找 Streamlit 的 secrets.toml／Streamlit Cloud 的 Secrets）：
  DATABASE_URL          postgresql://使用者:密碼@主機/資料庫?sslmode=require
  R2_ACCOUNT_ID         Cloudflare 帳戶 ID
  R2_ACCESS_KEY_ID      R2 API 權杖的 Access Key ID
  R2_SECRET_ACCESS_KEY  R2 API 權杖的 Secret Access Key
  R2_BUCKET             儲存桶名稱
  R2_ENDPOINT           （選填，測試用）自訂端點，預設 https://<帳戶ID>.r2.cloudflarestorage.com
"""
from __future__ import annotations
import os
from functools import lru_cache


def setting(name: str) -> str:
    if os.environ.get("PAOKE_FORCE_LOCAL") == "1":  # 測試專用：強制本機模式，絕不碰雲端正式資料
        return ""
    v = os.environ.get(name, "")
    if v:
        return v
    try:
        import streamlit as st
        return str(st.secrets.get(name, "") or "")
    except Exception:  # 沒有 secrets.toml 或不在 Streamlit 裡
        return ""


def db_url() -> str:
    return setting("DATABASE_URL")


def r2_on() -> bool:
    return bool(setting("R2_BUCKET") and setting("R2_ACCESS_KEY_ID"))


def mode() -> str:
    return f"資料庫：{'雲端 PostgreSQL' if db_url() else '本機 SQLite'}；檔案：{'Cloudflare R2' if r2_on() else '本機資料夾'}"


@lru_cache(maxsize=1)
def r2():
    import boto3
    from botocore.config import Config
    endpoint = setting("R2_ENDPOINT") or f"https://{setting('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com"
    return boto3.client("s3", endpoint_url=endpoint, region_name="auto",
                        aws_access_key_id=setting("R2_ACCESS_KEY_ID"),
                        aws_secret_access_key=setting("R2_SECRET_ACCESS_KEY"),
                        config=Config(signature_version="s3v4", retries={"max_attempts": 3}))
