"""Prepare an Edge reading session, split approved recordings, or index reviewed MP3s."""
import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

sys.dont_write_bytecode = True
from xml.etree import ElementTree
from xiaoxiao import tracks

AUDIO = "晓晓本地录音"
TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "edge-read.html"


def plan(book):
    items = []
    for name, xml in tracks(book):
        text = "".join(ElementTree.fromstring(xml).itertext()).strip()
        rate = 0.86 if book["kind"] == "poem" and not name.startswith("explain-") else 0.94
        items.append(dict(name=name, text=text, rate=rate))
    return items


def batches(book):
    # Bound batch size so the operator can stop between recordings.
    group, seconds = [], 0
    for item in plan(book):
        duration = 4 + len(item["text"]) / 2.4
        if group and seconds + duration > 180:
            yield group
            group, seconds = [], 0
        group.append(item)
        seconds += duration
    if group:
        yield group


def write_new(path, data):
    if path.is_symlink():
        raise ValueError("不能写入链接")
    if path.is_file() and path.read_text(encoding="utf-8") == data:
        return
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(data)


def prepare(book, folder):
    template = TEMPLATE.read_text(encoding="utf-8")
    for i, group in enumerate(batches(book), 1):
        js = json.dumps(group, ensure_ascii=False).replace("<", r"\u003c")
        tag = hashlib.sha256(js.encode()).hexdigest()[:10]
        name = f"晓晓朗读-{i:02d}-{tag}.html"
        before, after = template.split("@@LINES@@")
        title = f"{book['title']} · 第 {i} 批 · {len(group)} 段"
        write_new(folder / name, before.replace("@@TITLE@@", escape(title)) + js + after)
        print(name, "仅播放，尚未录音")


def local_dir(folder):
    path = folder / AUDIO
    if path.is_symlink() or path.resolve().parent != folder:
        raise ValueError("录音目录须位于项目内")
    return path


def read_tracks(book, path):
    contents, index = {}, {}
    for item in plan(book):
        name = item["name"]
        p = path / (name + ".mp3")
        if p.is_symlink() or not p.is_file() or p.resolve().parent != path:
            raise ValueError(f"缺少项目内录音 {p.name}")
        raw = p.read_bytes()
        if len(raw) < 300 or not (raw.startswith(b"ID3") or raw[0] == 255 and raw[1] & 224 == 224):
            raise ValueError(f"{p.name} 不是有效的 MP3")
        index[name] = dict(text=item["text"], sha256=hashlib.sha256(raw).hexdigest())
        contents[name] = "data:audio/mpeg;base64," + base64.b64encode(raw).decode("ascii")
    return contents, index


def ffmpeg(*args):
    p = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-n", *map(str, args)],
                       capture_output=True)
    log = p.stderr.decode("utf-8", "replace")
    if p.returncode:
        raise ValueError(log[-500:])
    return log


def intervals(path):
    # Ignore leading/trailing silence. Keep short breathing pauses within each clip.
    log = ffmpeg("-i", path, "-af", "silencedetect=noise=-40dB:d=0.18", "-f", "null", "-")
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log)
    if not match:
        raise ValueError("请先导出时长明确的 WAV 录音")
    h, m, s = map(float, match.groups())
    duration = h * 3600 + m * 60 + s
    first, last = 0, duration
    pauses = []
    for a, b in zip(re.findall(r"silence_start: ([0-9.]+)", log),
                    re.findall(r"silence_end: ([0-9.]+)", log)):
        a, b = float(a), float(b)
        if a < 0.04:
            first = b
        elif b >= duration - 0.04:
            last = a
        else:
            pauses.append((a, b))
    if last-first < 0.1:
        raise ValueError("没有检测到有效朗读")
    return first, last, pauses


