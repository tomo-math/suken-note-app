"""Discord でのログイン（OAuth2）と、部員ロールの確認。"""
from dataclasses import dataclass
from urllib.parse import urlencode

import requests

API = "https://discord.com/api/v10"
AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
# identify: ユーザー情報 / guilds.members.read: 指定サーバーでのロール情報
SCOPES = "identify guilds.members.read"
TIMEOUT = 10


class DiscordError(Exception):
    pass


@dataclass
class Member:
    id: str
    username: str
    display_name: str
    is_member: bool  # 投稿を許可するロールのどれかを持っているか


def authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
        "prompt": "none",
    })
    return f"{AUTHORIZE_URL}?{query}"


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str) -> str:
    """認可コードをアクセストークンに交換する"""
    res = requests.post(
        f"{API}/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        },
        auth=(client_id, client_secret),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=TIMEOUT,
    )
    if res.status_code != 200:
        raise DiscordError(f"Discord のトークン取得に失敗しました（{res.status_code}）")
    return res.json()["access_token"]


def fetch_member(access_token: str, guild_id: str, role_ids: frozenset[str]) -> Member | None:
    """数研サーバーでのメンバー情報を取得する。サーバーにいなければ None"""
    res = requests.get(
        f"{API}/users/@me/guilds/{guild_id}/member",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=TIMEOUT,
    )
    if res.status_code == 404:
        return None
    if res.status_code != 200:
        raise DiscordError(f"Discord のメンバー情報の取得に失敗しました（{res.status_code}）")

    data = res.json()
    user = data["user"]
    return Member(
        id=user["id"],
        username=user["username"],
        display_name=data.get("nick") or user.get("global_name") or user["username"],
        is_member=bool(role_ids & set(data.get("roles", []))),
    )
