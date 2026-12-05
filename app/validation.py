"""投稿内容のチェック（articles-drafts の scripts/drafts.py と同じルール）"""
import datetime
import json
import secrets
from dataclasses import dataclass, field

JST = datetime.timezone(datetime.timedelta(hours=9))
MAX_TITLE = 100
MAX_AUTHOR = 50
MAX_SUMMARY = 300


@dataclass
class Submission:
    title: str
    author: str
    summary: str
    tags: list[str]
    pdf: bytes
    errors: list[str] = field(default_factory=list)


def validate(title, author, summary, tags, pdf, allowed_tags, max_pdf_mb) -> Submission:
    s = Submission(
        title=(title or "").strip(),
        author=(author or "").strip(),
        summary=(summary or "").strip(),
        tags=[t for t in tags if t],
        pdf=pdf or b"",
    )
    if not s.title:
        s.errors.append("タイトルを入力してください。")
    elif len(s.title) > MAX_TITLE:
        s.errors.append(f"タイトルは{MAX_TITLE}文字以内にしてください。")
    if not s.author:
        s.errors.append("著者名を入力してください。")
    elif len(s.author) > MAX_AUTHOR:
        s.errors.append(f"著者名は{MAX_AUTHOR}文字以内にしてください。")
    if len(s.summary) > MAX_SUMMARY:
        s.errors.append(f"紹介文は{MAX_SUMMARY}文字以内にしてください。")
    unknown = [t for t in s.tags if t not in allowed_tags]
    if unknown:
        s.errors.append("使えないタグが選ばれています: " + "、".join(unknown))
    if not s.pdf:
        s.errors.append("PDFファイルを選んでください。")
    elif not s.pdf.startswith(b"%PDF-"):
        s.errors.append("選ばれたファイルがPDFではないようです。")
    elif len(s.pdf) > max_pdf_mb * 1024 * 1024:
        s.errors.append(f"PDFは{max_pdf_mb}MB以下にしてください。")
    return s


def new_article_id() -> str:
    """記事ID（例: 20261205-a1b2c3）"""
    return datetime.datetime.now(JST).strftime("%Y%m%d") + "-" + secrets.token_hex(3)


def meta_json(s: Submission) -> str:
    meta = {"title": s.title, "author": s.author}
    if s.summary:
        meta["summary"] = s.summary
    meta["tags"] = s.tags
    return json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
