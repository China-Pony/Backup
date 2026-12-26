"""Device-neutral, read-only Android probes and streaming compatibility paths."""
import hashlib
import re
import shlex
import tarfile

PROPERTIES={
    'brand':'ro.product.brand','maker':'ro.product.manufacturer','sdk':'ro.build.version.sdk',
    'market':'ro.product.marketname','product':'ro.product.model',
    'hyper':'ro.mi.os.version.name','miui':'ro.miui.ui.version.name',
    'one':'ro.build.version.oneui','color':'ro.build.version.opporom',
    'origin':'ro.vivo.os.name','vivo':'ro.vivo.os.version',
    'magic':'ro.build.version.magic','emui':'ro.build.version.emui',
    'oxygen':'ro.oxygen.version','realme':'ro.build.version.realmeui',
    'display':'ro.build.display.id','oplus':'ro.build.version.oplusrom',
}
PROPS='; '.join('getprop '+v for v in PROPERTIES.values())
COMMON=('DCIM','Pictures','Movies','Download','Downloads','MIUI/Gallery/cloud/owner',
        'Tencent/MicroMsg/WeiXin','tencent/QQ_Images','Android/media','WhatsApp/Media',
        'Telegram','Camera','Screenshots','ScreenRecorder','Huawei Share','Bluetooth','ShareMe',
        'vivoShare','OnePlus Share','Samsung/Quick Share')
PROBE=r"""cd /sdcard || exit 1
if [ -r . ] && [ -x . ]; then echo storage; fi
echo "scan:$(toybox find . -maxdepth 0 -printf '%s %T@' 2>/dev/null)"
if [ "$(toybox find . -maxdepth 0 -name . -prune -print 2>/dev/null)" = . ]; then echo prune; fi
echo "stat:$(find . -maxdepth 0 -exec sh -c 'stat -c "%s %Y" "$1"' sh {} + 2>/dev/null)"
if [ "$(printf 'abc' | toybox dd bs=1 skip=1 2>/dev/null)" = bc ]; then echo seek; fi
if [ "$(printf 'abc' | cat)" = abc ]; then echo cat; fi
if [ "$(printf '/dev/null\0' | toybox xargs -0 -n 64 toybox sha256sum -b 2>/dev/null)" = e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 ]; then echo hash; fi
if (cd /system && printf 'bin/sh\0' | toybox tar -cf - --null -T - >/dev/null 2>/dev/null); then echo tar; fi
if command -v content >/dev/null; then echo media; fi
"""+'for d in '+' '.join(map(shlex.quote,COMMON))+'; do if [ -d "$d" ]; then echo "dir:$d"; fi; done; echo end'
FEATURES=('storage','scan','stat','seek','cat','hash','tar','media','prune')


def capabilities(raw):
    lines=raw.decode('ascii',errors='replace').splitlines()
    if not lines or lines[-1]!='end':
        raise ValueError('未完成手机能力检测，请解锁手机并重新连接。')
    found={name:name in lines for name in FEATURES}
    for tag in ('scan','stat'):
        if any(s.startswith(tag+':') for s in lines):
            found[tag]=any(re.fullmatch(tag+r':\d+ -?\d+(?:\.\d+)?',s) for s in lines)
    return found


def common(raw):
    found={line[4:] for line in raw.decode('utf8',errors='replace').splitlines() if line.startswith('dir:')}
    return [name for name in COMMON if name in found]


