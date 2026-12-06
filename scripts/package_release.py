"""Package only the public tree. No hosting credentials, local Git history or caches are copied."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from shutil import copy2, copytree
import json
import os
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ROOT=Path(__file__).resolve().parents[1]
DIST=ROOT/'dist'
DOWNLOADS=DIST/'downloads'
ZIP=DOWNLOADS/'power-observatory-source.zip'
GIT_BUNDLE=DOWNLOADS/'norway-power-observatory.bundle'
STATIC_GIT=DIST/'source.git'


def source_files():
    allowed_files={ROOT/n for n in ('README.md','CONTRIBUTING.md','CITATION.cff','NOTICE.md','LICENSE','.gitignore')}
    for root in (ROOT/'scripts', ROOT/'research', ROOT/'dist', ROOT/'docs', ROOT/'.github'):
        for path in root.rglob('*'):
            if path.is_file() and not path.is_symlink() and not any(p.startswith('.') for p in path.relative_to(root).parts):
                allowed_files.add(path)
    return sorted(p for p in allowed_files if p not in (ZIP,GIT_BUNDLE) and not p.is_relative_to(STATIC_GIT) and '__pycache__' not in p.parts and p.suffix!='.pyc')


def package():
    DOWNLOADS.mkdir(exist_ok=True)
    # Treat issue times in the source as data. This makes the authorship metadata and ZIP reproducible.
    stamp=json.loads((DIST/'data/price-forecast-2026-12-07.json').read_text())['origin']
    for folder in ('forward','regional','model-lab','combinations'):
        for record in sorted((DIST/'data'/folder).glob('*.json')):
            fields=json.loads(record.read_text())
            candidate=fields.get('scoredAt') or fields.get('origin') or fields.get('issuedAt') or fields.get('observedAt') or stamp
            if datetime.fromisoformat(candidate)>datetime.fromisoformat(stamp):stamp=candidate
    runs=sorted((DIST/'data/runs').glob('*.json'))
    if runs:
        last=json.loads(runs[-1].read_text())['finishedAt']
        if datetime.fromisoformat(last)>datetime.fromisoformat(stamp):stamp=last
    epoch=datetime.fromisoformat(stamp).astimezone(timezone.utc)
    paths=source_files()
    with tempfile.TemporaryDirectory() as directory:
        tmp=Path(directory);repo=tmp/'public-tree';repo.mkdir();bundle=tmp/'release.bundle';zipped=tmp/'release.zip'
        with ZipFile(zipped,'w',ZIP_DEFLATED,compresslevel=7) as archive:
            for path in paths:
                rel=path.relative_to(ROOT);target=repo/rel;target.parent.mkdir(parents=True,exist_ok=True);copy2(path,target)
                info=ZipInfo(rel.as_posix(),epoch.timetuple()[:6]);info.compress_type=ZIP_DEFLATED;info.external_attr=0o100644<<16
                archive.writestr(info,path.read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=7)
        with ZipFile(zipped) as archive:
            assert archive.testzip() is None
        env={**os.environ,'GIT_AUTHOR_NAME':'Mohammad Allahdadi','GIT_COMMITTER_NAME':'Mohammad Allahdadi','GIT_AUTHOR_EMAIL':'opensource@norway-power-observatory.invalid','GIT_COMMITTER_EMAIL':'opensource@norway-power-observatory.invalid','GIT_AUTHOR_DATE':stamp,'GIT_COMMITTER_DATE':stamp,'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull}
        def git(*args):
            return subprocess.run(['git',*args],cwd=repo,env=env,check=True,capture_output=True,text=True).stdout.strip()
        git('init','-b','main')
        if GIT_BUNDLE.exists():
            git('fetch',str(GIT_BUNDLE),'refs/heads/main:refs/heads/main','--update-head-ok')
        git('add','--all')
        if git('status','--porcelain'):
            git('commit','-m','Publish the open Norwegian power research release')
        git('repack','-a','-d')
        git('update-server-info')
        git('bundle','create',str(bundle),'--all')
        git('bundle','verify',str(bundle))
        static=tmp/'source.git';static.mkdir()
        for name in ('HEAD','info/refs','objects/info/packs'):
            p=static/name;p.parent.mkdir(parents=True,exist_ok=True);copy2(repo/'.git'/name,p)
        copytree(repo/'.git/objects/pack',static/'objects/pack')
        # Do not include a refs directory or hooks. Static dumb HTTP uses the advertised info/refs and pack files.
        current=STATIC_GIT/'objects/pack'
        if current.exists():
            for p in current.glob('pack-*'):
                if not (static/'objects/pack'/p.name).exists():p.unlink()
        copytree(static,STATIC_GIT,dirs_exist_ok=True)
        copy2(zipped,ZIP);copy2(bundle,GIT_BUNDLE)
        print(f'{len(paths)} public files, source ZIP {ZIP.stat().st_size:,} bytes, Git {git("rev-parse","HEAD")}')

if __name__=='__main__':package()
