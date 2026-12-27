"""Isolated Edge gallery regression. Requires the same environment as qa_ui.py."""
from contextlib import ExitStack
import io
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageOps

import app
import backup as b
import folder_store
import health
from sample_video import make_clip
from test_folder_store import Phone


def sample(i):
    """Generate distinguishable, EXIF-dated JPEG fixtures without personal media."""
    colors = [
        ('#305e84', '#f8ba82', '#183953'), ('#ae766d', '#fddbb3', '#582e42'),
        ('#437994', '#b7dee2', '#255461'), ('#6e7393', '#ecc2ce', '#3c465e'),
        ('#236a73', '#b1d6b5', '#183c45'), ('#526586', '#ffcc96', '#434063'),
    ]
    sky, horizon, hill = colors[i % len(colors)]
    w, h = (1560, 2400) if i % 4 == 1 else (2400, 1560)
    im = ImageOps.colorize(Image.linear_gradient('L').resize((w, h)), sky, horizon)
    draw = ImageDraw.Draw(im)
    x, y = (i * 431) % (w - 800) + 400, h // 3 + 50 * (i % 4)
    draw.ellipse((x - 126, y - 126, x + 126, y + 126), fill='#fff2cf')
    ridge = [(k, h // 2 + (k * (i + 31)) % 530) for k in range(0, w + 350, 350)]
    draw.polygon([(0, h)] + ridge + [(w, h)], fill=hill)
    draw.rectangle((0, int(h * .8), w, h), fill=horizon)
    for j in range(5):
        dy = int(h * .82) + j * 35
        draw.line((x - 63 + j * 12, dy, x + 63 - j * 12, dy), fill='#fff2cf', width=10)
    exif = Image.Exif()
    exif[271] = 'Test camera'
    exif[36867] = f'2025:06:{25-i//5:02} 12:00:{59-i%5:02}'
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=90, exif=exif)
    return out.getvalue()


def main():
    here = Path(__file__).resolve().parent
    output = here / 'build' / 'ui-review'
    output.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        phone = Phone(stack.enter_context(tempfile.TemporaryDirectory()))
        phone.files = {f'DCIM/Camera/IMG_{i:04}.jpg': sample(i) for i in range(60)}
        phone.files['DCIM/Camera/MOV_0001.webm'] = make_clip()
        ctrl = phone.install(stack)
        ctrl.state.update(roots=['DCIM'], welcome=False)
        stack.enter_context(patch.object(health, 'measure', return_value={'risk': False}))
        ctrl.ping(force=True)
        for kind in ('scan', 'backup', 'album'):
            ctrl.start(dict(kind=kind, preview=(ctrl.state['preview'] or {}).get('id'),
                            dates=True, videos=True))
            ctrl.worker.join(30)
            assert ctrl.state['job']['status'] == 'success', ctrl.state['job']
        ctrl.state['job'] = None
        server = stack.enter_context(app.make_server(ctrl))
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            subprocess.run(['node', str(here / 'qa_gallery.cjs')], check=True, timeout=110,
                           env=dict(os.environ, TEST_URL=server.url, UI_SCREENSHOTS=str(output)))
            for name, blob in phone.files.items():
                assert (b.ROOT / folder_store.LIVE / name).read_bytes() == blob
            print('All 61 original files unchanged')
        finally:
            server.shutdown()
            ctrl.cancel()
            ctrl.worker.join(10)


if __name__ == '__main__':
    main()
