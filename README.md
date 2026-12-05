# 数研ノート 投稿アプリ

東京理科大学 神楽坂 Ⅰ部数学研究部の「[数研ノート](https://tus1mathclub.github.io/tus1mathclub/articles.html)」に、部員が記事（PDF）を投稿するためのWebアプリです。

部員は GitHub アカウントがなくても、Discord でログインしてフォームから投稿できます。

## しくみ

```
部員 ──(Discordでログイン)──▶ 投稿アプリ
                                │ 投稿を許可するロールを確認
                                │ PDF・情報・TeXソース（任意）を受け取る
                                ▼
            tus1mathclub/articles-drafts（非公開）にプルリクエストを作成
                                │ 投稿チェック（GitHub Actions）
                                │ チェック係がマージ
                                ▼
            tus1mathclub/articles（公開）へ自動反映 → 数研ノートに掲載
```

- ログイン: Discord OAuth2（scope: `identify`, `guilds.members.read`）。数研サーバーで、`.env` の `DISCORD_MEMBER_ROLE_IDS` に指定したロールのどれかを持つ人だけが投稿できます。Discord に bot を入れる必要はありません。
- GitHub への書き込み: GitHub App のインストールトークンを使い、投稿ごとに `post/<記事ID>` ブランチを作って、PDF・`meta.json`・TeXソースを1つのコミットにまとめ、プルリクエストを作ります（Git Data API）。
- TeXソース: ZIP・複数ファイル・フォルダ選択のどれでも受け付け、`drafts/<記事ID>/source/` に構成を保ったまま保存します。`.aux` などの生成ファイルは自動で除き、危ないパスやZIP爆弾は弾きます。ソースは非公開リポジトリにだけ保存され、公開はされません。
- 承認と公開は articles-drafts 側（GitHub Actions）が担当します。このアプリが止まっていてもサイトは表示され、GitHub 上での手作業の投稿もできます。

## 構成

| パス | 内容 |
|---|---|
| `app/main.py` | ルーティング・画面 |
| `app/discord.py` | Discord ログインとロール確認 |
| `app/github.py` | GitHub App としてブランチ・PRを作成 |
| `app/validation.py` | 投稿内容のチェック |
| `app/sources.py` | TeXソースの受け付け（ZIP展開・不要ファイル除去・安全チェック） |
| `app/config.py` | `.env` からの設定読み込み |
| `app/templates/`, `app/static/` | 画面のHTML・CSS |

使用ライブラリ: Starlette, Uvicorn, Jinja2, PyJWT, requests

## 起動方法

Python 3.11 以上が必要です。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate / macOS・Linux: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # 値を書き込む
mkdir secrets          # GitHub App の .pem を secrets/github-app.pem に置く

uvicorn app.main:build --factory --port 8000
```

ブラウザで http://localhost:8000 を開きます。

## 設定（.env）

`.env.example` を参照してください。`.env` と `secrets/` は秘密の値を含むため、Git の管理対象外にしています。

## 本番環境

Ubuntu Server + Tailscale Funnel での公開手順は [DEPLOY.md](DEPLOY.md) を参照してください。
