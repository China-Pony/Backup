"""Binary shell v2 transport through the local, already-authorized USB ADB server.

The Windows adb shell CLI can translate LF on stdout and treat Ctrl-Z on
stdin as EOF. Feed filenames and consume TAR frames without a text layer.
"""
import os
import socket
import struct
from contextlib import suppress
from threading import Thread


HEADER = struct.Struct('<BI')
STDIN, STDOUT, STDERR, EXIT, CLOSE_STDIN = range(5)


class Disconnected(OSError):
    """Only transport errors are eligible for automatic reconnect."""


class BinaryShell:
    def __init__(self, serial, command, data):
        self.serial = serial
        self.command = command
        self.data = data
        self.stderr = bytearray()
        self.pending = bytearray()
        self.code = None
        self.writer = None
        self.send_error = None

    def __enter__(self):
        if os.getenv('ADB_SERVER_SOCKET') or os.getenv('ANDROID_ADB_SERVER_ADDRESS'):
            raise ValueError('二进制备份需要本机默认 ADB 服务，请检查 ADB 环境变量。')
        port = int(os.getenv('ANDROID_ADB_SERVER_PORT', '5037'))
        try:
            self.conn = socket.create_connection(('127.0.0.1', port), timeout=10)
        except OSError as exc:
            raise Disconnected('无法连接本机 ADB 服务。') from exc
        self.source = self.conn.makefile('rb', buffering=256*1024)
        try:
            self.request('host:transport:' + self.serial)
            self.request('shell,v2,raw:' + self.command)
            self.conn.settimeout(getattr(self.data,'timeout',180))
            self.writer = Thread(target=self.send, daemon=True)
            self.writer.start()
            return self
        except OSError as exc:
            self.close()
            raise Disconnected(str(exc)) from exc
        except BaseException:
            self.close()
            raise

    def exact(self, n):
        try:
            block = self.source.read(n)
        except OSError as exc:
            raise Disconnected('ADB 连接中断或读取超时。') from exc
        if len(block) != n:
            raise Disconnected('ADB 数据流中断，未收到完整的手机响应。')
        return block

    def request(self, message):
        msg = message.encode()
        if len(msg) > 65535:
            raise ValueError('手机命令过长，请减少选定目录。')
        self.conn.sendall(f'{len(msg):04x}'.encode() + msg)
        status = self.exact(4)
        if status == b'FAIL':
            raise OSError(self.exact(int(self.exact(4),16)).decode(errors='replace'))
        if status != b'OKAY':
            raise OSError('ADB 服务响应异常。')

    def send(self):
        try:
            chunks = (self.data[start:start+32768] for start in range(0,len(self.data),32768)) if isinstance(
                self.data,(bytes,bytearray)) else iter(self.data)
            for chunk in chunks:
                if not 0<len(chunk)<=32768:
                    raise ValueError('ADB 输入帧长度无效。')
                self.conn.sendall(HEADER.pack(STDIN, len(chunk)) + chunk)
            self.conn.sendall(HEADER.pack(CLOSE_STDIN, 0))
        except Exception as exc:
            self.send_error = exc
            self.kill()

    def read(self, n):
        while self.code is None and len(self.pending) < n:
            kind, length = HEADER.unpack(self.exact(HEADER.size))
            if length > 16*1024*1024:
                raise OSError('ADB 分帧长度异常。')
            data = self.exact(length)
            if kind == STDOUT:
                self.pending.extend(data)
            elif kind == STDERR:
                self.stderr.extend(data[:max(0, 1024-len(self.stderr))])
            elif kind == EXIT:
                if len(data) != 1:
                    raise OSError('ADB 命令缺少退出状态。')
                self.code = data[0]
                self.writer.join()
                if self.code:
                    raise OSError(f'手机命令失败（{self.code}）。' + self.stderr.decode(errors='replace'))
                if self.send_error:
                    raise Disconnected('向手机发送数据时断开。') from self.send_error
            elif kind != CLOSE_STDIN:
                raise OSError('ADB 返回了未知类型的分帧。')
        block = bytes(self.pending[:n])
        del self.pending[:n]
        return block

    def poll(self):
        return self.code

    def kill(self):
        with suppress(OSError):
            self.conn.shutdown(socket.SHUT_RDWR)

    def close(self):
        self.kill()
        self.source.close()
        self.conn.close()
        if self.writer and self.writer.is_alive():
            self.writer.join(timeout=2)

    def __exit__(self, *args):
        self.close()
