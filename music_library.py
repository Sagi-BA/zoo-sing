"""Local, read-only music sources. Preview files live outside the scanned directory."""
import hashlib,json,re,subprocess,tempfile,os
from pathlib import Path
from functools import lru_cache

EXTS={'.mp3','.mpeg','.mpga','.mp2','.wav','.m4a','.aac','.flac','.ogg','.opus','.webm','.mp4','.mov','.wma','.aif','.aiff','.m4b','.oga','.mka','.mpg','.3gp'}
def scan(folder):
    rows=[]
    if folder.is_dir():
        for p in folder.iterdir():
            if p.name.startswith(('.', '~')) or p.name.lower()=='shnei.flac' or p.suffix.lower() not in EXTS or p.is_symlink():
                continue
            try:
                stat=p.stat()
                if stat.st_size and p.is_file():
                    rows.append((p,stat.st_size,stat.st_mtime_ns))
            except OSError:
                continue
    return tuple(sorted(rows,key=lambda r:r[0].name.casefold()))

@lru_cache(maxsize=1024)
def prepare_clip(path,size,mtime):
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-select_streams','a:0','-show_entries','stream=codec_name,bit_rate:stream_tags=artist,title:format=duration:format_tags=artist,title,album_artist','-of','json',str(path)],timeout=15,stderr=subprocess.PIPE))
    if not meta.get('streams'):raise ValueError('No audio')
    fmt=meta.get('format',{})
    tags={k.lower():v.strip() for obj in [meta['streams'][0],fmt] for k,v in obj.get('tags',{}).items() if v.strip()}
    parts=re.split(r'\s+[-–—−]\s+|[–—]',path.stem.strip(),maxsplit=1)
    artist=tags.get('artist') or tags.get('album_artist') or (parts[0].strip() if len(parts)==2 else '')
    title=tags.get('title') or parts[-1].strip()
    label=' – '.join(filter(None,[artist,title]))
    long=float(fmt.get('duration') or 0)>30.12
    if path.name=='omer_adam_shnei_meshugaim.mp3':
        label='עומר אדם – שני משוגעים'
    cache=path.parent.parent/'audio-cache'
    cache.mkdir(exist_ok=True)
    dest=cache/(hashlib.sha256(repr((path.name,size,mtime,'mp3128-v2')).encode()).hexdigest()+'.mp3')
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=cache) as d:
            tmp=Path(d)/'clip.mp3'
            copy=meta['streams'][0]['codec_name']=='mp3' and int(meta['streams'][0].get('bit_rate') or 10**9)<=130000 and not long
            codec=['-c:a','copy'] if copy else ['-c:a','libmp3lame','-ar','44100','-ac','2','-b:a','128k']
            subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(path),'-map','0:a:0','-t','30','-map_metadata','-1','-map_chapters','-1',*codec,str(tmp)],check=True,timeout=65,stderr=subprocess.PIPE)
            if tmp.stat().st_size<512 or path.stat().st_size!=size or path.stat().st_mtime_ns!=mtime: raise ValueError('Incomplete file')
            os.replace(tmp,dest)
    return label,dest,long

def catalog(rows,he=True):
    tracks={}
    failed=[]
    for row in rows:
        path=row[0]
        try:
            label,clip,long=prepare_clip(*row)
            if not clip.exists():
                prepare_clip.cache_clear()
                label,clip,long=prepare_clip(*row)
        except (OSError,subprocess.SubprocessError,ValueError):
            failed.append(path.name)
            continue
        if long:label+=(' · תחילת השיר' if he else ' · First 30s')
        if label in tracks:label+=' · '+path.name
        tracks[label]=(clip,path.name=='omer_adam_shnei_meshugaim.mp3')
    return dict(sorted(tracks.items(),key=lambda item:(not item[1][1],item[0].casefold()))),failed
