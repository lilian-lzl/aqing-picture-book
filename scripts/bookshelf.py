"""Update the existing offline library after final review. No library creation."""
import base64
import hashlib
import json
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

PAGE = '我的书架.html'
INDEX = '绘本目录.json'
LIB = '阿清绘本馆'
PROJECT = Path('阿清公众号AI员工V1/儿童绘本助手')
COLORS = {1: ('#93412d','#fff0c9'), 2: ('#195c4b','#fff1ca'),
          4: ('#21594c','#ffefd6'),
          5: ('#973c48','#ffe2dc'), 6: ('#624185','#f3e6fc')}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def locate(source, explicit=None):
    if explicit is not None:
        folder = Path(explicit).resolve()
    else:
        home = Path('C:/AI/obsidian/阿清公众号AI员工') / PROJECT / LIB
        options = [home] if home.exists() else []
        for base in (source.resolve().parent, Path.cwd(), Path(__file__).resolve().parents[2]):
            for parent in (base, *base.parents):
                if parent.name == '儿童绘本助手' and parent.parent.name == PROJECT.parts[0]:
                    options.append(parent / LIB)
                if (parent / PROJECT / LIB).is_dir():
                    options.append(parent / PROJECT / LIB)
        found = {p.resolve() for p in options}
        require(len(found) == 1, '未找到唯一的原书架，请用 --shelf 指向已有阿清绘本馆。未新建书架。')
        folder = found.pop()
    for name in (PAGE, INDEX, '绘本', '封面'):
        p = folder / name
        require(p.resolve() == p and (p.is_file() if name in (PAGE, INDEX) else p.is_dir()),
                f'原书架缺少有效的 {name}，未写入')
    return folder


def normal(value):
    return re.sub(r'[\s《》\u200b\ufeff]', '', unicodedata.normalize('NFKC', value)).casefold()


def validate(rows):
    require(isinstance(rows, list), '目录格式有误')
    for key in ('id', 'title', 'path', 'img'):
        values = [normal(row[key]) for row in rows]
        require(all(values) and len(values) == len(set(values)), f'书架已有重复或空白的 {key}')
    for row in rows:
        require(type(row.get('cat')) is int and row['cat'] in COLORS, '书架分类应为 1、2、4、5 或 6')
        require(type(row.get('original', False)) is bool, '书目 original 应为布尔值')
        require(type(row['age']) in (int,float) and row['age']>0, '年龄字段无效')
        for key, folder, types in [('path','绘本',('.html',)), ('img','封面',('.png','.jpg','.jpeg','.webp'))]:
            path = Path(row[key])
            require(len(path.parts) == 2 and path.parts[0] == folder and path.suffix.lower() in types
                    and not re.search(r'[:<>\"|?*#%\\]',row[key]), '原目录中存在无效路径')


def read_index(folder):
    page = (folder/PAGE).read_bytes()
    index = (folder/INDEX).read_bytes()
    text = page.decode('utf-8')
    rows = json.loads(index.decode('utf-8-sig'))
    mark = 'const books='
    require(text.count(mark) == 1, '原书架页面格式不匹配')
    pos = text.index(mark) + len(mark)
    embedded, size = json.JSONDecoder().raw_decode(text[pos:])
    require(embedded == rows, '书架内嵌目录与绘本目录.json 不一致，未写入')
    validate(rows)
    return rows, text[:pos], text[pos+size:], page, index


def originality(data):
    """None keeps the previously verified status of a reissued book."""
    if 'shelfOriginal' in data:
        flag = data['shelfOriginal']
        require(type(flag) is bool, 'shelfOriginal 应为布尔值')
        return flag
    if data.get('shelfCategory') == 6:
        return True
    tags = f"{data.get('category', '')} {data.get('shelfKeywords', '')}"
    if data.get('verbatim') or re.search('非原创|改编|改写|原文|转载|仅插画原创', tags):
        return False
    if re.search(r'原创(?:故事|绘本|童话|亲子|生活|情绪|自然|科普|儿童|成长|寓言)|自编故事|(?:^|[\s·、，,])原创(?:$|[\s·、，,])', tags):
        return True
    return None