def make_index(book, path):
    _, index = read_tracks(book, path)
    data = {"tracks": index}
    if "poem" in index and shutil.which("ffmpeg"):
        _, _, pauses = intervals(path / "poem.mp3")
        if len(pauses) == len(book["pages"]) - 1:
            data["cues"] = [0] + [round((a + b) / 2, 3) for a, b in pauses]
        else:
            print("整诗停顿数与分句不符，按字数估算换图时间，请复核。")
    write_new(path / "index.json", json.dumps(data, ensure_ascii=False, indent=2))
    print("已登记", len(index), "段录音")


def split(book, folder, recordings):
    out = local_dir(folder)
    if out.exists():
        raise ValueError("录音目录已存在，请另建项目版本，保留原录音。")
    groups = list(batches(book))
    if len(groups) != len(recordings):
        raise ValueError(f"需要按批次顺序提供 {len(groups)} 个录音文件")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / AUDIO
        stage.mkdir()
        for group, source in zip(groups, recordings):
            source = source.resolve(strict=True)
            first, last, pauses = intervals(source)
            cuts = [(a, b) for a, b in pauses if b-a >= 1.40]
            if len(cuts) + 1 != len(group):
                raise ValueError(f"{source.name} 预计 {len(group)} 段，检测到 {len(cuts)+1} 段。请检查漏读、杂音或长停顿。")
            bounds = [first] + [b for a, b in cuts]
            stops = [a for a, b in cuts] + [last]
            for item, start, end in zip(group, bounds, stops):
                ffmpeg("-i", source, "-ss", max(0, start-0.13), "-to", end+0.19, "-vn",
                       "-ar", "24000", "-ac", "1", "-b:a", "96k", stage / (item["name"]+".mp3"))
        make_index(book, stage)
        stage.rename(out)


def attach_recording(book, folder, mode):
    path = local_dir(folder)
    meta = path / "index.json"
    if not meta.is_file() or meta.is_symlink():
        if mode == "auto" and not path.exists():
            prepare(book, folder)
        raise ValueError("缺少录音索引。请按 references/xiaoxiao.md 录制或登记已有录音。仅设备朗读请用 --voice browser。")
    data = json.loads(meta.read_text(encoding="utf-8-sig"))
    audio, index = read_tracks(book, path)
    if book["kind"] == "poem" and book.get("verbatim"):
        # Older recordings used a full stop for isolated verses. Match only that exact prior plan.
        old = {r["name"]:r["text"] for r in plan(dict(book,verbatim=False))}
        for name,row in index.items():
            if isinstance(data.get("tracks"),dict) and data["tracks"].get(name)==dict(row,text=old[name]):
                row["text"]=old[name]
    # Reuse only verified tracks when optional explanations are omitted.
    registered = data.get("tracks")
    if not isinstance(registered,dict) or any(registered.get(k) != v for k,v in index.items()):
        raise ValueError("文案或录音已变化，请复核并为新版配音。")
    cues = data.get("cues")
    if cues is not None:
        if ("poem" not in index or not isinstance(cues, list) or len(cues) != len(book["pages"])
                or not cues or cues[0] != 0 or not all(type(v) in (int, float) for v in cues)
                or not all(x < y for x, y in zip(cues, cues[1:]))):
            raise ValueError("录音索引的诗句起始秒数有误")
        book["audioCues"] = cues
    book.update(voiceMode="recorded", audioTracks=audio)
    print("已内嵌", len(audio), "段录音")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--split", type=Path, nargs="+", help="按批次提供已获同意的录音")
    group.add_argument("--index", action="store_true", help="为已逐段核对的本地 MP3 创建索引")
    args = parser.parse_args()
    try:
        src = args.manifest.resolve()
        book = json.loads(src.read_text(encoding="utf-8-sig"))
        if args.index:
            make_index(book, local_dir(src.parent))
        else:
            split(book, src.parent, args.split)
    except (ValueError, OSError, KeyError, ElementTree.ParseError) as exc:
        sys.exit(str(exc))