def identify(raw):
    values=raw.decode('utf8',errors='replace').splitlines()
    props=dict(zip(PROPERTIES,(v.strip()[:100] for v in values)))
    get=lambda k:props.get(k,'')
    brand=get('brand') or get('maker')
    model=get('market') or get('product')
    os_name=''
    for field,label in [('hyper','HyperOS'),('miui','MIUI'),('one','One UI'),('magic','MagicOS'),
                        ('realme','realme UI'),('oxygen','OxygenOS'),('origin',''),('vivo',''),
                        ('color','ColorOS'),('oplus','ColorOS'),('emui','EMUI')]:
        value=get(field)
        if not value:
            continue
        if field=='one' and value.isdigit() and len(value)>=5:
            value=str(int(value)//10000)+'.'+str((int(value)//100)%100)
        if field=='emui' and brand.casefold()=='honor' and 'magic' not in value.lower():
            continue
        if field=='hyper' and value.startswith('OS'):
            value=value[2:]
        os_name=value if not label or label.lower() in value.lower() else label+' '+value
        break
    if not os_name:
        match=re.search(r'(OriginOS|Funtouch OS|Flyme|MagicOS|ColorOS|OxygenOS|realme UI|HarmonyOS)\s*[\d.]*',get('display'),re.I)
        os_name=match[0].strip() if match else ''
    sdk=int(get('sdk')) if get('sdk').isascii() and get('sdk').isdigit() else 0
    filename=re.sub(r'[\x00-\x1f<>:"/\\|?*]','_',model or brand)[:54].strip(' .')
    if not filename or re.match(r'(?i)^(con|prn|aux|nul|com\d|lpt\d)(?:\.|$)',filename):
        filename='Android'
    return dict(brand=brand,model=model,os=os_name,sdk=sdk,suggested=filename)


def require(caps, writing=False):
    if not caps.get('storage') or not (caps.get('scan') or caps.get('stat')):
        raise ValueError('无法安全读取完整目录清单，请检查共享存储权限及 find、stat 支持。')
    if writing and not caps.get('cat') and not all(caps.get(k) for k in ('tar','hash','seek')):
        raise ValueError('手机缺少安全传输或原件校验所需的命令，已停止备份。')


def fallback_find(target,root_only=False):
    # NUL delimiters preserve whitespace and newlines. An unsuccessful -exec +
    # causes find to return non-zero, so the caller cannot mirror a partial scan.
    action=r'''for p do
if [ -d "$p" ]; then printf 'D %s\0' "$p" || exit 1
elif [ -f "$p" ]; then
meta=$(stat -c '%s %Y' "$p") || exit 1
printf '%s %s\0' "$meta" "$p" || exit 1
else exit 1; fi
done'''
    condition='-maxdepth 1 -type f' if root_only else r'\( -type d -o -type f \)'
    return 'find '+target+' '+condition+' -exec sh -c '+shlex.quote(action)+' sh {} +'


def chunks(row,stream,skip=0):
    name,size,_=row
    cmd='cd /sdcard && cat '+shlex.quote('./'+name)
    with stream(cmd,b'') as src:
        remaining=size
        while remaining:
            block=src.read(min(remaining,1024*1024))
            if not block:
                raise ValueError('文件读取不完整，请重新扫描。')
            remaining-=len(block)
            if skip<len(block):
                yield block[skip:]
            skip=max(0,skip-len(block))
        if src.read(1):
            raise ValueError('文件大小已变化，请重新扫描。')


def hashes(rows,stream):
    for row in rows:
        digest=hashlib.sha256()
        for block in chunks(row,stream):
            digest.update(block)
        yield digest.hexdigest()


class CompatibleTar:
    """Produce a checked tar stream on the PC when Android lacks tar --null."""
    def __init__(self,rows,stream):
        self.pending=bytearray()
        self.blocks=self.generate(rows,stream)

    def generate(self,rows,stream):
        for name,size,stamp in rows:
            entry=tarfile.TarInfo(name)
            entry.size=size
            entry.mtime=int(str(stamp).split('.')[0])
            yield entry.tobuf(format=tarfile.PAX_FORMAT,encoding='utf8')
            yield from chunks((name,size,stamp),stream)
            yield bytes(-size%512)
        yield bytes(1024)

    def read(self,n):
        while len(self.pending)<n:
            block=next(self.blocks,None)
            if block is None:
                break
            self.pending.extend(block)
        data=bytes(self.pending[:n])
        del self.pending[:n]
        return data

    def close(self):
        self.blocks.close()