def category(data):
    """Prefer the declared subject, then the genre and the manuscript's labels."""
    c = data.get('shelfCategory')
    tags = (data.get('category',''), data.get('shelfKeywords',''))
    require(all(isinstance(tag,str) for tag in tags), 'category 和 shelfKeywords 应为文本')
    nature = r'科普|自然绘本|自然观察|自然探索|自然科学|科学实验|科学启蒙|动植物观察|观察发现|(?:动物|植物|昆虫)绘本'
    emotion = r'情绪|情感成长|心理成长|情商|感受表达|分离焦虑|挫折教育|自我接纳|入园适应'
    if c is not None:
        require(type(c) is int and (c in COLORS or c == 3), 'shelfCategory 应为 1、2、4、5 或 6，旧编号 3 并入 1')
        if c != 6:
            return 1 if c == 3 else c
        require(data.get('shelfOriginal') is not False, '原创故事不能同时标为非原创')
    if data.get('kind') in ('poem','classical'):
        return 4
    # A generic original-story label gives way to a specific subject in either field.
    for tag in tags:
        if re.search('诗词|古诗|唐诗|宋词|文言|古文', tag):
            return 4
        if '寓言' in tag:
            return 1
        if re.search(emotion, tag):
            return 5
        if re.search(nature + '|科学|百科|认知启蒙', tag):
            return 2
        if '童话' in tag:
            return 1
    if c == 6 or (originality(data) and any(re.search('原创故事|自编故事|生活实录|亲子实录', t) for t in tags)):
        return 6
    if any(re.search('自然|动物|昆虫|观察|发现|植物', t) for t in tags):
        return 2
    return 6 if originality(data) else 1


