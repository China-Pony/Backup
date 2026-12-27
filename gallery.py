"""Read-only photo album. Never accept image paths from the client."""
import base64
from contextlib import contextmanager, nullcontext
from datetime import datetime
import hashlib
import io
import json
import os
import secrets
import threading

import backup as b
import folder_store as fs
import insights
import large_image
import studio

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None
else:
    try:
        import pi_heif as heif
    except ImportError:
        try:
            import pillow_heif as heif
        except ImportError:
            heif = None
    if heif:
        heif.register_heif_opener()

decoders = threading.BoundedSemaphore(2)


def photo_path(entry):
    name, size, _, modified = entry
    path = fs.live(name)
    b.check(fs.fingerprint(path) == [size, modified], '文件已变化或缺失，请重新检查备份。')
    return path


raw_decoder = threading.Lock()


@contextmanager
def open_pixels(path, full=False, source=None):
    if path.suffix.lower() != '.dng':
        with Image.open(source or path) as im:
            yield im
        return
    # A phone DNG may contain no embedded JPEG. Let LibRaw apply orientation once.
    with raw_decoder, (nullcontext(source) if source else path.open('rb')) as stream:
        b.check(os.fstat(stream.fileno()).st_size <= 256*1024**2, 'DNG 文件过大。')
        import rawpy
        with rawpy.imread(stream) as raw:
            sizes = raw.sizes
            b.check(0 < sizes.raw_width * sizes.raw_height <= 85000000, 'DNG 尺寸过大。')
            rgb = raw.postprocess(half_size=not full, use_camera_wb=True, output_bps=8)
        with Image.fromarray(rgb) as im:
            del rgb
            yield im


@contextmanager
def metadata(path):
    if path.suffix.lower() == '.dng':
        # Access the TIFF IFD without demosaicing the sensor data.
        with path.open('rb') as stream:
            info = Image.Exif()
            info.load_from_fp(stream)
            sub = info.get_ifd(34665) if 34665 in info else {}
            yield info, 'DNG', sub.get(40962) or info.get(256), sub.get(40963) or info.get(257)
    else:
        with Image.open(path) as im:
            yield im.getexif(), im.format, im.width, im.height


def capture_time(info):
    details = info.get_ifd(34665) if 34665 in info else {}
    stamp = details.get(36867) or info.get(36867) or details.get(36868)
    if stamp:
        return datetime.strptime(stamp.strip(), '%Y:%m:%d %H:%M:%S').isoformat(' ')
    return ''


def capture(path):
    with metadata(path) as (info, _, _, _):
        return capture_time(info)


def optional_bytes(path):
    try:
        return path.read_bytes()
    except OSError:
        return b''


def mapping(raw):
    try:
        result=json.loads(raw) if raw else {}
        return result if isinstance(result,dict) else {}
    except ValueError:
        return {}


