"""TeXソースの受け付け。

次のどの形でも受け付けて、「相対パス → 中身」の辞書にそろえる。
  - ZIPファイル1つ（フォルダ構成をそのまま使う）
  - ファイルを複数選んだもの（main.tex, mystyle.sty, ...）
  - フォルダを選んだもの（ブラウザが送る相対パスを使う）

不要なファイル（.aux や __MACOSX など）は取り除き、危ないパスは弾く。
"""
import io
import re
import stat
import zipfile
from dataclasses import dataclass, field

MAX_FILES = 300
MAX_TOTAL_MB = 30
MAX_FILE_MB = 20
MAX_DEPTH = 8

# 自動で取り除くファイル（コンパイルで作られるもの・OSが勝手に作るもの）
JUNK_DIRS = {"__MACOSX", ".git", ".svn", "_minted"}
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
JUNK_SUFFIXES = (
    ".aux", ".log", ".out", ".toc", ".lof", ".lot", ".blg", ".fls", ".fdb_latexmk",
    ".synctex", ".synctex.gz", ".synctex(busy)", ".dvi", ".xdv", ".nav", ".snm",
    ".vrb", ".idx", ".ilg", ".ind", ".run.xml", ".bcf", ".thm", ".loe",
)
# Windows で使えない文字・制御文字
BAD_CHARS = re.compile(r'[\x00-\x1f<>:"|?*\\]')


@dataclass
class SourceResult:
    files: dict[str, bytes] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _is_junk(path: str) -> bool:
    parts = path.split("/")
    if any(p in JUNK_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    return name in JUNK_NAMES or name.startswith("._") or name.lower().endswith(JUNK_SUFFIXES)


def _clean_path(raw: str) -> str | None:
    """安全な相対パスにする。危ないパスなら None"""
    path = raw.replace("\\", "/").strip()
    if not path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or len(parts) > MAX_DEPTH:
        return None
    if any(BAD_CHARS.search(p) or p.endswith((" ", ".")) for p in parts):
        return None
    return "/".join(parts)


def _strip_common_root(files: dict[str, bytes]) -> dict[str, bytes]:
    """全部が同じフォルダの中にあれば、そのフォルダを外す（myproject/main.tex → main.tex）"""
    while files:
        tops = {p.split("/", 1)[0] for p in files}
        if len(tops) != 1 or any("/" not in p for p in files):
            break
        files = {p.split("/", 1)[1]: data for p, data in files.items()}
    return files


def _from_zip(data: bytes, result: SourceResult) -> dict[str, bytes]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        result.errors.append("ソースのZIPファイルを開けませんでした。壊れていないか確認してください。")
        return {}

    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES * 3:
        result.errors.append(f"ZIPの中のファイルが多すぎます（{len(infos)}個）。")
        return {}
    # 展開前に合計サイズを確認する（ZIP爆弾対策）
    if sum(i.file_size for i in infos) > MAX_TOTAL_MB * 3 * 1024 * 1024:
        result.errors.append(f"ZIPを展開すると大きすぎます（上限{MAX_TOTAL_MB}MB）。")
        return {}

    files = {}
    for info in infos:
        name = info.filename
        # 日本語のファイル名が化ける古い形式のZIPへの対応
        if not info.flag_bits & 0x800:
            try:
                name = name.encode("cp437").decode("cp932")
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        if stat.S_ISLNK(info.external_attr >> 16):
            result.skipped.append(name)
            continue
        if info.flag_bits & 0x1:
            result.errors.append("パスワード付きのZIPは使えません。")
            return {}
        files[name] = zf.read(info)
    return files


def process(uploads: list[tuple[str, bytes]]) -> SourceResult:
    """uploads: [(ファイル名または相対パス, 中身), ...]"""
    result = SourceResult()
    uploads = [(n, d) for n, d in uploads if n]
    if not uploads:
        return result

    zips = [u for u in uploads if u[0].lower().endswith(".zip")]
    if zips:
        if len(uploads) > 1:
            result.errors.append("ZIPファイルを使う場合は、ZIPを1つだけ選んでください。")
            return result
        raw = _from_zip(zips[0][1], result)
        if result.errors:
            return result
    else:
        raw = {}
        for name, data in uploads:
            raw[name] = data

    files = {}
    for name, data in raw.items():
        path = _clean_path(name)
        if path is None:
            result.errors.append(f"使えないファイル名があります: {name}")
            continue
        if _is_junk(path):
            result.skipped.append(path)
            continue
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            result.errors.append(f"{path} が大きすぎます（1ファイル{MAX_FILE_MB}MBまで）。")
            continue
        if path in files:
            result.errors.append(f"同じ名前のファイルが2つあります: {path}")
            continue
        files[path] = data

    if result.errors:
        return result

    files = _strip_common_root(files)

    if len(files) > MAX_FILES:
        result.errors.append(f"ソースのファイルが多すぎます（{len(files)}個、上限{MAX_FILES}個）。")
    elif sum(len(d) for d in files.values()) > MAX_TOTAL_MB * 1024 * 1024:
        result.errors.append(f"ソースの合計が大きすぎます（上限{MAX_TOTAL_MB}MB）。")
    elif files and not any(p.lower().endswith(".tex") for p in files):
        result.errors.append("ソースに .tex ファイルが入っていません。")

    result.files = files if not result.errors else {}
    return result
