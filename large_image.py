"""Bounded, sequential PNG/JPEG previews. Never give a decoder a user-supplied URL."""
import json
import os
import threading

import backup as b

LIMIT = 85_000_000
MAX_PIXELS = 400_000_000
MAX_SIDE = 65535
MAX_INPUT = 128 * 1024**2
_lock = threading.Lock()


class Large(Exception):
    """The caller must not allocate the complete image."""


def check_size(width, height):
    b.check(0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE
            and width * height <= MAX_PIXELS, '图像超出分块预览安全范围。')


def decoder():
    os.environ.setdefault('VIPS_CONCURRENCY', '2')
    # No operation cache: an operation can hold a reference to the encoded original.
    import pyvips
    pyvips.cache_set_max(0)
    return pyvips


def _load(path):
    vips = decoder()
    with path.open('rb') as src:
        size = os.fstat(src.fileno()).st_size
        b.check(0 < size <= MAX_INPUT, '超大图的文件体积超过 128 MiB。')
        data = src.read(size)
    b.check(len(data) == size, '原图读取不完整。')
    # Sequential loaders only. Interlaced/progressive inputs can require a full
    # frame before the first region can be decoded.
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) >= 33:
        b.check(data[28] == 0, '超大交错 PNG 暂不支持分块。')
        image = vips.Image.pngload_buffer(data, access='sequential', fail_on='error')
    elif data.startswith(b'\xff\xd8\xff'):
        image = vips.Image.jpegload_buffer(data, access='sequential', fail_on='error')
        b.check(not image.get_typeof('interlaced') or not image.get('interlaced'),
                '超大渐进式 JPEG 暂不支持分块。')
    else:
        raise ValueError('超大图仅支持普通 JPEG 和 PNG。')
    check_size(image.width, image.height)
    return image


def _orient(image):
    n = image.get('orientation') if image.get_typeof('orientation') else 1
    return n if n in range(1, 9) else 1


def _source_box(rect, w, h, orientation):
    """Inverse EXIF transform on a rectangle in oriented, native pixel space."""
    x,y,a,bottom = rect
    if orientation >= 5:
        x,y,a,bottom = y,x,bottom,a
    if orientation in (2,3,7,8):
        x = w - x - a
    if orientation in (3,4,6,7):
        y = h - y - bottom
    return x,y,a,bottom


def render(path, edge, region=None, *, describe=False):
    """Return a bounded preview or just the visible tile, never the full bitmap."""
    b.check(type(edge) is int and 1 <= edge <= 2560, '预览尺寸无效。')
    if region is not None:
        b.check(isinstance(region,list) and len(region)==4 and
                all(type(x) is int and 0<=x<=MAX_SIDE for x in region), '分块坐标无效。')
    try:
        with _lock:
            im = _load(path)
            orientation = _orient(im)
            w,h = (im.height,im.width) if orientation>=5 else (im.width,im.height)
            if describe:
                return json.dumps(dict(width=w,height=h)).encode(), 'application/json'
            if region is not None:
                x,y,a,c = region
                b.check(a and c and x+a<=w and y+c<=h, '分块超出图像范围。')
                im = im.crop(*_source_box(region, im.width, im.height, orientation))
            ratio = min(1, edge/max(im.width, im.height))
            if ratio < 1:
                im = im.resize(ratio, kernel='linear')
            if orientation != 1:
                im = im.autorot()
            if im.hasalpha():
                im = im.flatten()
            raw = im.jpegsave_buffer(Q=92 if edge>360 else 80, strip=True)
            return bytes(raw), 'image/jpeg'
    except ValueError:
        raise
    except ImportError as exc:
        raise ValueError('分块预览需要安装 pyvips 和 pyvips-binary。') from exc
    except Exception as exc:
        raise ValueError('无法分块读取此图像，请核对格式和文件完整性。') from exc
