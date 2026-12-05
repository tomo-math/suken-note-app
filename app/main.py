"""数研ノート 投稿アプリ

起動: uvicorn app.main:build --factory --port 8000
"""
import secrets
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from . import discord, sources, validation
from .config import Settings, load_settings
from .github import GitHubApp, GitHubError

BASE = Path(__file__).parent


def source_summary(files: dict) -> str:
    if not files:
        return "（なし）"
    names = sorted(files)
    shown = "、".join(f"`{n}`" for n in names[:20])
    more = f" ほか{len(names) - 20}件" if len(names) > 20 else ""
    return f"{len(names)}ファイル（{shown}{more}）"
templates = Jinja2Templates(directory=BASE / "templates")


def create_app(settings: Settings, gh: GitHubApp | None = None) -> Starlette:
    gh = gh or GitHubApp(settings.github_app_id, settings.github_private_key,
                         settings.github_owner, settings.github_drafts_repo)

    def render(request, name, status=200, **context):
        context.setdefault("user", request.session.get("user"))
        return templates.TemplateResponse(request, name, context, status_code=status)

    def csrf_token(request) -> str:
        if "csrf" not in request.session:
            request.session["csrf"] = secrets.token_urlsafe(32)
        return request.session["csrf"]

    async def show_form(request, status=200, errors=None, values=None):
        try:
            tags = await run_in_threadpool(gh.get_tags)
        except GitHubError as e:
            return render(request, "error.html", 502, message=str(e))
        user = request.session["user"]
        values = values or {"author": user["display_name"], "tags": []}
        return render(request, "form.html", status, tags=tags, errors=errors or [],
                      values=values, csrf=csrf_token(request), max_pdf_mb=settings.max_pdf_mb)

    # ---- ページ ----

    async def index(request: Request):
        if not request.session.get("user"):
            return render(request, "login.html")
        return await show_form(request)

    async def login(request: Request):
        state = secrets.token_urlsafe(24)
        request.session["oauth_state"] = state
        url = discord.authorize_url(settings.discord_client_id, settings.discord_redirect_uri, state)
        return RedirectResponse(url, status_code=302)

    async def callback(request: Request):
        params = request.query_params
        expected = request.session.pop("oauth_state", None)

        if params.get("error"):
            return render(request, "login.html", message="ログインがキャンセルされました。")
        if not expected or params.get("state") != expected or not params.get("code"):
            return render(request, "login.html", 400, message="ログインに失敗しました。もう一度お試しください。")

        try:
            token = await run_in_threadpool(
                discord.exchange_code, settings.discord_client_id, settings.discord_client_secret,
                settings.discord_redirect_uri, params["code"])
            member = await run_in_threadpool(
                discord.fetch_member, token, settings.discord_guild_id, settings.discord_member_role_ids)
        except discord.DiscordError as e:
            return render(request, "error.html", 502, message=str(e))

        if member is None or not member.is_member:
            return render(request, "forbidden.html", 403)

        request.session.clear()
        request.session["user"] = {
            "id": member.id,
            "username": member.username,
            "display_name": member.display_name,
        }
        return RedirectResponse("/", status_code=303)

    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=303)

    async def submit(request: Request):
        user = request.session.get("user")
        if not user:
            return RedirectResponse("/", status_code=303)

        # 送信全体の大きさ（PDF + ソース + 余裕）を先に確認する
        total_limit = (settings.max_pdf_mb + sources.MAX_TOTAL_MB + 5) * 1024 * 1024
        if int(request.headers.get("content-length") or 0) > total_limit:
            return await show_form(request, 413, ["送信するファイルの合計が大きすぎます。"])

        part_limit = (max(settings.max_pdf_mb, sources.MAX_FILE_MB, sources.MAX_TOTAL_MB) + 1) * 1024 * 1024
        try:
            form = await request.form(max_files=sources.MAX_FILES + 50, max_fields=50, max_part_size=part_limit)
        except Exception:
            return await show_form(request, 400, ["送信に失敗しました。ファイルが大きすぎるか、数が多すぎる可能性があります。"])

        if not secrets.compare_digest(str(form.get("csrf", "")), request.session.get("csrf", "")):
            return await show_form(request, 400, ["ページの有効期限が切れました。もう一度送信してください。"])

        upload = form.get("pdf")
        pdf = await upload.read() if hasattr(upload, "read") else b""
        values = {
            "title": form.get("title", ""),
            "author": form.get("author", ""),
            "summary": form.get("summary", ""),
            "tags": form.getlist("tags"),
        }

        try:
            allowed = await run_in_threadpool(gh.get_tags)
        except GitHubError as e:
            return render(request, "error.html", 502, message=str(e))

        sub = validation.validate(values["title"], values["author"], values["summary"],
                                  values["tags"], pdf, allowed, settings.max_pdf_mb)

        # TeXソース（任意）: ZIP・複数ファイル・フォルダのどれでもよい
        uploads = []
        for f in form.getlist("source"):
            if hasattr(f, "read") and f.filename:
                uploads.append((f.filename, await f.read()))
        src = sources.process(uploads)

        errors = sub.errors + src.errors
        if errors:
            return await show_form(request, 400, errors, values)

        files = {"article.pdf": sub.pdf, "meta.json": validation.meta_json(sub).encode("utf-8")}
        files.update({f"source/{path}": data for path, data in src.files.items()})

        article_id = validation.new_article_id()
        body = "\n".join([
            f"**タイトル**: {sub.title}",
            f"**著者**: {sub.author}",
            f"**タグ**: {'、'.join(sub.tags) or '（なし）'}",
            f"**紹介文**: {sub.summary or '（なし）'}",
            f"**TeXソース**: {source_summary(src.files)}",
            "",
            f"投稿者（Discord）: {user['display_name']}（@{user['username']}, ID {user['id']}）",
            "",
            "投稿アプリから自動で作成されました。内容を確認し、問題なければマージしてください。",
        ])
        try:
            await run_in_threadpool(gh.create_submission, article_id, files, f"投稿: {sub.title}", body)
        except GitHubError as e:
            return render(request, "error.html", 502, message=str(e))

        request.session["csrf"] = secrets.token_urlsafe(32)  # 二重送信防止
        request.session["done"] = {"id": article_id, "title": sub.title, "source_count": len(src.files)}
        return RedirectResponse("/done", status_code=303)

    async def done(request: Request):
        info = request.session.pop("done", None)
        if not info or not request.session.get("user"):
            return RedirectResponse("/", status_code=303)
        return render(request, "done.html", info=info)

    routes = [
        Route("/", index),
        Route("/auth/login", login),
        Route("/auth/callback", callback),
        Route("/logout", logout, methods=["POST"]),
        Route("/submit", submit, methods=["POST"]),
        Route("/done", done),
        Mount("/static", StaticFiles(directory=BASE / "static"), name="static"),
    ]
    middleware = [
        Middleware(SessionMiddleware, secret_key=settings.session_secret,
                   https_only=settings.https_only, same_site="lax", max_age=60 * 60 * 8),
    ]
    return Starlette(routes=routes, middleware=middleware)


def build() -> Starlette:
    """uvicorn app.main:build --factory で起動したときに呼ばれる"""
    return create_app(load_settings())
