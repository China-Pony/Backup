"""Validated, portable selection rules. No automatic actions or local paths in exports."""
from fnmatch import fnmatchcase
import backup as b


def rules(value):
    b.check(isinstance(value,dict) and not set(value)-{'patterns','min','max'},'排除规则格式不正确。')
    patterns=value.get('patterns',[])
    low=value.get('min',0)
    high=value.get('max',0)
    b.check(isinstance(patterns,list) and len(patterns)<=64 and
            all(isinstance(p,str) and 0<len(p.strip())<=160 and b.valid_folder(p.strip().rstrip('/'))
                for p in patterns),'最多 64 条排除规则，请使用手机相对路径。')
    b.check(all(type(x)==int and 0<=x<=2**40 for x in (low,high)) and
            (not high or high>=low),'文件大小范围无效。')
    return dict(patterns=list(dict.fromkeys(p.strip().rstrip('/') for p in patterns)),min=low,max=high)


def portable(data):
    b.check(isinstance(data,dict) and set(data)=={'roots','allFiles','check','mode','rules'}
            and type(data['allFiles'])==bool and data['check'] in ('fast','disk','original')
            and data['mode'] in ('append','mirror'),'请选择有效的备份策略文件。')
    return dict(data,roots=b.normalize_roots(data['roots']),rules=rules(data['rules']))


def excluded(config,name,size=None):
    if not config:
        return False
    if size is not None and (size<config['min'] or config['max'] and size>config['max']):
        return True
    if not config['patterns']:
        return False
    path=''
    for part in name.casefold().split('/'):
        path=path+'/'+part if path else part
        for p in config['patterns']:
            if fnmatchcase(path if '/' in p else part,p.casefold()):
                return True
    return False


def filtered(rows,config):
    if not config or not any(config.values()):
        return rows
    result=b.Inventory(directories=(n for n in getattr(rows,'directories',()) if not excluded(config,n)))
    result.ignored=set()
    for row in rows:
        if excluded(config,*row[:2]):
            result.ignored.add(row[0])
        else:
            result.append(row)
    return result


def same(a,b):
    return a==b and getattr(a,'ignored',set())==getattr(b,'ignored',set())
