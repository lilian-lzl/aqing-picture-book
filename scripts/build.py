"""Build a standalone picture book from a local UTF-8 manifest and illustrations."""
import argparse
import base64
import json
import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def word(obj, key):
    value = obj.get(key)
    check(isinstance(value, str) and value.strip(), f"{key} 需要非空文本")
    return value


def build(src, out, voice="auto"):
    if voice not in ("scripts","prepare"):
        check(out is not None and out.suffix.lower()==".html", "请指定 HTML 输出路径")
        target = out.resolve().parent
        check(not (target.name == '绘本' and (target.parent / '绘本目录.json').is_file()),
              '请在制作目录生成待验成品，终验合格后自动写入原书架')
        check(out.parent.is_dir() and not out.exists(), "输出目录不存在或目标文件已存在")
    book = json.loads(src.read_text(encoding="utf-8-sig"))
    check(isinstance(book, dict), "请使用 JSON 对象")
    title = word(book, "title")
    kind = word(book, "kind")
    check(kind in ("poem", "story", "classical"), "kind 支持 poem、classical 或 story")
    poem = kind in ("poem", "classical")
    reading_only = book.get("readingOnly", False)
    check(isinstance(reading_only, bool), "readingOnly 必须为 true 或 false")
    if kind == "poem":
        word(book, "author")
    for key in ("author", "era", "brand", "category"):
        if key in book:
            word(book, key)
    pages = book.get("pages")
    check(isinstance(pages, list) and pages, "缺少 pages")
    sys.dont_write_bytecode = True
    from edge_voice import parse_lines, reading_profile
    rate,default_py = reading_profile(book)
    requested_py = book.get("pinyinDefault", default_py)
    check(type(requested_py) is bool, "pinyinDefault 必须为 true 或 false")
    if "age" in book or "ageGroup" in book:
        book["readingRate"] = 1 + rate/100
    else:
        book.pop("readingRate", None)
    check(all(isinstance(page,dict) for page in pages), "pages 中每项须为对象")
    check(type(book.get("verbatim",False)) is bool, "verbatim 必须为 true 或 false")
    strict = kind == "classical" or book.get("verbatim") or "sourceText" in book
    if strict:
        reference = word(book, "sourceText")
        expected = re.sub(r"\s+", "", reference)
        actual = re.sub(r"\s+", "", "".join(word(p,"text") for p in pages))
        if expected != actual:
            at = next((i for i,(a,b) in enumerate(zip(expected,actual)) if a != b),
                      min(len(expected),len(actual)))
            raise ValueError(f"原文第 {at+1} 个非空白字符不一致，底本为「{expected[at:at+1] or '结束'}」，分镜为「{actual[at:at+1] or '结束'}」。请核对底本。")
        book.pop("sourceText")
        book["verbatim"] = True
    marked = {} if strict else parse_lines(book)
    if poem and reading_only:
        for page in pages:
            page.pop("note", None)
            page.pop("notePy", None)
    if poem:
        check(all("note" in p for p in pages) or all("note" not in p for p in pages),
              "读后讲解请逐页填写 note，或全部省略以只读原文")
    notes = poem and "note" in pages[0]
    if poem and not notes:
        for page in pages:
            page.pop("notePy", None)
    note_pinyin = []
    if marked and voice not in ("auto","edge","browser"):
        raise ValueError("多角色旁白请使用 edge 或 browser 模式")
    book.pop("voiceLabel", None)
    data, indexes = [], {}

    def asset(name):
        pos = re.fullmatch(r"(.+?)#([1-4])", name)
        file = Path(pos[1] if pos else name)
        check(not file.is_absolute(), "图片请使用项目内的相对路径")
        path = (src.parent / file).resolve()
        check(src.parent in path.parents and path.is_file(), f"图片缺失或超出项目目录 {name}")
        if path not in indexes:
            raw = path.read_bytes()
            mime = ("png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else
                    "jpeg" if raw.startswith(b"\xff\xd8\xff") else
                    "webp" if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP" else "")
            check(mime, f"请使用 PNG、JPEG 或 WebP 文件 {name}")
            indexes[path] = len(data)
            data.append("data:image/" + mime + ";base64," + base64.b64encode(raw).decode("ascii"))
        return [indexes[path], int(pos[2]) if pos else 0]

    book["cover"] = asset(word(book, "cover"))
    check(not book["cover"][1], "封面请使用独立图片")
    pinyin = []
    for i, page in enumerate(pages, 1):
        check(isinstance(page, dict), f"第 {i} 页格式错误")
        page["art"] = asset(word(page, "art"))
        word(page, "alt")
        for key, py in ([("text", "py"), ("note", "notePy")] if notes else [("text", "py")]):
            text = word(page, key)
            (pinyin if key=="text" else note_pinyin).append(bool(page.get(py)))
            if page.get(py):
                length = len(re.findall(r"[\u3400-\u9fff]", text))
                check(len(word(page, py).split()) == length, f"第 {i} 页 {py} 应有 {length} 个音节")
        if reading_only:
            for field in ("choices", "stages", "order"):
                page.pop(field, None)
        types = [k for k in ("choices", "stages", "order") if k in page]
        check(len(types) <= 1 and not (types and poem), f"第 {i} 页互动冲突，诗词只在读后互动")
        for key in types:
            items = page[key]
            check(isinstance(items, list) and len(items) >= 2, f"第 {i} 页需要至少两项")
            if key == "order":
                check(3 <= len(items) <= 6, f"第 {i} 页排序需要 3 到 6 张图")
            for item in items:
                check(isinstance(item, dict), f"第 {i} 页选项格式错误")
                word(item, "label")
                if key == "order" and "hint" in item:
                    word(item, "hint")
                if key in ("stages","order"):
                    item["art"] = asset(word(item, "art"))
                else:
                    word(item, "reply")
                    if "x" in item or "y" in item:
                        check(all(isinstance(item.get(k), (int, float)) and 7 <= item[k] <= 93 for k in ("x", "y")),
                              f"第 {i} 页热点坐标需为 7 到 93 的百分数")
            if key == "order":
                check(len({tuple(item["art"]) for item in items}) == len(items), f"第 {i} 页排序图重复")
    check(all(pinyin) or not any(pinyin), "请补全各页拼音，或全部省略")
    check(all(note_pinyin) or not any(note_pinyin), "请补全各页讲解拼音，或全部省略")
    book["pinyin"] = all(pinyin)
    book["pinyinDefault"] = book["pinyin"] and requested_py
    from xiaoxiao import attach
    book.pop("audioCues", None)
    if voice == "auto":
        legacy = (src.parent/"晓晓本地录音"/"index.json").is_file()
        voice = "recorded" if legacy and not (marked or book.get("voices") or (src.parent/"edge-tts").exists()) else "edge"
    if voice == "edge":
        from edge_voice import attach_edge
        attach_edge(book,src.parent,marked)
    elif voice in ("prepare","recorded"):
        from recording import attach_recording, prepare
        if voice == "prepare":
            prepare(book, src.parent)
            return
        attach_recording(book, src.parent, voice)
    else:
        attach(book, src.parent, voice)
    if voice == "scripts":
        print("晓晓 SSML 已生成到项目的 xiaoxiao 目录")
        return
    book["images"] = data
    tpl = (ROOT / "assets" / "reader.html").read_text(encoding="utf-8")
    ordering = any(p.get("order") for p in pages)
    tpl = tpl.replace("@@ORDER@@", (ROOT/"assets"/"order.html").read_text(encoding="utf8") if ordering else "")
    payload = json.dumps(book, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    backup = ""
    if book.get("audioTracks"):
        src_mp3 = book["audioTracks"]["poem" if poem else "line-01"]
        label = "听原文" if kind == "classical" else "听整首诗" if poem else "听第一页"
        backup = ('<details id="nativeAudio" style="margin-top:5px;letter-spacing:normal">'
                  f'<summary style="cursor:pointer;min-height:32px">备用播放器 · {label}</summary>'
                  f'<audio id="backupAudio" preload="none" controls style="width:min(95%,400px)" src="{src_mp3}"></audio></details>')
    tpl = tpl.replace("@@BACKUP@@", backup)
    head, tail = tpl.split("@@BOOK@@")
    html = head.replace("@@TITLE@@", escape(title)) + payload + tail
    check(out.suffix.lower() == ".html", "输出文件请用 .html")
    check(not out.exists(), "输出文件已存在，请指定新版本名")
    with out.open("x", encoding="utf-8") as stream:
        stream.write(html)
    print(f"{out.name} | {len(pages)} 页 | {len(data)} 个图片文件")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--voice", choices=["auto","edge","prepare","recorded","browser","preview","scripts","azure","local"], default="auto")
    parser.add_argument('--report', type=Path, help='预检记录目录，默认放在 HTML 同级的检查记录')
    args = parser.parse_args()
    try:
        build(args.manifest.resolve(), args.output.absolute() if args.output else None, args.voice)
        if args.voice not in ('prepare','scripts'):
            from check_book import check_book
            check_book(args.output, args.report)
    except (ValueError, OSError) as error:
        sys.exit(str(error))
