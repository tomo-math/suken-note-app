"""設定の読み込み。値は .env ファイル（または環境変数）から読む。"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"環境変数 {name} が設定されていません（.env を確認してください）")
    return value


@dataclass(frozen=True)
class Settings:
    # Discord
    discord_client_id: str
    discord_client_secret: str
    discord_redirect_uri: str
    discord_guild_id: str
    discord_member_role_ids: frozenset[str]
    # GitHub App
    github_app_id: str
    github_private_key: str
    github_owner: str
    github_drafts_repo: str
    # アプリ
    session_secret: str
    https_only: bool
    max_pdf_mb: int


def _role_ids() -> frozenset[str]:
    """投稿を許可するロールID（カンマ区切りで複数指定できる）"""
    raw = os.environ.get("DISCORD_MEMBER_ROLE_IDS") or os.environ.get("DISCORD_MEMBER_ROLE_ID", "")
    ids = frozenset(r.strip() for r in raw.split(",") if r.strip())
    if not ids:
        raise RuntimeError("環境変数 DISCORD_MEMBER_ROLE_IDS が設定されていません（.env を確認してください）")
    return ids


def load_settings() -> Settings:
    key_path = Path(_require("GITHUB_APP_PRIVATE_KEY_PATH"))
    if not key_path.is_file():
        raise RuntimeError(f"GitHub App の秘密鍵が見つかりません: {key_path}")

    return Settings(
        discord_client_id=_require("DISCORD_CLIENT_ID"),
        discord_client_secret=_require("DISCORD_CLIENT_SECRET"),
        discord_redirect_uri=_require("DISCORD_REDIRECT_URI"),
        discord_guild_id=_require("DISCORD_GUILD_ID"),
        discord_member_role_ids=_role_ids(),
        github_app_id=_require("GITHUB_APP_ID"),
        github_private_key=key_path.read_text(encoding="utf-8"),
        github_owner=os.environ.get("GITHUB_OWNER", "tus1mathclub"),
        github_drafts_repo=os.environ.get("GITHUB_DRAFTS_REPO", "articles-drafts"),
        session_secret=_require("SESSION_SECRET"),
        https_only=os.environ.get("HTTPS_ONLY", "false").lower() == "true",
        max_pdf_mb=int(os.environ.get("MAX_PDF_MB", "30")),
    )
