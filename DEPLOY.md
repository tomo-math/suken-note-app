# 本番環境へのデプロイ（Ubuntu Server + Tailscale Funnel）

自宅などの Ubuntu Server で投稿アプリを動かし、Tailscale Funnel で `https://<サーバー名>.<tailnet名>.ts.net` として公開する手順です。
ルーターのポート開放は不要です。

以下のコマンドは、Ubuntu Server に SSH でログインして実行します（`<...>` は自分の値に置き換える）。

## 1. パッケージの準備

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git python3-venv
```

## 2. Tailscale を入れて Funnel を有効にする

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

表示されたURLをブラウザで開き、Tailscale にログインします（初回はアカウント作成）。

```bash
sudo tailscale funnel --bg localhost:8000
```

初回は Funnel を有効にするためのURLが表示されるので、ブラウザで開いて許可します。
許可したら同じコマンドをもう一度実行し、次のコマンドで公開URLを確認します。

```bash
tailscale funnel status
```

`https://<サーバー名>.<tailnet名>.ts.net` の形のURLが表示されます。以下ではこれを `<公開URL>` と書きます。
（アプリを起動するまではアクセスしてもエラーになります）

## 3. アプリ専用ユーザーとコードの配置

```bash
sudo adduser --system --group --home /opt/suken-note-app sukennote
sudo -u sukennote git clone https://github.com/<GitHubユーザー名>/suken-note-app.git /opt/suken-note-app/src
sudo -u sukennote python3 -m venv /opt/suken-note-app/src/.venv
sudo -u sukennote /opt/suken-note-app/src/.venv/bin/pip install -r /opt/suken-note-app/src/requirements.txt
```

`/opt/suken-note-app` は `sukennote` ユーザー専用のフォルダなので、自分のユーザーでは `cd` や `ls` ができません（`Permission denied` になるのは正常です）。中身を見るときは `sudo ls /opt/suken-note-app/src` のように `sudo` を付けてください。

## 4. 設定ファイルと鍵を置く

手元の PC（PowerShell）から、`.env` と GitHub App の鍵をサーバーに送ります。

```powershell
scp .env <サーバーのユーザー名>@<サーバーのIP>:/tmp/suken.env
scp secrets\github-app.pem <サーバーのユーザー名>@<サーバーのIP>:/tmp/github-app.pem
```

サーバー側で、専用ユーザーだけが読める場所に移します。

```bash
sudo install -o sukennote -g sukennote -m 600 /tmp/suken.env /opt/suken-note-app/src/.env
sudo install -d -o sukennote -g sukennote -m 700 /opt/suken-note-app/src/secrets
sudo install -o sukennote -g sukennote -m 600 /tmp/github-app.pem /opt/suken-note-app/src/secrets/github-app.pem
rm /tmp/suken.env /tmp/github-app.pem
```

本番用に `.env` を書き換えます。

```bash
sudo -u sukennote nano /opt/suken-note-app/src/.env
```

| 項目 | 本番の値 |
|---|---|
| `DISCORD_REDIRECT_URI` | `<公開URL>/auth/callback` |
| `HTTPS_ONLY` | `true` |
| `SESSION_SECRET` | 新しく作った値（`python3 -c "import secrets; print(secrets.token_urlsafe(48))"`） |

nano は Ctrl+O → Enter で保存、Ctrl+X で終了します。

## 5. Discord にリダイレクトURLを追加

Discord Developer Portal → アプリ → OAuth2 → Redirects に `<公開URL>/auth/callback` を追加して保存します。

## 6. 自動起動の設定（systemd）

```bash
sudo cp /opt/suken-note-app/src/deploy/suken-note-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now suken-note-app
systemctl status suken-note-app
```

`active (running)` と表示されれば起動しています。ログは次で見られます。

```bash
journalctl -u suken-note-app -f
```

## 7. ファイアウォール

外からの接続は SSH だけ許可します（Funnel は外からの接続を必要としません）。

```bash
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status
```

同じサーバーで他のサービス（例: Minecraft サーバー 25565番）を外部に公開している場合は、`sudo ufw enable` の前にそのポートも許可してください（例: `sudo ufw allow 25565/tcp`）。

## 8. 動作確認

スマホのモバイル回線などから `<公開URL>` を開き、Discord でログインしてテスト投稿します。
テストのプルリクエストはマージせずに Close してください。

## 更新のしかた

GitHub にコードを push したあと、サーバーで次を実行します。

```bash
sudo -u sukennote git -C /opt/suken-note-app/src pull
sudo -u sukennote /opt/suken-note-app/src/.venv/bin/pip install -r /opt/suken-note-app/src/requirements.txt
sudo systemctl restart suken-note-app
```

## 止める・公開をやめる

```bash
sudo systemctl stop suken-note-app             # アプリを止める
sudo tailscale funnel --bg localhost:8000 off  # 公開をやめる
```
