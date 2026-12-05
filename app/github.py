"""GitHub App として articles-drafts に投稿用のブランチとプルリクエストを作る。"""
import base64
import json
import time

import jwt
import requests

API = "https://api.github.com"
TIMEOUT = 30


class GitHubError(Exception):
    pass


class GitHubApp:
    def __init__(self, app_id: str, private_key: str, owner: str, repo: str):
        self.app_id = app_id
        self.private_key = private_key
        self.owner = owner
        self.repo = repo
        self._token = None
        self._token_expires = 0.0
        self._tags_cache = None
        self._tags_cached_at = 0.0

    # ---- 認証 ----

    def _jwt(self) -> str:
        now = int(time.time())
        payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": self.app_id}
        return jwt.encode(payload, self.private_key, algorithm="RS256")

    def _installation_token(self) -> str:
        """インストールトークン（約1時間有効）を取得し、期限が近づくまで使い回す"""
        if self._token and time.time() < self._token_expires - 300:
            return self._token

        headers = self._headers(f"Bearer {self._jwt()}")
        res = requests.get(f"{API}/repos/{self.owner}/{self.repo}/installation", headers=headers, timeout=TIMEOUT)
        self._check(res, "GitHub App のインストール情報の取得")
        installation_id = res.json()["id"]

        res = requests.post(f"{API}/app/installations/{installation_id}/access_tokens", headers=headers, timeout=TIMEOUT)
        self._check(res, "GitHub App のトークン取得")
        self._token = res.json()["token"]
        self._token_expires = time.time() + 55 * 60
        return self._token

    # ---- 共通 ----

    @staticmethod
    def _headers(authorization: str) -> dict:
        return {
            "Authorization": authorization,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    @staticmethod
    def _check(res: requests.Response, action: str):
        if res.status_code >= 400:
            try:
                message = res.json().get("message", "")
            except ValueError:
                message = res.text[:200]
            raise GitHubError(f"{action}に失敗しました（{res.status_code} {message}）")

    def _request(self, method: str, path: str, action: str, **kwargs) -> dict:
        headers = self._headers(f"token {self._installation_token()}")
        url = f"{API}/repos/{self.owner}/{self.repo}{path}"
        res = requests.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs)
        self._check(res, action)
        return res.json() if res.content else {}

    # ---- 機能 ----

    def get_tags(self) -> list[str]:
        """articles-drafts の tags.json を読む（10分キャッシュ）"""
        if self._tags_cache is not None and time.time() - self._tags_cached_at < 600:
            return self._tags_cache
        data = self._request("GET", "/contents/tags.json", "タグ一覧の取得")
        self._tags_cache = json.loads(base64.b64decode(data["content"]).decode("utf-8"))
        self._tags_cached_at = time.time()
        return self._tags_cache

    def create_submission(self, article_id: str, files: dict[str, bytes],
                          pr_title: str, pr_body: str) -> str:
        """投稿用ブランチを作り、files（drafts/<記事ID>/ からの相対パス → 中身）を
        1つのコミットにまとめて置き、プルリクエストを作る。PRのURLを返す"""
        branch = f"post/{article_id}"
        folder = f"drafts/{article_id}"

        main = self._request("GET", "/git/ref/heads/main", "main ブランチの取得")
        main_sha = main["object"]["sha"]
        base_tree = self._request("GET", f"/git/commits/{main_sha}", "main のコミットの取得")["tree"]["sha"]

        tree = []
        for path, data in files.items():
            blob = self._request("POST", "/git/blobs", f"{path} のアップロード", json={
                "content": base64.b64encode(data).decode("ascii"),
                "encoding": "base64",
            })
            tree.append({"path": f"{folder}/{path}", "mode": "100644", "type": "blob", "sha": blob["sha"]})

        new_tree = self._request("POST", "/git/trees", "ファイル一覧の作成",
                                 json={"base_tree": base_tree, "tree": tree})
        commit = self._request("POST", "/git/commits", "コミットの作成", json={
            "message": f"投稿: {article_id}",
            "tree": new_tree["sha"],
            "parents": [main_sha],
        })
        self._request("POST", "/git/refs", "投稿用ブランチの作成",
                      json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]})

        pr = self._request("POST", "/pulls", "プルリクエストの作成", json={
            "title": pr_title,
            "head": branch,
            "base": "main",
            "body": pr_body,
        })
        return pr["html_url"]
