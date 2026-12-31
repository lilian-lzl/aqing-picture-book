"""Print an offline page-by-page draft for editorial review. No media or writes."""
import argparse
import json
import re
from pathlib import Path


def guide(book):
    age = book.get("age")
    if age is not None:
        if isinstance(age, bool) or not isinstance(age, (int, float)) or age <= 0:
            raise ValueError("age 应为实际年龄数字")
        if 3 <= age < 5:
            return 25
        if 5 <= age < 7:
            return 45
        if 7 <= age < 9:
            return 80
    else:
        band = re.sub(r"[~～至–—]", "-", str(book.get("ageGroup", "")).replace("岁", "").replace(" ", ""))
        return {"3-4": 25, "4-6": 45, "5-6": 45, "7-8": 80}.get(band)
    return None


MARK = re.compile(r"【([^【】]+)】")
GAMES = {"choices": "点选", "stages": "阶段变化", "order": "排序"}


# Editorial hints only. Quoted words and sound effects need human review.
QUOTE = re.compile(r'“([^”]*)”|「([^」]*)」|"([^"]*)"')
AFTER = re.compile(r'\s*[\u3400-\u9fff]{1,12}(?:说|问|喊|回答|答|叫|嘀咕|想)(?:道)?[。，！？,.!?]')


def dialogue_notes(raw, plain):
    for match in QUOTE.finditer(plain):
        before = plain[:match.start()].rstrip()
        speech = next(t for t in match.groups() if t is not None)
        if AFTER.match(plain, match.end()):
            yield "说话人提示疑似后置或插在台词中，请移到整段对白前"
        elif (not before or before[-1] in '。！？!?」”"') and re.search(r'[。！？!?…]', speech):
            yield "引语前未见说话人提示，若是对白请先交代谁在说"
    for mark in MARK.finditer(raw):
        if mark.group(1) == "旁白":
            continue
        prefix = MARK.sub("", raw[:mark.start()]).rstrip()
        if (not prefix or prefix[-1] in '。！？!?」”"') and not raw[mark.end():].lstrip().startswith(("“", "「", '"')):
            yield "角色开口前请核对正文中的说话人，配音标签不会读出"


def review(book):
    if not isinstance(book, dict) or not isinstance(book.get("pages"), list) or not book["pages"]:
        raise ValueError("请提供含非空 pages 列表的故事草稿")
    if book.get("kind", "story") != "story" or book.get("verbatim") or "sourceText" in book:
        raise ValueError("此工具仅供故事草稿使用，原文请走底本核对流程")
    voices = book.get("voices", {})
    if not isinstance(voices, dict):
        raise ValueError("voices 应为角色配置对象")
    limit = guide(book)
    lines, interactive, total = [], [], 0
    for n, page in enumerate(book["pages"], 1):
        if not isinstance(page, dict) or not isinstance(page.get("text"), str):
            raise ValueError(f"第 {n} 页需要 text 字符串，留白页可用空字符串")
        raw = page["text"].strip()
        plain = MARK.sub("", raw)
        size = len(re.findall(r"[\u3400-\u9fff]|[A-Za-z0-9]+", plain))
        total += size
        games = [v for k, v in GAMES.items() if page.get(k)]
        notes = list(dialogue_notes(raw, plain))
        if games:
            if book.get("readingOnly"):
                notes.append("纯阅读稿仍有互动字段，请核对")
            else:
                interactive.append(n)
                notes.extend(games)
        if limit and size > limit:
            notes.append("篇幅较长，试读停顿")
        if re.search(r"[【】]", plain):
            notes.append("角色括号不完整")
        chunks = MARK.split(raw)
        turns = ([("旁白", chunks[0])] if chunks[0].strip() else []) + list(zip(chunks[1::2], chunks[2::2]))
        for role, speech in turns:
            if not role.strip() or not speech.strip():
                notes.append("有空角色或空台词")
            elif role != "旁白" and (not isinstance(voices.get(role), dict) or not voices[role].get("voice")):
                notes.append(f"未配音色「{role}」")
            if role == "旁白" and re.search(r'[“「"]', speech):
                notes.append("引语由旁白朗读，请核对说话人")
        if len({r for r, _ in turns}) > 4:
            notes.append("本页超过四种角色，请核对配音分段")
        if not plain.strip():
            notes.append("留白页，核对画面承接与朗读安排")
        suffix = "｜".join(dict.fromkeys(notes))
        lines.append(f"第 {n} 页 · 约 {size} 字" + ("｜" + suffix if suffix else ""))
        lines.extend(f"  {r}　{t.strip()}" for r, t in turns)
    positions = "、".join(map(str, interactive)) or "无"
    summary = f"正文 {len(book['pages'])} 页，约 {total} 字。互动页码 {positions}。"
    if len(interactive) > 2:
        summary += " 回看每次互动是否影响故事连贯性。"
    return "\n".join([summary, "以下仅供复读，提示不代表质量结论。", *lines])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path, help="故事 JSON 草稿，无需图片、音频或拼音")
    args = parser.parse_args()
    try:
        print(review(json.loads(args.draft.read_text(encoding="utf-8-sig"))))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
