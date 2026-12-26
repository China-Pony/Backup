"""Repeatable UI backend timings on a temporary volume. Never connects to ADB."""
from contextlib import ExitStack, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import backup as b
import destinations
import folder_store as fs
from test_folder_store import Phone
import virtual_albums as albums


def measure(name, fn, phone):
    before=phone.reads
    started=time.perf_counter()
    with redirect_stdout(io.StringIO()):
        fn()
    elapsed=(time.perf_counter()-started)*1000
    print(f'{name:<24} {elapsed:8.1f} ms   recursive phone calls {phone.reads-before}',flush=True)


def run(count, members):
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        phone=Phone(tmp)
        phone.files.clear()
        controller=phone.install(stack)
        stack.enter_context(patch.object(b,'folders',return_value=['DCIM','Movies']))
        controller.state['roots']=['DCIM']
        device=controller.phone()
        b.ROOT.mkdir(exist_ok=True)
        volume=destinations.volume(b.ROOT)
        files={}
        dirs={'DCIM'}
        for i in range(count):
            folder=f'DCIM/Camera{i%24:02d}'
            dirs.add(folder)
            name=f'{folder}/IMG_20260101_{i:06d}.jpg'
            blob=i.to_bytes(4,'big')
            phone.files[name]=blob
            modified=1
            if i<members:
                path=b.ROOT/fs.LIVE/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(blob)
                modified=path.stat().st_mtime_ns
            files[name]=[len(blob),'1710000000.0',sha256(blob).hexdigest(),modified,'000001']
        for i in range(count):
            phone.files[f'Movies/other_{i}.mp4']=b'unrelated'
        index=dict(version=1,device=device,seq=1,revision='a',files=files,directories=sorted(dirs),
                   groups={'000001':{'created':'2026-01-01T00:00:00','checked':True}})
        (b.ROOT/fs.INDEX).write_bytes(fs.envelope(index))
        if members:
            with albums.database(controller.album_db,True) as db:
                db.execute('insert into album values(?,?,?,?,?)',
                           ('id',albums.scope(volume,device),'a','a','v'))
                db.executemany('insert into member(album,path,size,digest) values(?,?,?,?)',
                               (('id',k,v[0],v[2]) for k,v in list(files.items())[:members]))
        print('index',count,'physical files and collection members',members,flush=True)

        def task(name, kind, **params):
            def work():
                controller.start(dict(kind=kind,**params))
                controller.worker.join()
                job=controller.state['job']
                if job['status']!='success':
                    raise RuntimeError(job)
            measure(name,work,phone)

        measure('startup',controller.refresh_catalog,phone)
        measure('refresh',controller.refresh_catalog,phone)
        task('restore check','returnScan')
        assert controller.return_scan['public']['existing']==count
        task('statistics','stats',reuse=True)
        assert controller.reports['stats']['phone']['count']==count
        task('mobile','mobile',browse=True)
        task('mobile again','mobile',browse=True)
        task('gallery','album',videos=True)
        task('gallery again','album',videos=True)
        measure('report serialization',lambda:json.dumps(controller.api(
            dict(op='report',kind='album',id=controller.state['album'])),ensure_ascii=False),phone)


if __name__=='__main__':
    run(50000,0)      # Metadata scaling only. No on-disk originals in this scenario.
    run(5000,5000)    # Complete library with one virtual album and small physical files.
