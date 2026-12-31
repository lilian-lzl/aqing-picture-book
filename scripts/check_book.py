"""Offline media preflight for a finished book. Follow with visual and listening review."""
import argparse
import hashlib
import re
import sys
import os
import tempfile
sys.dont_write_bytecode = True
import base64
import json
import subprocess
from pathlib import Path
from html import escape
from recording import plan


def check(test, reason):
    if not test:
        raise ValueError(reason)


def ffmpeg(raw, *opts):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', 'pipe:0', *opts],
                       input=raw, capture_output=True, timeout=90)
    check(p.returncode == 0, p.stderr.decode('utf8', 'replace')[:600])
    return p.stdout


def check_dimensions(data):
    # Decode once. PPM provides the oriented pixel dimensions of the very frame we verified.
    originals, frames = [], []
    for index, uri in enumerate(data['images']):
        check(uri.startswith('data:image/'), f'图片 {index} 未内嵌')
        raw = base64.b64decode(uri.split(',', 1)[1], validate=True)
        frame = ffmpeg(raw, '-frames:v', '1', '-pix_fmt', 'rgb24', '-c:v', 'ppm', '-f', 'image2pipe', '-')
        header = re.match(rb'P6\s+(\d+)\s+(\d+)\s+255\s',frame)
        check(header, f'图片 {index} 尺寸读取失败')
        w,h = map(int,header.groups())
        check(w*h*3 == len(frame)-header.end(), f'图片 {index} 解码不完整')
        originals.append([w,h])
        del frame
    def add(name, ref):
        n,part = ref
        check(type(n) is int and type(part) is int and 0 <= n < len(originals) and part in range(5),
              f'{name} 图片引用无效 {ref}')
        check(name != '封面' or not part, '封面应独立成图')
        ow,oh = originals[n]
        w,h = (ow/2,oh/2) if part else (ow,oh)
        check(abs(h-w*9/16) <= 1, f'{name} 有效画幅 {w:g}×{h:g}，应为 16:9')
        if name != '封面' and len(frames)>1:
            ref_w,ref_h = frames[1]['pixels']
            check(abs(w-ref_w)<=1 and abs(h-ref_h)<=1,
                  f'{name} {w:g}×{h:g} 和正文首幅 {ref_w:g}×{ref_h:g} 尺寸不一致')
        frames.append(dict(name=name, image=n, quadrant=part, pixels=[w,h]))
    add('封面',data['cover'])
    for i,p in enumerate(data['pages'],1):
        add(f'第{i}页',p['art'])
        for key,label in [('stages','阶段'),('order','排序图')]:
            for j,item in enumerate(p.get(key,[]),1):
                add(f'第{i}页{label}{j}',item['art'])
    return dict(ratio='16:9',originals=originals,frames=frames)


def check_layout(path, data):
    script = Path(__file__).with_name('check_layout.cjs')
    proc = subprocess.run(['node',str(script),str(path)],capture_output=True,timeout=120,
                          encoding='utf-8',errors='replace')
    check(proc.stdout.strip(), '浏览器尺寸检查未完成 '+proc.stderr[:550])
    results = json.loads(proc.stdout)
    expected = {(1440,900),(1280,800),(1033,697),(768,1024),(375,812),(844,390)}
    check(len(results)==6 and {(r['width'],r['height']) for r in results} == expected, '缺少屏幕尺寸记录')
    errors = [f"{r['width']}×{r['height']} {e}" for r in results for e in r['errors']]
    for row in results:
        width = row['width']
        if width not in (1280,375,844):
            continue
        tested = set(row.get('operations', []))
        if not tested:
            errors.append(f"{width} 缺少翻页与播放操作记录")
        if data['kind'] in ('poem','classical'):
            required = {'内嵌录音暂停、继续' if data.get('audioTracks') else '静音计时暂停、继续', '末页重播'}
            if len(data['pages']) > 1:
                required.update(['双向箭头','键盘左右键','进度点跳页','翻页后从选中页继续','播放中双向翻页'])
                if width < 1000:
                    required.add('双向触屏滑动')
            if not data.get('readingOnly'):
                if data['kind']=='poem':
                    required.add('看图背诗')
                if any(p.get('note') for p in data['pages']):
                    required.add('讲解')
            if required - tested:
                errors.append(f"{width} 未完成诗文验收 " + '、'.join(sorted(required-tested)))
    check(not errors and not proc.returncode, '版式或阅读操作检查未通过 '+'，'.join(errors[:8]))
    return results


