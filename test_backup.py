"""Offline regression tests with a simulated phone; no adb required."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import threading
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import backup as b
import adb_stream


def archive(rows):
    f = io.BytesIO()
    with tarfile.open(fileobj=f, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, size, stamp in rows:
            info = tarfile.TarInfo(name)
            info.size = size
            info.mtime = int(str(stamp).split('.')[0])
            tar.addfile(info, io.BytesIO(b'x' * size))
    return f.getvalue()


class IncrementalBackup(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(b, 'ROOT', Path(tmp)/'backup'))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.space = self.enterContext(patch.object(b, 'room'))
        self.send = self.enterContext(patch.object(b, 'transfer', side_effect=self.transfer))
        self.a = ['DCIM/Camera/中文 空格.jpg', 120, '1712345000.1']
        self.b = ['Pictures/WeiXin/同名截图.jpg', 33, '1712345001.0']
        self.c = ['Movies/WeiXin/新视频.mp4', 55, '1712345002.0']

    def transfer(self, rows, f):
        return b.inspect(io.BytesIO(archive(rows)), rows, f)

    def test_preview_add_delete_edit_noop_search(self):
        b.run([self.a, self.b], 'A', preview=True)
        self.assertFalse(b.ROOT.exists())
        b.run([self.a, self.b], 'A', verify_new=True)
        first = b.catalog()[0][0]
        original = first.read_bytes()
        self.space.reset_mock()
        b.run([self.b, self.a], 'A')
        self.space.assert_not_called()
        self.assertEqual(self.send.call_count, 1)
        b.run([self.a, self.c], 'A')
        self.assertEqual(self.send.call_args.args[0], [self.c])
        edit = [*self.a[:2], '1712345000.2']
        with patch.object(b, 'verify', wraps=b.verify) as verify:
            b.run([edit, self.c], 'A', verify_new=True)
            self.assertEqual(len(verify.call_args.args[0]), 1)
        self.assertEqual(self.send.call_args.args[0], [edit])
        b.run([edit, self.c, self.b], 'A')
        self.assertEqual(self.send.call_count, 3)
        self.assertEqual(original, first.read_bytes())
        b.verify(b.catalog())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            b.lookup(b.catalog(), '中文')
        self.assertIn('共找到 2 个版本', output.getvalue())

    def test_interrupted_new_media_resume(self):
        def fail_second(rows, dst):
            if rows == [self.b]:
                dst.write(b'partial')
                raise OSError('unplugged')
            return self.transfer(rows, dst)
        self.send.side_effect = fail_second
        with patch.object(b, 'PART_LIMIT', 120), self.assertRaises(OSError):
            b.run([self.a, self.b], 'A')
        self.assertEqual(len(b.catalog()), 1)
        self.assertFalse(list(b.ROOT.glob('.pending-*')))
        self.send.side_effect = self.transfer
        b.run([self.c, self.a, self.b], 'A', verify_new=True)
        self.assertEqual(self.send.call_args.args[0], [self.c, self.b])
        b.verify(b.catalog())

    def test_legacy_read_and_increment(self):
        legacy = [[self.a[0], self.a[1], 1712345000]]
        b.ROOT.mkdir()
        data = archive(legacy)
        (b.ROOT/'plan.json').write_text(json.dumps(legacy))
        (b.ROOT/'photos-0001.tar').write_bytes(data)
        (b.ROOT/'photos-0001.json').write_text(json.dumps(
            dict(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))))
        b.run([self.a, self.b], 'A')
        self.assertEqual(self.send.call_args.args[0], [self.b])
        b.verify(b.catalog())

    def test_integrity(self):
        b.run([self.a], 'A')
        with self.assertRaisesRegex(ValueError, '其他设备'):
            b.run([self.a], 'B')
        path, meta = b.catalog()[0]
        with path.open('r+b') as f:
            f.seek(512)
            f.write(b'!')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            b.verify(b.catalog())
        (path.parent/'manifest.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, '清单损坏'):
            b.run([self.a, self.b], 'A')

    def test_bad_streams(self):
        data = archive([self.a])
        for raw in (data[:513], data[:1536], archive([self.b]), archive([self.a, self.b])):
            with self.assertRaises((ValueError, tarfile.TarError)):
                b.inspect(io.BytesIO(raw), [self.a])
        with self.assertRaisesRegex(ValueError, '时间'):
            b.inspect(io.BytesIO(data), [[self.a[0], self.a[1], '222.0']])

    def test_inventory(self):
        rows = [self.a, self.b, self.c, ['Download/含\n换行.jpg', 3, '10.4']]
        more = [['Download/not-media.exe', 9, '12.1'], ['DCIM/.thumbnails/file.png', 3, '0.0']]
        raw = ''.join(f'{s} {t} {n}\0' for n, s, t in rows+more).encode()
        with patch.object(b, 'binary_result', return_value=raw):
            self.assertEqual(b.inventory(), sorted(rows))

    def test_multiblock_long_name(self):
        rows = [['DCIM/'+'图片'*30+'.jpg', 1234567, '1721234567.11'], self.a]
        data = archive(rows)
        dst = io.BytesIO()
        digest = b.inspect(io.BytesIO(data), rows, dst)
        self.assertEqual(dst.getvalue(), data)
        self.assertEqual(digest, hashlib.sha256(data).hexdigest())

    def test_rename_and_size(self):
        b.run([self.a, self.b], 'A')
        new = ['DCIM/Camera/新名字.jpg', *self.a[1:]]
        edit = [self.b[0], 900, self.b[2]]
        b.run([new, edit], 'A')
        self.assertEqual(self.send.call_args.args[0], [new, edit])
        b.verify(b.catalog())

    def test_readback_failure_retry_and_no_space(self):
        b.run([self.a], 'A', verify_new=True)
        with patch.object(b, 'verify', side_effect=ValueError('bad disk')):
            with self.assertRaisesRegex(ValueError, 'bad disk'):
                b.run([self.a, self.b], 'A', verify_new=True)
        self.assertEqual(len(b.catalog()), 1)
        self.space.side_effect = ValueError('no space')
        with self.assertRaisesRegex(ValueError, 'no space'):
            b.run([self.a, self.b], 'A')
        self.space.side_effect = None
        digest = hashlib.sha256(b'x' * self.b[1]).hexdigest().encode()
        with patch.object(b, 'binary_result', return_value=digest):
            b.run([self.a, self.b], 'A', verify_new=True)
        self.assertEqual(self.send.call_count, 2)  # Recheck the saved TAR without retransmitting.
        self.assertTrue(b.catalog()[-1][1]['originals_checked'])


class BinaryTransfer(unittest.TestCase):
    def framed(self, payload, stdin, code=0):
        client, server = socket.socketpair()
        header = adb_stream.HEADER
        self.enterContext(patch.dict('os.environ', {'ADB_SERVER_SOCKET':'', 'ANDROID_ADB_SERVER_ADDRESS':''}))
        self.enterContext(patch.object(b, 'SERIAL', 'fixture'))
        self.enterContext(patch.object(socket, 'create_connection', return_value=client))
        received = bytearray()

        def reply():
            with server, server.makefile('rb') as f:
                for _ in range(2):
                    n = int(f.read(4),16)
                    f.read(n)
                    server.sendall(b'OKAY')
                while True:
                    kind, n = header.unpack(f.read(header.size))
                    if kind == adb_stream.CLOSE_STDIN:
                        break
                    received.extend(f.read(n))
                server.sendall(header.pack(adb_stream.STDERR, 3) + b'log')
                for i in range(0,len(payload),16387):
                    block = payload[i:i+16387]
                    server.sendall(header.pack(adb_stream.STDOUT,len(block)) + block)
                server.sendall(header.pack(adb_stream.EXIT,1) + bytes([code]))

        t = threading.Thread(target=reply, daemon=True)
        t.start()
        self.addCleanup(self.assertEqual, received, stdin)
        self.addCleanup(t.join, 2)

    def test_tar_transport(self):
        rows = [['DCIM/Camera/测试 拍摄.jpg', 1000023, '1712345000.7']]
        data = archive(rows)
        self.framed(data, rows[0][0].encode() + b'\0')
        with contextlib.redirect_stdout(io.StringIO()):
            dst = io.BytesIO()
            digest = b.transfer(rows, dst)
            self.assertEqual(dst.getvalue(), data)
            self.assertEqual(digest, hashlib.sha256(data).hexdigest())

    def test_windows_control_bytes_and_multiframe_input(self):
        data = bytes(range(256))*2048 + b'\r\n\n\x1a\0'
        self.framed(data, data)
        self.assertEqual(b.binary_result('cat',data), data)

    def test_nonzero_exit(self):
        self.framed(b'partial', b'files', 1)
        with self.assertRaisesRegex(OSError, 'log'):
            b.binary_result('test', b'files')


if __name__ == '__main__':
    unittest.main()
