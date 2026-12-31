"""Microsoft Xiaoxiao. Only the explicit azure mode makes network requests."""
import base64
import hashlib
import os
import re
import urllib.request
import urllib.error
from xml.sax.saxutils import escape

VOICE = "zh-CN-XiaoxiaoNeural"


def ssml(body):
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="zh-CN">\n'
            f'  <voice name="{VOICE}">{body}</voice>\n</speak>')


def say(text, style="gentle"):
    rate = "-10%" if style == "poetry-reading" else "-5%"
    return (f'<mstts:express-as style="{style}"><prosody rate="{rate}">'
            f'{escape(text)}</prosody></mstts:express-as>')


def tracks(book):
    pages = book["pages"]
    poem = book["kind"] in ("poem","classical")
    style = "gentle" if book["kind"] == "classical" else "poetry-reading"
    if poem:
        yield "poem", ssml(say("".join(p["text"] for p in pages), style))
    for i, p in enumerate(pages, 1):
        key = f"{i:02d}"
        if poem:
            verse = say(p["text"].rstrip("，、；：") + ("。" if p["text"][-1] in "，、；：" else ""), "poetry-reading")
            if book["kind"] == "classical" or book.get("verbatim"):
                verse = say(p["text"],style)
            if "note" in p:
                yield "explain-" + key, ssml(verse + '<break time="350ms"/>' + say(p["note"]))
            yield "line-" + key, ssml(verse)
        else:
            yield "line-" + key, ssml(say(p["text"]))
            for j, item in enumerate(p.get("choices", [])):
                yield f"choice-{key}-{j}", ssml(say(item["reply"]))
            for j, item in enumerate(p.get("stages", [])):
                yield f"stage-{key}-{j}", ssml(say(item["label"]))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("语音接口发生重定向，已停止。")


def synthesize(xml, region, key):
    endpoint = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    request = urllib.request.Request(endpoint, data=xml.encode("utf-8"), headers={
        "Content-Type": "application/ssml+xml", "Ocp-Apim-Subscription-Key": key,
        "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "AqingPictureBook"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=60) as response:
            if response.status != 200:
                raise ValueError("语音合成响应异常")
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Azure 语音返回 HTTP {exc.code}，已停止，请检查区域、权限和额度。") from None
    except (OSError, ValueError):
        raise ValueError("无法连接 Azure 语音服务，已停止。") from None


def attach(book, folder, mode):
    book.pop("audioTracks", None)
    book.pop("voiceMode", None)
    if mode == "browser":
        return
    book["voiceMode"] = mode
    if mode == "preview":
        return
    region = (os.getenv("SPEECH_REGION") or os.getenv("AZURE_SPEECH_REGION") or "").strip().lower()
    key = (os.getenv("SPEECH_KEY") or os.getenv("AZURE_SPEECH_KEY") or "").strip()
    tracks_dir = folder / "xiaoxiao"
    if tracks_dir.is_symlink() or tracks_dir.resolve().parent != folder:
        raise ValueError("请使用项目内的普通目录保存配音")
    tracks_dir.mkdir(exist_ok=True)
    audio = {}
    missing = []
    for name, xml in tracks(book):
        stem = name + "-" + hashlib.sha256(xml.encode()).hexdigest()[:12]
        txt, mp3 = (tracks_dir / (stem + ext) for ext in (".txt", ".mp3"))
        if txt.is_symlink() or mp3.is_symlink():
            raise ValueError("请使用项目内的普通配音文件")
        if not txt.exists():
            with txt.open("x", encoding="utf-8") as out:
                out.write(xml)
        if mode == "scripts":
            continue
        if mp3.exists():
            raw = mp3.read_bytes()
        elif mode == "azure" and key and re.fullmatch("[a-z0-9]{2,40}", region):
            raw = synthesize(xml, region, key)
        else:
            missing.append(name)
            continue
        if len(raw) < 300 or not (raw.startswith(b"ID3") or (raw[0] == 255 and raw[1] & 224 == 224)):
            raise ValueError(f"{name} 没有有效的 MP3 数据")
        if not mp3.exists():
            with mp3.open("xb") as out:
                out.write(raw)
        audio[name] = "data:audio/mpeg;base64," + base64.b64encode(raw).decode("ascii")
    if missing:
        raise ValueError(f"缺少 {len(missing)} 段晓晓配音。已保存 SSML。请在本机配置 SPEECH_REGION 和 SPEECH_KEY，或提供同名 MP3。")
    if mode != "scripts":
        book["audioTracks"] = audio
