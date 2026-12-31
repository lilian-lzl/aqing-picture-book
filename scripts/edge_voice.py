"""Online Edge speech for reviewed narration. No desktop, microphone or Azure key."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from recording import plan

POOL = dict(zip(("晓晓","晓伊","云希","云夏","云健","云扬"),
                ("Xiaoxiao","Xiaoyi","Yunxi","Yunxia","Yunjian","Yunyang")))
NAMES = {f"zh-CN-{name}Neural":label for label,name in POOL.items()}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=90, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ValueError("语音处理超时") from None
    if p.returncode:
        err = p.stderr.decode("utf-8","replace").strip().splitlines()
        raise ValueError(err[-1][:260] if err else "语音工具运行失败")
    return p.stdout


@lru_cache(None)
def engine():
    override = os.environ.get("AQING_EDGE_TTS")
    if override:
        require(Path(override).is_file(),"请检查 AQING_EDGE_TTS 的可执行文件路径")
        return [override]
    commands = [[sys.executable, "-m", "edge_tts"]]
    if shutil.which("edge-tts"):
        commands.append([shutil.which("edge-tts")])
    if os.name == "nt" and os.getenv("APPDATA"):
        commands.extend([str(p)] for p in sorted((Path(os.environ["APPDATA"])/"Python").glob(
            "Python*/Scripts/edge-tts.exe"), reverse=True))
    for cmd in commands:
        try:
            run(cmd+["--version"])
            return cmd
        except (ValueError,OSError):
            pass
    raise ValueError("找不到 edge-tts，请安装 python -m pip install edge-tts 或设置 AQING_EDGE_TTS")


def reading_profile(book):
    # Preserve old manifests while keeping new projects on the two current profiles.
    profiles = {"4-6": (-10, False), "7-8": (-5, True)}
    legacy = {"3-4": (-15, False), "5-6": (-10, True),
              "7-9": (-5, True), "10-12": (0, False)}
    band = book.get("ageGroup")
    if band is not None:
        require(isinstance(band,str), "ageGroup 需要年龄段文本")
        band = re.sub(r"[~～至–—]", "-", band.replace("岁","").replace(" ",""))
        require(band in profiles or band in legacy, "请选择 4-6 或 7-8，其他年龄请填数字 age")
    age = book.get("age", int(band.split("-")[0]) if band else 5)
    require(type(age) in (int,float) and 0 < age < float("inf"), "age 应为正数")
    if band:
        lower, upper = map(int, band.split("-"))
        require(lower <= age < upper+1, "age 与 ageGroup 不匹配")
        return profiles[band] if band in profiles else legacy[band]
    if 4 <= age < 7:
        return profiles["4-6"]
    if 7 <= age < 9:
        return profiles["7-8"]
    if age < 4:
        return -15, False
    return (-5, True) if age < 10 else (0, False)


def roles(book):
    rate = f"{reading_profile(book)[0]:+d}%"
    conf = book.get("voices",{})
    require(isinstance(conf,dict) and len(conf)<=6,"voices 最多设置六个角色")
    result = {}
    for name,opt in {"旁白":{},**conf}.items():
        require(isinstance(opt,dict) and name.strip(),"每个角色需要配置对象")
        v,r,p = opt.get("voice","晓晓"),opt.get("rate",rate),opt.get("pitch","+0Hz")
        if v in POOL:
            v = "zh-CN-"+POOL[v]+"Neural"
        require(v in NAMES and re.fullmatch(r"[+-]\d{1,2}%",str(r)) and
                re.fullmatch(r"[+-]\d{1,2}Hz",str(p)),f"角色 {name} 的音色、语速或音调格式错误")
        result[name] = (v,r,p)
    return result


def parse_lines(book):
    """Strip role markup before validating pinyin. Only story narration supports markup."""
    parts,used = {},set()
    actors = roles(book)
    if book["kind"] in ("poem","classical"):
        return parts
    for i,p in enumerate(book["pages"],1):
        text = p.get("text","") if isinstance(p,dict) else ""
        if not isinstance(text,str) or "【" not in text:
            used.add("旁白")
            continue
        chunks = re.split(r"【([^【】]+)】",text)
        lines = ([("旁白",chunks[0])] if chunks[0].strip() else [])+list(zip(chunks[1::2],chunks[2::2]))
        require(lines and len({r for r,_ in lines})<=4, f"第 {i} 页最多四个角色")
        for who,txt in lines:
            require(who in actors and txt.strip() and not re.search("[【】]",txt),f"第 {i} 页角色或文本错误")
            used.add(who)
        p["text"] = "".join(t.strip() for _,t in lines)
        parts[f"line-{i:02d}"] = [(t.strip(),*actors[r]) for r,t in lines]
    require(len(used)<=6,"全书最多六个角色")
    return parts


def duration(path, text, minimum):
    raw = run(["ffmpeg","-v","error","-xerror","-i",str(path),"-vn","-ac","1","-ar","24000","-f","s16le","-"])
    size = len(raw)//48
    require(size >= max(150, len(re.findall(r"\w",text))*minimum),"音频过短")
    require(any(abs(n)>120 for n in memoryview(raw).cast("h")),"音频无声")
    return size


def ms(time):
    a,b,c,d = map(int,re.split("[:,]",time))
    return ((a*60+b)*60+c)*1000+d


def stamp(t):
    return f"{t//3600000:02}:{t//60000%60:02}:{t//1000%60:02},{t%1000:03}"


def subtitles(path):
    cues = []
    for block in re.split(r"\n\s*\n",path.read_text("utf-8-sig").strip()):
        lines = block.splitlines()
        require(len(lines)>=3 and " --> " in lines[1],"缺少句级字幕")
        start,end = map(ms,lines[1].split(" --> "))
        require(end>start and (not cues or start>cues[-1][0]),"字幕时间异常")
        if cues:
            cues[-1][1] = min(start,cues[-1][1])
        cues.append([start,end,"".join(lines[2:])])
    return cues


def generate(items, folder):
    audio,cues,total = [],[],0
    for n,(text,voice,rate,pitch) in enumerate(items):
        part = folder/f"{n}.mp3"
        srt = part.with_suffix(".srt")
        txt = part.with_suffix(".txt")
        txt.write_text(text,encoding="utf8")
        run(engine()+["--voice",voice,"--rate="+rate,"--pitch="+pitch,"--file",str(txt),
                      "--write-media",str(part),"--write-subtitles",str(srt)])
        length = duration(part,text,150)
        if n:
            total += 300
        for a,b,t in subtitles(srt):
            require(a<length,"字幕超出音频")
            cues.append([a+total,min(b,length)+total,t])
        audio.append(part)
        total += length
    out = folder/"track.mp3"
    if len(items)==1:
        shutil.copyfile(audio[0],out)
    else:
        cmd = ["ffmpeg","-v","error","-nostdin"]
        filters = []
        for n,path in enumerate(audio):
            cmd += ["-i",str(path)]
            filters.append(f"[{n}:a]aresample=24000"+(",apad=pad_dur=0.3" if n+1<len(audio) else "")+f"[s{n}]")
        filters.append("".join(f"[s{i}]" for i in range(len(audio)))+f"concat=n={len(audio)}:v=0:a=1[a]")
        run(cmd+["-filter_complex",";".join(filters),"-map","[a]","-ac","1","-b:a","96k",str(out)])
    out.with_suffix(".srt").write_text("\n\n".join(
        f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}" for i,(a,b,t) in enumerate(cues,1))+"\n",encoding="utf8")
    out.with_suffix(".txt").write_text("".join(x[0] for x in items),encoding="utf8")


def attach_edge(book, folder, marked):
    require(shutil.which("ffmpeg"),"音频自检和拼接需要 FFmpeg")
    root = folder/"edge-tts"
    require(not root.is_symlink() and root.resolve().parent==folder,"配音目录必须在项目内")
    root.mkdir(exist_ok=True)
    default = roles(book)["旁白"]
    tracks,index,voices = {},{},set()
    for track in plan(book):
        name,text = track["name"],track["text"]
        items = marked.get(name,[(text,*default)])
        voices.update(t[1] for t in items)
        key = hashlib.sha256(json.dumps(items,ensure_ascii=False).encode()).hexdigest()[:16]
        cache = root/key
        require(not cache.is_symlink() and cache.resolve().parent==root,"请使用本项目的配音缓存")
        cache.mkdir(exist_ok=True)
        mp3 = cache/(name+".mp3")
        files = [mp3,mp3.with_suffix(".srt"),mp3.with_suffix(".txt")]
        require(not any(f.is_symlink() for f in files),"不接受配音文件链接")
        for attempt in range(2):
            try:
                if attempt==0 and all(f.is_file() for f in files) and files[2].read_text("utf8")==text:
                    length = duration(mp3,text,180)
                    cues = subtitles(files[1])
                else:
                    with tempfile.TemporaryDirectory(dir=root) as tmp:
                        src = Path(tmp)
                        generate(items,src)
                        length = duration(src/"track.mp3",text,180)
                        cues = subtitles(src/"track.srt")
                        for file in files:
                            (src/("track"+file.suffix)).replace(file)
                break
            except (ValueError,OSError) as exc:
                if attempt:
                    raise ValueError(f"{name} 配音失败，已中止打包。{exc}") from None
                print(name,"校验或合成失败，重试一次")
        raw = mp3.read_bytes()
        tracks[name] = "data:audio/mpeg;base64,"+base64.b64encode(raw).decode("ascii")
        index[name] = dict(file=mp3.relative_to(root).as_posix(),durationMs=length,
                           sha256=hashlib.sha256(raw).hexdigest(),sentences=len(cues))
        if name=="poem" and len(cues)==len(book["pages"]):
            book["audioCues"] = [0]+[x[0]/1000 for x in cues[1:]]
        print(name,length,"ms",len(cues),"句")
    require(tracks and len(tracks)==len(plan(book)),"存在未配音页面")
    report = root/"index.json"
    require(not report.is_symlink(),"不接受索引链接")
    report.write_text(json.dumps({"tracks":index,"silentPages":[]},ensure_ascii=False,indent=2),encoding="utf8")
    book.update(audioTracks=tracks,voiceMode="edge",voiceLabel=NAMES[next(iter(voices))] if len(voices)==1 else "多角色")