def prepare(rows, data):
    title = data['title'].strip()
    require(normal(title) and not re.search(r'[<>"&\x00-\x1f]',title), '书名含书架无法安全显示的字符')
    key = normal(title)
    sid = data.get('shelfId')
    if sid is not None:
        require(isinstance(sid,str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',sid), 'shelfId 格式错误')
    old = next((r for r in rows if normal(r['title']) == key), None)
    if sid:
        by_id = next((r for r in rows if r['id'] == sid), None)
        require(old is None or old is by_id, '同名书与 shelfId 冲突，未覆盖原书')
        old = by_id
    cover, part = data['cover']
    require(part == 0, '需要独立封面')
    mime, enc = data['images'][cover].split(',',1)
    ext = {'data:image/png;base64':'.png','data:image/webp;base64':'.webp',
           'data:image/jpeg;base64':'.jpg'}[mime]
    raw = base64.b64decode(enc, validate=True)
    age = data.get('age')
    if age is None:
        age = int(re.match(r'\s*(\d+)',data.get('ageGroup','5'))[1])
    require(type(age) in (int,float) and age > 0, '年龄无效')
    age_band = 4 if 4 <= age < 7 else 7 if 7 <= age < 9 else age
    cat = category(data)
    if old is None:
        code = sid or 'book-' + hashlib.sha256(key.encode()).hexdigest()[:20]
        name = re.sub(r'[<>:"/\\|?*#%&]', '_',title).strip(' .')[:86].rstrip(' .')
        if not name or re.match(r'^(CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)', name, re.I):
            name = code
        ink, paper = COLORS[cat]
        row = dict(id=code, title=title, img='封面/'+name+ext, path='绘本/'+name+'.html',
                   cat=cat, age=age_band, ink=ink, paper=paper, x=50,
                   key=' '.join(str(t) for t in (data.get('category'),data.get('author'),f'{age}岁') if t))
        rows.append(row)
    else:
        row = old
        row['title'] = title
        if data.get('shelfCategory') is not None or (row['cat'] == 6 and cat in (2,4,5)):
            row['cat'] = cat
        if 'age' in data or 'ageGroup' in data:
            row['age'] = age_band
        dest_ext = Path(row['img']).suffix.lower()
        if dest_ext != ext:
            codec = {'.jpg':'mjpeg','.jpeg':'mjpeg','.webp':'libwebp','.png':'png'}[dest_ext]
            raw = subprocess.run(['ffmpeg','-v','error','-i','pipe:0','-frames:v','1',
                                  '-c:v',codec,'-f','image2pipe','-'],input=raw,
                                 stdout=subprocess.PIPE,check=True,timeout=90).stdout
            require(raw,'封面转换失败')
    flag = originality(data)
    if flag is not None:
        if flag:
            row['original'] = True
        else:
            row.pop('original', None)
            if row['cat'] == 6:
                row['cat'] = cat
    if 'shelfKeywords' in data:
        require(isinstance(data['shelfKeywords'],str), 'shelfKeywords 应为文本')
        row['key'] = data['shelfKeywords']
    validate(rows)
    return row, raw, old is None


def commit(folder, changes, originals):
    """Stage files beside the destination and restore prior bytes on write/verification errors."""
    done = []
    with tempfile.TemporaryDirectory(prefix='.staging-',dir=folder) as temp:
        todo = []
        for i, (file, content) in enumerate(changes.items()):
            before = originals[file]
            if content == before:
                continue
            staged = Path(temp) / str(i)
            staged.write_bytes(content)
            todo.append((file, staged))
        try:
            for file, before in originals.items():
                require((file.read_bytes() if file.exists() else None) == before, f'{file.name} 已被其他程序修改')
            for file, staged in todo:
                staged.replace(file)
                done.append(file)
            for file, content in changes.items():
                require(file.read_bytes() == content, f'写入后核验失败 {file.name}')
            read_index(folder)
        except BaseException:
            for file in reversed(done):
                if originals[file] is None:
                    file.unlink()
                else:
                    backup = Path(temp) / 'restore'
                    backup.write_bytes(originals[file])
                    backup.replace(file)
            raise
    return bool(done)


def stub_html(target):
    """Sibling redirect page: WorkBuddy's preview resolves links to the shelf folder only."""
    page = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<title>正在打开绘本…</title><style>body{margin:0;min-height:100vh;'
            'display:grid;place-items:center;font:16px/1.6 system-ui,sans-serif;'
            'color:#7a6b55;background:#f9eed8}p{margin:0}</style></head>'
            '<body><p>正在打开绘本…</p><script>location.replace('
            + json.dumps(target, ensure_ascii=False) + ');</script></body></html>\n')
    return page.encode('utf-8')


def publish(source, html, data, shelf=None):
    folder = locate(source, shelf)
    lock = folder / '.aqing-updating'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('书架正在更新，请核实后重试')
    try:
        rows, head, tail, page, index = read_index(folder)
        row, art, added = prepare(rows,data)
        for r in rows:
            for key in ('path','img'):
                file = folder / r[key]
                require(file.resolve() == file, '书架路径不可使用链接')
                if r is row and added:
                    require(not file.exists(), f'已有未登记的文件 {file.name}，未覆盖')
                elif r is not row:
                    require(file.is_file(),f'原书架缺少 {file.name}')
        book, cover = folder / row['path'], folder / row['img']
        changes = {book:html, cover:art, folder/INDEX:index, folder/PAGE:page}
        for r in rows:
            changes[folder / Path(r['path']).name] = stub_html(r['path'])
        originals = {f:f.read_bytes() if f.exists() else None for f in changes}
        originals.update({folder/INDEX:index,folder/PAGE:page})
        if rows != json.loads(index.decode('utf-8-sig')):
            extra_ages = sorted({r['age'] for r in rows} - {4,7})
            if extra_ages or 'data-aqing-age' in head:
                head = re.sub(r'<option data-aqing-age[^>]*>[^<]*</option>', '', head)
                options = ''.join(f'<option data-aqing-age value="{a}">{a} 岁</option>' for a in extra_ages)
                require('<select id="age"' in head, '找不到年龄筛选')
                pos = head.index('</select>',head.index('<select id="age"'))
                head = head[:pos] + options + head[pos:]
                tail = tail.replace("b.age===4?'4–6':'7–8'", "b.age===4?'4–6':b.age===7?'7–8':b.age")
                require("b.age===7?'7–8':b.age" in tail,'年龄标签不兼容')
            payload = json.dumps(rows,ensure_ascii=False).replace('<',r'\u003c')
            changes[folder/INDEX] = (json.dumps(rows,ensure_ascii=False,indent=2)+'\n').encode()
            changes[folder/PAGE] = (head+payload+tail).encode()
        changed = commit(folder,changes,originals)
        status = '新增' if added else ('原位更新' if changed else '已收录，无需重复写入')
        return dict(status=status,id=row['id'],title=row['title'],path=row['path'],count=len(rows))
    finally:
        lock.rmdir()

