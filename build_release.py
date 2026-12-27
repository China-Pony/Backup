"""Build release artifacts from a clean Windows checkout."""
import argparse
from importlib import metadata
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

import build_window
from product import VERSION

ROOT=Path(__file__).resolve().parent


def run(*args):
    subprocess.run(args,check=True,timeout=480,cwd=ROOT)


def build(output, *, portable_only=False):
    compiler=shutil.which('iscc') or Path(os.environ['ProgramFiles(x86)'])/'Inno Setup 6/ISCC.exe'
    tag='v'+VERSION
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        run(sys.executable,'-m','PyInstaller','--clean','--noconfirm','--windowed','--onedir',
            '--noupx','--hidden-import','_libvips','--exclude-module','pillow_heif','--collect-binaries','rawpy',
            '--collect-binaries','onnxruntime','--collect-data','cv2','--collect-binaries','cv2',
            '--name','Backup','--icon',str(ROOT/'web/logo.ico'),'--add-data',str(ROOT/'web')+':web','--specpath',d,
            '--distpath',root/'dist','--workpath',root/'work','--log-level','WARN','app.py')
        folder=root/'dist/Backup'
        build_window.build(folder/'window')
        for name in ('LICENSE','使用说明.md','README.en.md'):
            shutil.copy(ROOT/name,folder)
        licenses=folder/'licenses'
        licenses.mkdir()
        shutil.copy(Path(sys.base_prefix)/'LICENSE.txt',licenses/'Python.txt')
        for name in ('Pillow','pyvips','pyvips-binary','PyInstaller','cryptography','cffi','pycparser','pi-heif','rawpy','numpy','opencv-python-headless','onnxruntime-directml','flatbuffers','protobuf','sympy','mpmath'):
            for p in metadata.files(name):
                if p.name.lower().startswith(('license','thirdpartynotices','copying')) and '.dist-info/licenses/' not in str(p) and p.suffix.lower() in ('','.txt','.md'):
                    target=licenses/name/p.name
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy(p.locate(),target)
                if '.dist-info/licenses/' in str(p):
                    rel=str(p).split('.dist-info/licenses/',1)[1]
                    target=licenses/name/rel
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy(p.locate(),target)
        (licenses/'libvips.txt').write_text(
            'This package includes the dynamically linked libvips library from pyvips-binary '
            +metadata.version('pyvips-binary')+'. See https://github.com/libvips/pyvips and '
            'https://github.com/kleisauke/libvips-packaging for the binding and build recipes. '
            'Source: https://github.com/libvips/libvips (LGPL). '
            'https://www.gnu.org/licenses/lgpl-3.0.html',encoding='utf-8')
        out=output/f'Backup-{tag}-windows-x64.zip'
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as archive:
            for p in sorted(folder.rglob('*')):
                if p.is_file():
                    rel=p.relative_to(root/'dist')
                    assert not {'.local','.git','platform-tools','__pycache__'}.intersection(rel.parts)
                    assert p.suffix not in ('.log','.db','.sqlite','.sqlite3')
                    archive.write(p,rel)
        with zipfile.ZipFile(out) as archive:
            assert archive.testzip() is None
            archive.extractall(root/'test')
        run(root/'test/Backup/Backup.exe','--self-test')
        artifacts=[out]
        if not portable_only:
            run(compiler,'/Qp','/DReleaseVersion='+VERSION,'/DBundle='+str(folder),
                '/DOutput='+str(output),ROOT/'installer.iss')
            artifacts.append(output/(out.stem+'-setup.exe'))
        (output/'SHA256SUMS.txt').write_text(''.join(
            hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in artifacts),encoding='ascii')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output', type=Path, nargs='?', default=Path('dist'))
    parser.add_argument('--portable-only', action='store_true', help='Build and self-test just the portable ZIP')
    args=parser.parse_args()
    build(args.output.resolve(), portable_only=args.portable_only)
