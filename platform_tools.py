"""Optional, interactive installation of Google's stable Windows platform tools."""
import hashlib
import io
from pathlib import Path
import re
import shutil
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import backup as b


BASE = 'https://dl.google.com/android/repository/'


def stable_package():
    with urllib.request.urlopen(BASE + 'repository2-3.xml', timeout=20) as source:
        index = ET.fromstring(source.read(16 * 1024 * 1024))
    for package in index.findall("remotePackage[@path='platform-tools']"):
        if package.find("channelRef[@ref='channel-0']") is None:
            continue
        item = package.find("archives/archive[host-os='windows']/complete")
        if item is None:
            continue
        name = item.findtext('url', '')
        size = int(item.findtext('size', '0'))
        checksum = item.find('checksum')
        b.check(re.fullmatch(r'platform-tools_r[0-9.]+-win\.zip', name)
                and 0 < size <= 80_000_000 and checksum is not None
                and checksum.get('type') in ('sha1', 'sha256'), '无法识别官方平台工具清单。')
        return name, size, checksum.get('type'), checksum.text
    raise ValueError('Google 清单中没有 Windows 稳定版，请手动配置。')


def install():
    target = b.HERE/'platform-tools'
    b.check(not target.exists(), '程序目录已存在 platform-tools，请检查其中的 adb.exe。')
    b.notify('phase', label='检查 Google 官方软件清单')
    name, size, algorithm, expected = stable_package()
    b.notify('phase', label='下载 Android 平台工具', size=size)
    data = io.BytesIO()
    with urllib.request.urlopen(BASE + name, timeout=25) as response:
        while chunk := response.read(256 * 1024):
            data.write(chunk)
            b.check(data.tell() <= size, '下载文件超过预期大小。')
            b.notify('bytes', count=data.tell())
    b.check(data.tell() == size and hashlib.new(algorithm, data.getbuffer()).hexdigest() == expected,
            '下载内容与 Google 发布清单不符，安装已取消。')
    b.notify('phase', label='验证并准备 ADB')
    with tempfile.TemporaryDirectory(dir=b.HERE, prefix='.pending-') as tmp, zipfile.ZipFile(data) as z:
        # Extract only the ADB runtime and its notices, never arbitrary ZIP paths.
        for filename in ('adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'NOTICE.txt', 'source.properties'):
            with z.open('platform-tools/' + filename) as source, (Path(tmp)/filename).open('xb') as dest:
                shutil.copyfileobj(source, dest)
        b.notify('checkpoint')
        Path(tmp).rename(target)
