"""Private, loopback-only browser interface. Run with Python 3.13 on Windows."""
import json
import hmac
import os
from pathlib import Path
import re
import secrets
import sys
import time
import windowing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from desktop import Controller
import backup

HERE = Path(__file__).resolve().parent
ASSETS = {'/': ('index.html','text/html'), '/app.js': ('app.js','text/javascript'),
          '/style.css': ('style.css','text/css'), '/media.svg': ('media.svg','image/svg+xml'),
          '/previews.js': ('previews.js','text/javascript'),
          '/vision.js': ('vision.js','text/javascript'),
          '/studio.js': ('studio.js','text/javascript'),
          '/collections.js': ('collections.js','text/javascript'),
          '/language.js': ('language.js','text/javascript'), '/logo.svg': ('logo.svg','image/svg+xml')}


def video_url(server,album,index):
    route=f'/video/{album}/{index}'
    sig=hmac.digest(server.token.encode(),route.encode(),'sha256').hex()
    return route+'/'+sig


def byte_range(header,size):
    if header is None:
        return 0,size
    m=re.fullmatch(r'bytes=(\d{0,20})-(\d{0,20})',header)
    if m and (m[1] or m[2]):
        start=int(m[1]) if m[1] else max(0,size-int(m[2]))
        stop=min(size,int(m[2])+1) if m[1] and m[2] else size
        if start<stop:
            return start,stop
    raise ValueError('无效视频范围。')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_bytes(self, code, data, mime='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
        try:
            self.end_headers()
            self.wfile.write(data)
        except ConnectionError:
            # Browsers cancel outstanding thumbnail requests when a view closes.
            self.close_connection = True

    def stream(self,album,index):
        if (self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'
                or not secrets.compare_digest(self.path,video_url(self.server,album,index))):
            return self.send_bytes(403,b'{}')
        try:
            stream=self.server.controller.video_file(album,index)
        except (OSError,ValueError):
            return self.send_bytes(404,b'{}')
        with stream:
            size=os.fstat(stream.fileno()).st_size
            header=self.headers.get('Range')
            try:
                start,stop=byte_range(header,size)
            except ValueError:
                self.send_response(416)
                self.send_header('Content-Range',f'bytes */{size}')
                self.end_headers()
                return
            mime={'.webm':'video/webm','.mov':'video/quicktime','.mkv':'video/x-matroska',
                  '.mp4':'video/mp4','.m4v':'video/mp4','.3gp':'video/3gpp'}
            self.send_response(206 if header else 200)
            self.send_header('Content-Type',mime.get(Path(stream.name).suffix.lower(),'application/octet-stream'))
            self.send_header('Content-Length',str(stop-start))
            self.send_header('Cache-Control','no-store')
            self.send_header('Cross-Origin-Resource-Policy','same-origin')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Accept-Ranges','bytes')
            if header:
                self.send_header('Content-Range',f'bytes {start}-{stop-1}/{size}')
            self.end_headers()
            stream.seek(start)
            try:
                self.connection.settimeout(30)
                while start<stop:
                    block=stream.read(min(stop-start,262144))
                    if not block:
                        break
                    self.wfile.write(block)
                    start+=len(block)
            except OSError:
                return  # A seek or closed preview cancels the previous request.

    def do_GET(self):
        match=re.fullmatch('/video/([0-9a-f]{24})/([0-9]{1,10})/[a-f0-9]{64}',self.path)
        if match and self.headers.get('Host')==self.server.host:
            return self.stream(match[1],int(match[2]))
        if self.headers.get('Host') != self.server.host or self.path not in ASSETS:
            return self.send_bytes(404, b'{}')
        name, mime = ASSETS[self.path]
        self.send_bytes(200, (HERE/'web'/name).read_bytes(), mime)

    def do_POST(self):
        if (self.path != '/api' or self.headers.get('Host') != self.server.host or
                self.headers.get('Origin') != 'http://'+self.server.host or
                not secrets.compare_digest(self.headers.get('X-Session','').encode(), self.server.token.encode())
                or self.headers.get_content_type() != 'application/json'):
            # On Windows, closing with unread POST data can reset the socket
            # before the browser receives 403. Discard small bodies unparsed.
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if 0 < length <= 65536:
                    self.connection.settimeout(1)
                    self.rfile.read(length)
            except (ValueError, OSError):
                pass
            return self.send_bytes(403, b'{}')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024 * 1024:
                raise ValueError('请求长度错误。')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or (length > 65536 and data.get('op') != 'collection' and not (data.get('op')=='start' and data.get('kind')=='aiRun')):
                raise ValueError('请求格式错误。')
            self.server.last_seen = time.monotonic()
            result = self.server.controller.api(data)
            if data.get('op')=='detailImage':
                return self.send_bytes(200, *result)
            if data.get('op')=='video':
                result['url']=video_url(self.server,data['id'],data['index'])
            raw = json.dumps(result, ensure_ascii=False).encode()
        except (ValueError, TypeError, OSError, KeyError) as exc:
            return self.send_bytes(400, json.dumps(dict(error=str(exc))).encode())
        self.send_bytes(200, raw)


def make_server(controller):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.controller = controller
    server.token = secrets.token_hex(32)
    server.host = '127.0.0.1:' + str(server.server_port)
    server.url = f'http://{server.host}/#{server.token}'
    server.last_seen = time.monotonic()
    server.timeout = 1
    return server


def launch():
    import msvcrt
    import product
    if product.installed():
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None,False,'ChinaPony.Backup.Installed')
    runtime = backup.HERE/'.local'
    runtime.mkdir(exist_ok=True)
    with (runtime/'session').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            lock.seek(1)
            url = lock.read().decode('ascii')
            if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}/#[0-9a-f]{64}', url):
                raise RuntimeError('窗口正在启动，请稍后再试。')
            pref=runtime/'settings.json'
            options=json.loads(pref.read_text(encoding='utf8')) if pref.exists() else {}
            windowing.open_window(url,options.get('standalone',True))
            return
        controller = Controller()
        with make_server(controller) as server:
            lock.truncate(0)
            lock.write(b' '+server.url.encode('ascii'))
            lock.flush()
            tray=windowing.Tray()
            try:
                controller.start({'kind':'refresh'})
                if not windowing.open_window(server.url,controller.state['standalone']):
                    raise RuntimeError('请先设置默认浏览器。')
                while not controller.exiting:
                    mode=tray.tick(controller,server.url)
                    idle=time.monotonic()-server.last_seen
                    if mode=='quit' or (not mode and not controller.busy and idle>=240):
                        break
                    if mode and idle>12 and not controller.busy:
                        with controller.lock:
                            if controller.power.pending:
                                if idle>75:
                                    controller.api(dict(op='cancelPower'))
                            elif controller.auto_device or controller.state['patrol']:
                                controller.ping()
                    server.handle_request()
            finally:
                tray.close()
                lock.truncate(0)


