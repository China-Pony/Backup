"""Build the x64 WinForms host. Only the build step needs NuGet access."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parent
VERSION='1.0.3537.50'
HASH='5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa'


def build(output):
    cache=ROOT/'build/webview2.nupkg'
    data=cache.read_bytes() if cache.exists() else b''
    if hashlib.sha256(data).hexdigest()!=HASH:
        url=f'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{VERSION}/microsoft.web.webview2.{VERSION}.nupkg'
        with urllib.request.urlopen(url,timeout=60) as response:
            data=response.read()
        if hashlib.sha256(data).hexdigest()!=HASH:
            raise ValueError('WebView2 SDK checksum mismatch')
        cache.parent.mkdir(exist_ok=True)
        cache.write_bytes(data)
    output.mkdir(parents=True,exist_ok=True)
    refs=['Microsoft.Web.WebView2.'+part+'.dll' for part in ('Core','WinForms')]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in ['lib/net462/'+r for r in refs]+['build/native/x64/WebView2Loader.dll','LICENSE.txt','NOTICE.txt']:
            (output/Path(name).name).write_bytes(z.read(name))
    csc=Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([str(csc),'/nologo','/target:winexe','/platform:x64','/utf8output','/codepage:65001',
                    '/win32icon:'+str(ROOT/'web/logo.ico'),'/resource:'+str(ROOT/'web/logo.ico')+',Backup.ico',
                    '/out:BackupWindow.exe','/r:System.Windows.Forms.dll','/r:System.Drawing.dll',
                    *('/r:'+r for r in refs),str(ROOT/'BackupWindow.cs')],cwd=output,check=True)


if __name__=='__main__':
    build(ROOT/'build/window')