def scan(cache, dates=False, videos=False, similar=False, prior_rows=None, *, view=None):
    b.check(not (dates or similar) or Image, '读取拍摄时间需要 Pillow。')
    state = view.state if view is not None else fs.load()
    files = state['files']
    cameras=cache.with_name('cameras.json')
    date_bytes=optional_bytes(cache)
    camera_bytes=optional_bytes(cameras)
    key=(videos,hashlib.sha256(date_bytes).digest(),hashlib.sha256(camera_bytes).digest())
    if view is not None and not dates and not similar and view.gallery_key==key:
        # Membership, edit state, volume and authorization tokens are always rebuilt.
        return dict(view.gallery,id=secrets.token_hex(12),reused=len(view.gallery['items']))
    entries, items = [], []
    saved=mapping(date_bytes)
    camera=mapping(camera_bytes)
    pairs=studio.groups(files)
    photos=[]
    for n,v in files.items():
        kind=insights.category(n)
        if kind=='照片' or (videos and kind=='视频'):
            photos.append((n,v,kind))
    by_folder={}
    kinds=[]
    origins=[]
    signatures={}
    skipped=0
    fingerprints=cache.with_name('similar-v1.json')
    try:
        prior=json.loads(fingerprints.read_text(encoding='utf8')) if similar else {}
        if not isinstance(prior,dict):
            prior={}
    except (ValueError,OSError):
        prior={}
    b.notify('phase', label='分析相似照片' if similar else '读取照片拍摄时间' if dates else '整理相册', size=0)
    result = {}
    reused=0
    indexed={}
    for name, (size, stamp, digest, modified, _), kind in photos:
        b.notify('checkpoint')
        entry = (name, size, digest, modified)
        kinds.append(kind)
        folder=name.rpartition('/')[0]
        if folder not in by_folder:
            by_folder[folder]=insights.origin(folder)
        origins.append(by_folder[folder])
        if similar and kind=='照片':
            try:
                path=photo_path(entry)
                value=prior.get(digest)
                if not (isinstance(value,list) and len(value)==5 and all(type(v)==int for v in value)):
                    value=signature(path)
                signatures[len(entries)]=value
                prior[digest]=value
            except Exception:
                skipped+=1
        taken = saved.get(digest, '')
        if not isinstance(taken,str):
            saved.pop(digest,None)
            taken=''
        if dates and kind=='照片' and (digest not in camera or digest not in saved):
            try:
                with metadata(photo_path(entry)) as (info,_,_,_):
                    if digest not in camera:
                        camera[digest]=' '.join(str(info.get(k,''))[:120] for k in (272,42036)).strip()
                    if digest not in saved:
                        taken=capture_time(info)
                        saved[digest]=taken
            except Exception:
                pass
        if digest in saved:
            result[digest] = taken
        # Cache only presentation rows. Always rebuild trusted entries from the live manifest.
        rowkey=(name,size,digest,stamp,taken)
        row=prior_rows.get(rowkey) if prior_rows else None
        if row is None:
            try:
                fallback = datetime.fromtimestamp(float(stamp)).isoformat(' ', timespec='seconds')
            except (ValueError, OSError, OverflowError):
                fallback = ''
            row=[name, size, taken or fallback, bool(taken)]
        else:
            reused+=1
        indexed[rowkey]=row
        items.append(row)
        entries.append(entry)
        if dates or similar:
            b.notify('photos',count=len(entries),total=len(photos))
    if dates:
        cameras.parent.mkdir(parents=True,exist_ok=True)
        cameras.write_text(json.dumps(camera),encoding='utf8')
        cache.parent.mkdir(exist_ok=True, parents=True)
        tmp = cache.with_suffix('.tmp')
        tmp.write_text(json.dumps(result), encoding='utf8')
        os.replace(tmp, cache)
    groups=[]
    if similar:
        groups=cluster(signatures)
        cache.parent.mkdir(exist_ok=True,parents=True)
        tmp=fingerprints.with_suffix('.tmp')
        tmp.write_text(json.dumps({entries[i][2]:v for i,v in signatures.items()}),encoding='utf8')
        os.replace(tmp,fingerprints)
    base=dict(items=items, entries=entries, decoder=bool(Image),
                placeholders=[i for i,e in enumerate(entries) if insights.placeholder(e[0],e[1])],
                _device=state['device'], _revision=state['revision'],
                _indexed=indexed,reused=reused,
                _pairs=pairs, pairs={i:pairs[e[0]][:50] for i,e in enumerate(entries) if e[0] in pairs},
                cameras=[camera.get(e[2],'') for e in entries], kinds=kinds,origins=origins,groups=groups,analyzed=similar,skipped=skipped)
    if view is not None and not similar and not dates:
        view.gallery=base
        view.gallery_key=key
    return dict(base,id=secrets.token_hex(12))


def render(path, large, small=False):
    return dict(data=base64.b64encode(render_bytes(path, large, small)).decode('ascii'))


# Serialize only the compressed JPEG read. Two independent decoders can then
# process pixels without interleaving thousands of small seeks on a spinning disk.
_sequential = threading.Lock()


@contextmanager
def preview_pixels(path):
    if path.suffix.lower() in ('.jpg','.jpeg'):
        with _sequential, path.open('rb') as f:
            size=os.fstat(f.fileno()).st_size
            raw=f.read(size) if 128*1024 <= size <= 24*1024**2 else None
        if raw is not None:
            b.check(len(raw)==size,'图片读取不完整。')
            with io.BytesIO(raw) as stream, open_pixels(path,source=stream) as im:
                yield im
            return
    with open_pixels(path) as im:
        yield im


