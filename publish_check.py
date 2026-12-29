"""Checks a branch before it goes to the public site: python publish_check.py [branch]
Every sound file must be a licensed library song, videos must be silent, and there must be an address
for reports. .git/hooks/pre-push runs this and refuses any push but the deploy branch."""
import io,subprocess,sys,tarfile,tempfile
from pathlib import Path
import licensed

AUDIO={'.mp3','.mpeg','.wav','.m4a','.aac','.ogg','.flac','.opus','.wma','.aif','.aiff'}
VIDEO={'.mp4','.mov','.webm','.mkv'}

def check(folder):
    songs,problems=licensed.load(folder/'licensed')
    allowed={folder/'licensed'/song['file'] for song in songs}
    for path in folder.rglob('*'):
        kind=path.suffix.lower()
        name=path.relative_to(folder).as_posix()
        if kind in AUDIO and path not in allowed:problems.append(f'sound file without a licence: {name}')
        if kind in VIDEO:
            out=subprocess.run(['ffprobe','-v','error','-select_streams','a','-show_entries','stream=codec_type','-of','csv=p=0',str(path)],capture_output=True,text=True)
            if out.returncode or out.stdout.strip():problems.append(f'video with sound, or unreadable: {name}')
        if '.model' in path.relative_to(folder).parts:problems.append(f'private folder: {name}')
    if not licensed.report_address(folder/'licensed'):problems.append('no address for reports in licensed/site.json')
    return problems

if __name__=='__main__':
    ref=sys.argv[1] if len(sys.argv)>1 else 'deploy'
    archive=subprocess.run(['git','archive',ref],capture_output=True,check=True,cwd=Path(__file__).parent).stdout
    with tempfile.TemporaryDirectory() as tmp:
        tarfile.open(fileobj=io.BytesIO(archive)).extractall(tmp,filter='data')
        problems=check(Path(tmp))
    for problem in problems:print('NOT PUBLISHABLE:',problem)
    if not problems:print('publishable:',ref)
    sys.exit(bool(problems))
