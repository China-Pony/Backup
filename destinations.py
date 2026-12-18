"""Windows local drive discovery and read-only backup directory selection."""
import ctypes
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat


def units(path):
    """Windows limits count UTF-16 code units, including surrogate pairs."""
    return len(str(path).encode('utf-16-le', errors='surrogatepass')) // 2


def native(path):
    """Internal filesystem calls only. Never accept device paths from the UI."""
    if os.name == 'nt' and path.is_absolute() and re.fullmatch('[A-Za-z]:', path.drive):
        if '..' in path.parts:
            raise ValueError('路径不能包含上级目录。')
        return Path('\\\\?\\' + str(path))
    return path


def parse(value):
    """Validate syntax even when a remembered USB disk is currently offline."""
    if not isinstance(value, str) or not 0 < len(value) <= 2048 or '\0' in value:
        raise ValueError('请输入电脑上的完整文件夹路径。')
    path = Path(value)
    if not path.is_absolute() or (os.name == 'nt' and not re.fullmatch('[A-Za-z]:', path.drive)):
        raise ValueError('请使用带盘符的本地绝对路径，例如 D:\\手机备份。')
    for part in path.parts[1:]:
        reserved = (os.path.isreserved(part) if hasattr(os.path, 'isreserved')
                    else PureWindowsPath(part).is_reserved())
        if reserved or units(part)>255 or part.endswith((' ', '.')) or re.search(r'[<>:"|?*\x00-\x1f]', part):
            raise ValueError('路径中有 Windows 不支持的名称：' + part)
    return path


def volume(path):
    kind=ctypes.windll.kernel32.GetDriveTypeW(path.anchor) if os.name=='nt' else 3
    if kind==4:
        buf=ctypes.create_unicode_buffer(32768)
        size=ctypes.c_ulong(len(buf))
        if ctypes.windll.mpr.WNetGetConnectionW(path.drive,buf,ctypes.byref(size)) or not buf.value.startswith('\\\\'):
            raise ValueError('无法确认网络驱动器对应的共享，请重新映射。')
        identity=buf.value.casefold()+'|'+str(os.stat(path.anchor).st_dev)
        return 'nas-'+hashlib.sha256(identity.encode()).hexdigest()
    if kind not in (2, 3):
        raise ValueError('请接入本地硬盘或移动硬盘，或重新选择备份位置。')
    # st_dev can exceed the exact integer range of a JavaScript Number.
    return str(os.stat(path.anchor).st_dev)


def drives():
    result = []
    for anchor in os.listdrives() if os.name == 'nt' else ['/']:
        path = Path(anchor)
        try:
            identity = volume(path)
            usage = shutil.disk_usage(anchor)
        except (OSError, ValueError):
            continue
        result.append(dict(path=anchor, drive=path.drive or anchor, volume=identity,
                           network=identity.startswith('nas-'), free=usage.free, total=usage.total))
    return result


def check(path, expected=None):
    identity = volume(path)
    if expected is not None and identity != expected:
        raise ValueError('此盘符对应的磁盘已更换。请重新选择保存位置并核对备份。')
    for folder in [*reversed(path.parents), path]:
        try:
            info = native(folder).lstat()
        except FileNotFoundError:
            break
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('请选择实际文件夹，路径不能经过链接或挂载点。')
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('路径指向文件，请选择文件夹。')
    return identity


def plain_target(path):
    for folder in (path,*path.parents):
        if ((folder/'vault-v1').exists() or
                (folder==path and folder.is_dir() and any(folder.glob('*.snapshot')) and any(folder.glob('*.blob')))):
            raise ValueError('不能将明文写入加密副本目录，请选择独立位置。')


def backup_root(path, live, bin_name, *, encrypted=False):
    """Recognize a selected live folder, but never nest a backup inside it."""
    check(path)
    if not encrypted:
        plain_target(path)
    if path.name.casefold() in (live.casefold(), bin_name.casefold()) and (
            (path.parent/'.folder-index.json').exists() or (path.parent/'.folder-transaction.json').exists()):
        path = path.parent
    for part in path.parts[1:]:
        if (part.casefold() in (live.casefold(), bin_name.casefold()) or
                part.lower().startswith(('.resume-', '.pending-')) or re.fullmatch(r'pack-\d{6}', part, re.I)):
            raise ValueError('请选备份根目录，不能在原图、回收区或分包内再创建备份。')
    return path


def children(path, excluded):
    if not path.exists():
        return []
    result = []
    with os.scandir(path) as entries:
        for entry in entries:
            try:
                if (entry.name in excluded or entry.name.startswith(('.resume-', '.pending-'))
                        or re.fullmatch(r'pack-\d{6}', entry.name)
                        or not entry.is_dir(follow_symlinks=False) or entry.is_junction()
                        or getattr(entry.stat(follow_symlinks=False), 'st_file_attributes', 0)
                        & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)):
                    continue
                result.append(entry.name)
            except OSError:
                continue
    return sorted(result, key=str.casefold)