def self_test():
    """Exercise packaged resources and loopback serving without contacting a phone."""
    import threading
    import urllib.request
    from PIL import Image
    import tempfile
    import vault
    import virtual_albums
    import io
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'sample'
        key=vault.unlock(Path(d),'self-test-only',True)
        with path.open('xb') as output:
            ref=vault.encrypt(key,'sample',io.BytesIO(b'backup'),output)
        if vault.decrypt(key,'sample',path,6)!=ref:
            raise RuntimeError('Vault self-test failed')
        # Exercise the bundled SQLite runtime with an isolated collection.
        report = dict(_device='test', _scope='test', _unavailable=set(),
                      entries=[('test.jpg', 1, '0'*64, 0)])
        db = Path(d)/'albums.sqlite3'
        virtual_albums.edit(db, report, dict(action='create', title='Test', selection='AQ=='))
        with virtual_albums.database(db) as connection:
            if virtual_albums.read_all(connection, report)[0]['rows'] != [0]:
                raise RuntimeError('Album index self-test failed')
    if getattr(sys,'frozen',False):
        import vision_engine as engine
        if not (Path(engine.cv2.data.haarcascades)/'haarcascade_eye_tree_eyeglasses.xml').is_file() or not engine.ort.get_available_providers():
            raise RuntimeError('Analysis runtime unavailable')
        import pi_heif
        import rawpy
        if not pi_heif.libheif_info()['decoders'].get('libde265') or not rawpy.libraw_version:
            raise RuntimeError('HEIC/DNG decoder unavailable')
    Image.init()
    if 'JPEG' not in Image.OPEN:
        raise RuntimeError('JPEG support unavailable')
    with make_server(None) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for route in ASSETS:
                with opener.open('http://' + server.host + route, timeout=5) as response:
                    data=response.read()
                    if route=='/' and set(re.findall(r'<script[^>]*src="([^"]+)"',data.decode()))-ASSETS.keys():
                        raise RuntimeError('Missing web script route')
                    if not data:
                        raise RuntimeError('Missing asset ' + route)
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        self_test()
        sys.exit(0)
    try:
        launch()
    except Exception as exc:
        if sys.stderr is None and os.name == 'nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(exc), '相册备份启动失败', 16)
        else:
            raise
