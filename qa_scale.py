"""Synthetic database benchmark. No ADB, user settings or original media."""
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
import backup as b
import incremental as inc
import paged_library
import photo_safety
import unified
from types import SimpleNamespace


def measure(label,fn):
    start=time.perf_counter()
    result=fn()
    print(label,round(time.perf_counter()-start,3),'s',flush=True)
    return result


def run(n):
    with tempfile.TemporaryDirectory() as tmp, patch.object(b,'ROOT',Path(tmp)/'backup'):
        print(n,flush=True)
        path=Path(tmp)/'scan-v1'/'test.sqlite3'
        files={f'DCIM/{i%50}/IMG_{i}.jpg':[i,'1710000000.0',f'{i:064x}',i,'1'] for i in range(n)}
        state=dict(files=files,revision='v1',device='test')
        measure('catalog',lambda:inc.record(path,state,time.time()))
        measure('warm',lambda:inc.record(path,state,time.time()))
        assert inc.recent(path,state,time.time())>0
        for i in range(20):
            files[f'DCIM/{i}/IMG_{i}.jpg'][0]+=1
        state['revision']='v2'
        measure('20 changes',lambda:inc.record(path,state,time.time(),'v1',[f'DCIM/{i}/IMG_{i}.jpg' for i in range(20)]))
        local={n:[v[0],v[3]] for n,v in files.items()}
        plan=SimpleNamespace(state=state,local=local,delta=[],new=0,absent=[],missing=[])
        assert not measure('metadata risk',lambda:photo_safety.risk(plan,inc.track(plan)))
        view=SimpleNamespace(state=state,key=('benchmark','volume','v2'),volume='volume',check_current=lambda:None)
        query=lambda opts:paged_library.page(Path(tmp)/'settings.json',view,opts)
        assert len(measure('first page',lambda:query({}))['items'])==60
        assert len(measure('warm page',lambda:query({'offset':120}))['items'])==60
        assert measure('search',lambda:query({'term':'IMG_1234.jpg'}))['page']['total']==1
        with unified.database(SimpleNamespace(settings=Path(tmp)/'settings.json')) as db:
            for member in ('A','B'):
                assert measure('import '+member,lambda:unified.index_rows(db,member,state))==n
            measure('regroup',lambda:unified.regroup(db))
            r=measure('unified page',lambda:unified.page(db,{}))
            assert r['total']==n and r['rows'][0]['locations']==2
            assert measure('100 sequential pages',lambda:sum(len(unified.page(db,{'offset':i*36})['rows'])
                                                            for i in range(100)))==3600
            assert measure('unique',lambda:unified.page(db,{'filter':'only'}))['total']==0
            assert measure('cross search',lambda:unified.page(db,{'term':'IMG_1234.jpg'}))['total']==1


if __name__=='__main__':
    for count in (100000,300000,500000):
        run(count)