def render_bytes(path, large, small=False):
    with decoders:
        b.check(Image is not None, '本机缺少 Pillow，无法显示缩略图。')
        try:
            with preview_pixels(path) as im:
                if im.width * im.height > large_image.LIMIT:
                    raise large_image.Large()
                edge = 1920 if large else 180 if small else 360
                # Let libjpeg downsample during decode. Ask for the scaled aspect
                # ratio so portrait photos are not decoded at full resolution.
                if im.format == 'JPEG' and max(im.size) >= 2 * edge:
                    ratio = edge / max(im.size)
                    im.draft('RGB', tuple(max(1, round(n * ratio)) for n in im.size))
                im.thumbnail((edge, edge))
                frame = ImageOps.exif_transpose(im).convert('RGB')
                out = io.BytesIO()
                frame.save(out, 'JPEG', quality=90 if large else 78)
                return out.getvalue()
        except (large_image.Large,Image.DecompressionBombError):
            return large_image.render(path, 1920 if large else 180 if small else 360)[0]
        except ImportError as exc:
            raise ValueError('缺少 DNG 解码组件，请使用最新版或安装 rawpy。') from exc
        except Exception as exc:
            if path.suffix.lower() == '.png':
                raise ValueError('无法解码 PNG，请检查文件格式和完整性。预览失败不会改动原件。') from exc
            raise ValueError('此照片暂不支持预览或内容异常。') from exc

def detail_image(path, *, tiles=False, region=None):
    """Load native pixels on demand. Encode less common formats for the browser."""
    with decoders:
        b.check(Image is not None, '本机缺少 Pillow，无法放大预览。')
        if region is not None:
            return large_image.render(path, 2560, region)
        try:
            with path.open('rb') as stream, open_pixels(path, full=True, source=stream) as im:
                if im.width * im.height > large_image.LIMIT:
                    raise large_image.Large()
                if im.format in ('JPEG', 'PNG', 'WEBP') and os.fstat(stream.fileno()).st_size <= 96*1024**2:
                    stream.seek(0)
                    return stream.read(), Image.MIME[im.format]
                out = io.BytesIO()
                ImageOps.exif_transpose(im).convert('RGB').save(out, 'JPEG', quality=95)
                return out.getvalue(), 'image/jpeg'
        except (large_image.Large,Image.DecompressionBombError):
            return large_image.render(path, 2560, describe=tiles)
        except Exception as exc:
            raise ValueError('无法读取高清预览，请检查原件格式和尺寸。') from exc


def signature(path):
    with decoders, open_pixels(path) as im:
        b.check(im.width*im.height<=85000000,'照片尺寸过大。')
        im.thumbnail((256,256))
        frame=ImageOps.exif_transpose(im).convert('RGB')
        pixels=frame.convert('L').resize((9,8))
        bits=0
        for y in range(8):
            for x in range(8):
                bits=(bits<<1) | (pixels.getpixel((x,y))>pixels.getpixel((x+1,y)))
        return [bits,round(100*frame.width/frame.height),*frame.resize((1,1)).getpixel((0,0))]


def cluster(signatures):
    """Greedy groups. One of four 16-bit bands must match within distance three."""
    buckets={}
    groups={}
    for i,(bits,aspect,*color) in signatures.items():
        b.notify('checkpoint')
        keys=[(k,(bits>>(16*k)) & 65535) for k in range(4)]
        matched=None
        seen=set()
        for key in keys:
            for j in buckets.get(key,()):
                if j in seen:
                    continue
                seen.add(j)
                other,ratio,*rgb=signatures[j]
                if (abs(aspect-ratio)<=4 and (bits^other).bit_count()<=3
                        and max(abs(a-b) for a,b in zip(rgb,color))<=22):
                    matched=j
                    break
            if matched is not None:
                break
        if matched is None:
            for key in keys:
                buckets.setdefault(key,[]).append(i)
        else:
            groups.setdefault(matched,[matched]).append(i)
    return sorted(groups.values(),key=len,reverse=True)


def details(path):
    b.check(Image,'当前缺少 Pillow。')
    try:
        with decoders, metadata(path) as (data, fmt, width, height):
            sub=data.get_ifd(34665) if 34665 in data else {}
            rows=[['格式',fmt or '未知']]
            if width and height:
                rows.append(['分辨率',f'{width} × {height}'])
            for key,label in [(271,'厂商'),(272,'相机型号'),(42036,'镜头'),(36867,'拍摄时间'),
                              (33434,'曝光时间'),(33437,'光圈'),(34855,'ISO'),(37386,'焦距'),
                              (41989,'等效焦距'),(274,'方向'),(305,'软件')]:
                value=sub.get(key,data.get(key))
                if value is None:
                    continue
                text=str(value).strip()[:160]
                if key==33434 and hasattr(value,'denominator'):
                    text=f'{value.numerator}/{value.denominator} 秒'
                elif key in (37386,41989):
                    text+=' mm'
                elif key==33437:
                    text='f/'+text
                rows.append([label,text])
            if 34853 in data:
                rows.append(['GPS','含定位信息（默认隐藏坐标）'])
            return dict(rows=rows)
    except Exception as exc:
        raise ValueError('无法读取此文件的 EXIF 信息。') from exc
