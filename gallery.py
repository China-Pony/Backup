"""Read-only photo album. Never accept image paths from the client."""
import base64
from datetime import datetime
import io
import json
import os
import secrets
import threading

import backup as b
import folder_store as fs
import insights

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None
else:
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass

decoders = threading.BoundedSemaphore(2)


def photo_path(entry):
    name, size, _, modified = entry
    path = fs.live(name)
    b.check(fs.fingerprint(path) == [size, modified], '文件已变化或缺失，请重新检查备份。')
    return path


def capture(path):
    with Image.open(path) as im:
        info = im.getexif()
        details = info.get_ifd(34665) if 34665 in info else {}
        stamp = details.get(36867) or info.get(36867) or details.get(36868)
        if stamp:
            return datetime.strptime(stamp.strip(), '%Y:%m:%d %H:%M:%S').isoformat(' ')
    return ''


def scan(cache, dates=False):
    b.check(not dates or Image, '读取拍摄时间需要 Pillow。')
    files = fs.load()['files']
    entries, items = [], []
    try:
        saved = json.loads(cache.read_text(encoding='utf8'))
        if not isinstance(saved, dict):
            saved = {}
    except (ValueError, OSError):
        saved = {}
    photos = [(n, v) for n, v in files.items() if insights.category(n)=='照片']
    b.notify('phase', label='读取照片拍摄时间' if dates else '整理相册', size=0)
    result = {}
    for name, (size, stamp, digest, modified, _) in photos:
        b.notify('checkpoint')
        entry = (name, size, digest, modified)
        taken = saved.get(digest, '')
        if not isinstance(taken,str):
            saved.pop(digest,None)
            taken=''
        if dates and digest not in saved:
            try:
                taken = capture(photo_path(entry))
                saved[digest] = taken
            except Exception:
                taken = ''
        if digest in saved:
            result[digest] = taken
        try:
            fallback = datetime.fromtimestamp(float(stamp)).isoformat(' ', timespec='seconds')
        except (ValueError, OSError, OverflowError):
            fallback = ''
        items.append([name, size, taken or fallback, bool(taken)])
        entries.append(entry)
        if dates:
            b.notify('photos',count=len(entries),total=len(photos))
    if dates:
        cache.parent.mkdir(exist_ok=True, parents=True)
        tmp = cache.with_suffix('.tmp')
        tmp.write_text(json.dumps(result), encoding='utf8')
        os.replace(tmp, cache)
    return dict(id=secrets.token_hex(12), items=items, entries=entries, decoder=bool(Image))


def render(path, large):
    with decoders:
        b.check(Image is not None, '本机缺少 Pillow，无法显示缩略图。')
        try:
            with Image.open(path) as im:
                b.check(im.width * im.height <= 85000000,'照片尺寸过大。')
                edge = 1920 if large else 360
                im.thumbnail((edge, edge))
                frame = ImageOps.exif_transpose(im).convert('RGB')
                out = io.BytesIO()
                frame.save(out, 'JPEG', quality=90 if large else 78)
                return dict(data=base64.b64encode(out.getvalue()).decode('ascii'))
        except Exception as exc:
            raise ValueError('此照片暂不支持预览或内容异常。') from exc
