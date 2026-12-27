"""Release metadata, verified downloads and allowlisted offline diagnostics."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import urllib.request

import backup as b

VERSION='3.12.0'
REPO='China-Pony/Backup'
API=f'https://api.github.com/repos/{REPO}/releases/latest'
LIMIT=200*1024**2


def version(tag):
    b.check(isinstance(tag,str) and re.fullmatch(r'v\d{1,6}\.\d{1,6}\.\d{1,6}',tag),'版本号无效。')
    return tuple(map(int,tag[1:].split('.')))


def installed():
    return getattr(sys,'frozen',False) and any(b.HERE.glob('unins*.dat'))


def metadata(data,setup):
    tag=data['tag_name']
    newer=version(tag)>version('v'+VERSION)
    result=dict(tag=tag,newer=newer,notes=(data.get('body') or '')[:6000],setup=bool(setup))
    if not newer:
        return result
    name=f'Backup-{tag}-windows-x64'+('-setup.exe' if setup else '.zip')
    asset=next((a for a in data['assets'] if a['name']==name),{})
    url=f'https://github.com/{REPO}/releases/download/{tag}/{name}'
    b.check(not data.get('draft') and not data.get('prerelease')
            and asset.get('browser_download_url')==url and asset.get('state')=='uploaded'
            and re.fullmatch('sha256:[0-9a-f]{64}',asset.get('digest') or '')
            and 0<asset['size']<=LIMIT,'未找到完整的正式版或 SHA-256 摘要。')
    return dict(result,url=url,name=name,size=asset['size'],digest=asset['digest'][7:])


def request(url):
    req=urllib.request.Request(url,headers={'User-Agent':'China-Pony-Backup/'+VERSION})
    return urllib.request.urlopen(req,timeout=25)


def latest():
    with request(API) as response:
        return metadata(json.loads(response.read(2*1024**2)),installed())


def download(release,folder):
    folder.mkdir(exist_ok=True,parents=True)
    target=folder/release['name']
    tmp=None
    try:
        with request(release['url']) as response, tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
            tmp=Path(out.name)
            while block:=response.read(1024**2):
                b.check(out.tell()+len(block)<=release['size'],'更新包大小不符。')
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        with tmp.open('rb') as src:
            b.check(tmp.stat().st_size==release['size'] and
                    hashlib.file_digest(src,'sha256').hexdigest()==release['digest'],'更新包校验失败。')
        os.replace(tmp,target)
        return target
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def diagnostics(controller):
    s=controller.state
    # Never serialize free-form messages, names, history records or paths.
    return dict(version=VERSION,system=platform.system(),release=platform.release(),
                python=platform.python_version(),installed=bool(installed()),adb=bool(b.adb_path()),
                connected=s['connection']=='online',diskAvailable=bool(s.get('storage')),
                busy=controller.busy,automatic=bool(s['automatic']),mirror=s['mode']=='mirror',
                tasks={status:sum(r.get('status')==status for r in controller.history.rows)
                       for status in ('success','error','stopped')})