def check_book(path, review=None, *, reviewed=False, shelf=None):
    """Preflight by default. A completed visual/audio review triggers automatic filing."""
    path = Path(path).resolve()
    check(path.suffix.lower() == '.html', '需要最终 HTML')
    raw_html = path.read_bytes()
    digest = hashlib.sha256(raw_html).hexdigest()
    review = Path(review) if review else path.parent / '检查记录'
    record = review / (path.stem+'.json')
    previous = {}
    if record.is_file():
        previous = json.loads(record.read_text(encoding='utf-8-sig'))
        check('tracks' in previous and 'pages' in previous and 'images' in previous, '报告路径已有其他文件')
    if reviewed:
        check(previous.get('sha256') == digest, '未预检此版本或成品已变动，请重新预检、核看和核听')
    txt = raw_html.decode('utf-8-sig')
    check('const book=' in txt and '</html>' in txt.lower(), '网页不完整')
    data, _ = json.JSONDecoder().raw_decode(txt.split('const book=', 1)[1])
    check('<title>'+escape(data['title'])+'</title>' in txt, '网页标题与绘本书名不一致')
    images = data['images']
    check(images and data['pages'], '缺少插画或正文')
    sizes = check_dimensions(data)
    audio = data.get('audioTracks', {})
    report = dict(title=data['title'], images=len(images), pages=len(data['pages']),
                  voice=data.get('voiceLabel'), tracks={})
    if not audio:
        check(data.get('voiceMode') not in ('edge','recorded','azure','local'), '声称使用内嵌音频但没有音轨')
        print('无内嵌录音，请单独验证设备朗读或静音模式')
    else:
        for row in plan(data):
            k, text = row['name'], row['text']
            check(k in audio and audio[k].startswith('data:audio/'), f'音轨 {k} 缺失')
            raw = base64.b64decode(audio[k].split(',', 1)[1], validate=True)
            buf = ffmpeg(raw, '-vn', '-ar', '24000', '-ac', '1', '-f', 's16le', '-')
            samples = memoryview(buf).cast('h')
            peak = max(map(abs, samples), default=0)
            check(peak > 120, f'{k} 无有效声音')
            ms = len(buf)//48
            limit = 180 if k.startswith(('line-','poem','explain-')) else 150
            check(ms >= limit*sum(c.isalnum() for c in text), f'{k} 时长偏短，请核听')
            report['tracks'][k] = dict(text=text, ms=ms, peak=peak)
        check(set(audio) == set(report['tracks']), '存在未登记音轨')
    sizes['viewports'] = check_layout(path, data)
    check(path.read_bytes() == raw_html, '尺寸检查期间文件已改变，请重新验收')
    report['dimensions'] = sizes
    report['sha256'] = digest
    report['reviewed'] = False
    review.mkdir(exist_ok=True, parents=True)
    check(not record.is_symlink(), '检查记录不能写入链接')
    if reviewed:
        from bookshelf import publish
        check("function shelfTarget()" in txt and "../我的书架.html" in txt and
              "返回书架" in txt and "location.assign(shelfPath)" in txt,
              '缺少馆内返回书架入口，请更新阅读模板并实际点击验证')
        check(data.get('voiceMode') != 'preview' and not data.get('draft'), '预览版或草稿不能上架')
        check(data.get('audioTracks') or data.get('silent') is True or data.get('deviceVoice') is True,
              '缺内嵌配音，只有明确指定静音或设备朗读的成品可例外')
        check(path.read_bytes() == raw_html, '核验过程中成品发生变化，请重新检查')
        report['shelf'] = publish(path, raw_html, data, shelf)
        report['reviewed'] = True
    elif previous.get('sha256') == digest and previous.get('reviewed') is True:
        report.update(reviewed=True, shelf=previous.get('shelf'))
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=review,delete=False) as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    os.replace(stream.name, record)
    print('版式和阅读控件检查通过，16:9，封面和各页有效尺寸', sorted({tuple(f['pixels']) for f in sizes['frames']}), '，已测 6 种视口')
    print(path.name, len(data['pages']), '页', len(images), '幅', len(audio), '段。',record)
    if reviewed:
        result = report['shelf']
        print(result['status'],result['path'],result['id'],'书架共',result['count'],'本')
    else:
        print('仅预检。逐页看图、逐段核听并实测互动通过后，使用 --reviewed 完成终验和自动收录。')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('books', nargs='+', type=Path)
    parser.add_argument('--report', type=Path, help='检查记录目录，默认放在成品同级')
    parser.add_argument('--reviewed', action='store_true',help='本版已逐页核看、核听和实测通过，终验合格后自动收录')
    parser.add_argument('--shelf',type=Path,help='已有书架目录，默认使用原阿清绘本馆')
    args = parser.parse_args()
    if args.shelf and not args.reviewed:
        parser.error('--shelf 仅用于终验')
    try:
        for book in args.books:
            check_book(book, args.report, reviewed=args.reviewed, shelf=args.shelf)
    except (ValueError, OSError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(f'检查或收录未完成 {book}，{error}')
