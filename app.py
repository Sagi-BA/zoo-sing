import base64
import hashlib
import io
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx
from PIL import Image, ImageOps

import greeting
import jobs
import licensed
import vault

ROOT = Path(__file__).resolve().parent
# These are shared by everyone on the server and kept across Streamlit reruns.
def present(session):
    from streamlit.runtime import get_instance
    return get_instance().is_active_session(session)

@st.cache_resource
def render_queue():
    return jobs.Queue(present,limit=int(os.getenv('ZOO_JOB_LIMIT','300')),grace=int(os.getenv('ZOO_GRACE','30')))

@st.cache_resource
def short_lock(purpose):
    """Face detection and laying a greeting take seconds: they do not wait in the queue, only for each other."""
    return threading.Lock()

def run(cmd, cwd=None, timeout=600):
    result = subprocess.run([str(x) for x in cmd], cwd=cwd, timeout=timeout, env=dict(os.environ, PYTHONUTF8="1"),
                            capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-3500:])
    return result

st.set_page_config(page_title="Zoo Sing", page_icon="🐵", layout="wide", initial_sidebar_state="collapsed")
# The site is Hebrew only; t() keeps the English wording next to it.
he=True
def t(a,b):
    return a if he else b

# The screen is one component that fills the window; the upload widgets work out of sight.
st.markdown("""<style>
header[data-testid=stHeader],footer,#MainMenu,[data-testid=stToolbar],[data-testid=stDecoration],[data-testid=stStatusWidget]{display:none!important}
html,body,.stApp,[data-testid=stAppViewContainer]{background:#ffc93c!important;overflow:hidden}
.stMainBlockContainer{padding:0!important;max-width:none!important}
.st-key-pickers{position:fixed;left:-9999px;top:0;width:300px}
.zoo-busy{position:fixed;inset:0;z-index:1100;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:20px;direction:rtl;
 background:#1b1440f2;color:#fff;font:700 18px 'Zoo Rubik',Arial,sans-serif;text-align:center;padding:24px}
.zoo-busy i{width:150px;height:150px;border-radius:50%;display:grid;place-items:center;font-style:normal;font-size:30px;
 background:radial-gradient(closest-side,#1b1440 82%,transparent 83% 100%),conic-gradient(#ffc93c calc(var(--p)*1%),#ffffff24 0)}
.st-key-cancel{position:fixed;z-index:1101;bottom:12vh;left:50%;transform:translateX(-50%);width:max-content!important}
.st-key-cancel button{min-width:160px;min-height:48px;border-radius:999px;border:2px solid #fff;background:transparent;color:#fff;font-weight:700}
</style>""",unsafe_allow_html=True)
zoo=ROOT/'zoo'
# The public site is the default. Only the owner's machine, through start.cmd, plays the private folder.
LOCAL=os.getenv('ZOO_EDITION')=='local'
library=ROOT/'.model/library'
public=ROOT/'licensed'
TTL=int(os.getenv('ZOO_TTL','600'))     # seconds a visitor's own files stay in the server's memory
SITE='https://zoo-sing.streamlit.app/'
ANALYTICS=os.getenv('ZOO_GA','' if LOCAL else 'G-XSH19K5LBZ')     # empty: no counting of visits
CONSENT='consent~'                       # the screen marks a file whose sender confirmed the right to use it
static=ROOT/'static'     # served as app/static/ (see .streamlit/config.toml)
UI=ROOT/'ui'
# Name and grammatical gender of every built-in animal, in the order of the pictures in zoo/.
ANIMALS=[('קוף','m'),('חתול','m'),('גולדן','m'),('ג׳ירפה','f'),('עצלן','m'),('פנדה אדומה','f'),('אלפקה','f'),('קואלה','f'),('לוטרה','f'),
         ('אריה','m'),('דביבון','m'),('ארנב','m'),('קורגי','m'),('פנדה','f'),('פרה','f'),('שועל','m'),('חתול בריטי','m')]
animals=[name for name,_ in ANIMALS]
# Glasses and crown need marked eyes.
EFFECTS=[('confetti','קונפטי',False),('lights','אורות במה',False),('glasses','משקפי שמש',True),('crown','כתר',True),
         ('disco','דיסקו',False),('notes','תווים ולבבות',False),('equalizer','אקולייזר',False),('zoom','זום לפי הקצב',False)]
def decode_audio(raw):
    """The first 30 seconds of what was sent, and whether more was left out."""
    # Decoding a little past the limit tells a long file from one that only rounds up to 30 seconds,
    # and still bounds inputs that misreport their duration.
    with tempfile.TemporaryDirectory(prefix='audio-') as tmp:
        source_file=Path(tmp)/'input'
        source_file.write_bytes(raw)
        out=subprocess.run(['ffmpeg','-v','error','-protocol_whitelist','file,pipe','-format_whitelist','mp3,wav,mov,ogg,flac,aac,matroska,webm','-i',str(source_file),'-map','0:a:0','-t','30.5','-ac','1','-ar','16000','-f','s16le','pipe:1'],capture_output=True,timeout=25)
    if out.returncode or len(out.stdout)<8000:raise ValueError(t('לא נמצא שמע תקין.','No usable audio found.'))
    second=32000     # bytes of 16kHz mono
    sound,cut=out.stdout[:30*second],len(out.stdout)>30.2*second
    import io,wave
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setparams((1,2,16000,0,'NONE',''));w.writeframes(sound)
    return buf.getvalue(),cut

PHOTO_TYPES=['jpg','jpeg','png','webp']
AUDIO_TYPES=['mp3','wav','m4a','aac','ogg','flac','webm','opus','mpeg']
def stamp():
    return str(time.time_ns())

def choose(**what):
    """Asks the screen to switch to what has just arrived."""
    st.session_state.select=dict(id=stamp(),**what)

def fail(text,retry=False):
    st.session_state.error=dict(id=stamp(),text=text,retry=retry)

class Expired(Exception):
    pass

def my_vault():
    if 'vault' not in st.session_state:st.session_state.vault=vault.Vault()
    return st.session_state.vault

def own():
    """This visitor's files. Everything personal is kept here and nowhere else."""
    return my_vault().data

def keep_personal():
    """Starts the time over: called when a visitor sends something or a video is made."""
    my_vault().touch(TTL)

def add_audio(kind,raw,name):
    try:
        label=t('ההקלטה שלי','My recording') if kind=='mic' else name
        data,cut=decode_audio(raw)
        own().setdefault('clips',{})[kind]=dict(data=data,label=label,id=stamp())
    except (ValueError,subprocess.TimeoutExpired) as err:
        fail(str(err) if isinstance(err,ValueError) else t('לא נמצא שמע תקין.','No usable audio found.'))
        return
    # A recording stops by itself at the limit, so only a chosen file is worth a word.
    choose(song=kind,cut=cut and kind!='mic')

def receive(widget):
    """A file arrived: chosen, dropped on the screen, or just recorded."""
    clip=st.session_state.get(f'{widget}_{st.session_state.get("uploads",0)}')
    if not clip:return
    st.session_state.uploads=st.session_state.get('uploads',0)+1     # fresh, empty widgets next time
    # Take the bytes and drop Streamlit's copies at once, so closing the page leaves nothing behind.
    raw,name_sent=clip.getvalue(),clip.name
    from streamlit.runtime import get_instance
    get_instance().uploaded_file_mgr.remove_file(get_script_run_ctx().session_id,clip.file_id)
    clip.close()
    my_vault().sweep()
    name=name_sent.removeprefix(CONSENT)
    if widget!='voice' and name==name_sent:
        fail(t('כדי להעלות צריך לאשר שיש לכם זכות להשתמש בקובץ.','Confirm your right to use the file first.'))
        return
    keep_personal()
    ext=name.rsplit('.',1)[-1].lower()
    if widget=='voice':add_audio('mic',raw,name)
    elif ext in PHOTO_TYPES:
        own().update(pet_raw=raw,pet_ready=None,pet_card=None,pet_scale=100,pet_point=None)
    elif ext in AUDIO_TYPES:add_audio('file',raw,name)
    else:fail(t('אפשר להעלות תמונה או קובץ שמע.','Upload a picture or an audio file.'))

def data_url(kind,raw):
    return f'data:{kind};base64,'+base64.b64encode(raw).decode()

def pet_photo():
    """Finds the face once per uploaded photo."""
    key=hashlib.sha256(own()['pet_raw']).hexdigest()
    if own().get('detected_pet',(None,))[0]!=key:
        try:
            own()['detected_pet']=(key,detect(own()['pet_raw']))
        except (OSError,ValueError,Image.DecompressionBombError):
            own()['pet_raw']=None
            fail(t('נסו תמונה אחרת או קטנה יותר.','Try a smaller or different photo.'))
            return None
    return key,own()['detected_pet'][1]

def align_pet(point,scale):
    """Crops the face around the marked mouth point."""
    photo,(w,h),auto,dist,angle=own()['detected_pet'][1]
    img=Image.open(io.BytesIO(photo))
    # Normalize roll, eye separation and the selected mouth position.
    side=int(min(max(w,h)*1.45,max(40,dist*2.65*100/scale)))
    cx,cy=point[0]*w,point[1]*h
    import cv2,numpy as np
    mat=cv2.getRotationMatrix2D((cx,cy),angle,512/side)
    mat[:,2]+=np.array([256,345])-np.array([cx,cy])
    aligned=cv2.warpAffine(np.asarray(img),mat,(512,512),borderMode=cv2.BORDER_REFLECT_101)
    result=io.BytesIO()
    Image.fromarray(aligned).save(result,'JPEG',quality=97)
    return result.getvalue()

def pet_card(aligned,scale):
    """The pet as the round window shows it, framed like the built-in animals."""
    import cv2,numpy as np
    from lite_render import SIZE,pet_face
    from make_loops import SIDE,view_of,framed
    picture=cv2.resize(cv2.imdecode(np.frombuffer(aligned,np.uint8),cv2.IMREAD_COLOR),(SIZE,SIZE),interpolation=cv2.INTER_CUBIC)
    face=pet_face(scale)
    matrix=view_of(face)
    backdrop=cv2.GaussianBlur(cv2.resize(picture,(SIDE,SIDE)),(0,0),18).astype(np.float32)
    jpeg=cv2.imencode('.jpg',framed(picture,matrix,backdrop))[1].tobytes()
    point=lambda p:[float(v)/SIDE for v in matrix@np.array([p[0],p[1],1])]
    return dict(zones=greeting.zones(face),name=t('החיה שלי','My pet'),female=True,own=True,poster=data_url('image/jpeg',jpeg),
                mouth=point(face['mouth']),neck=point(face['neck']))

# What the screen sends back.
def on_pet():
    value=st.session_state.sentence.pet
    try:
        point=[float(v) for v in value['point']]
        scale=int(value['scale'])
        if len(point)!=2 or not all(0<=v<=1 for v in point) or not 65<=scale<=155:return
    except (KeyError,TypeError,ValueError):
        return
    if not own().get('pet_raw') or not pet_photo():return
    aligned=align_pet(point,scale)
    keep_personal()
    own().update(pet_point=point,pet_scale=scale,pet_ready=aligned,pet_card=pet_card(aligned,scale))
    choose(animal=-1)

def on_make():
    st.session_state.making=st.session_state.sentence.make

def on_again():
    own().pop('result',None)

def on_frame():
    st.session_state.frame_wanted=st.session_state.sentence.frame

def on_greet():
    st.session_state.greeting_now=st.session_state.sentence.greet

def detect(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>40_000_000:raise ValueError('Image too large')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1400,1400))
        buf=io.BytesIO()
        im.save(buf,'JPEG',quality=95)
    photo=buf.getvalue()
    marks=[]
    with tempfile.TemporaryDirectory(prefix='pet-') as tmp:
        folder=Path(tmp)
        (folder/'pet.jpg').write_bytes(photo)
        try:
            with short_lock('detect'):
                run([sys.executable,ROOT/'pet_detect.py','pet.jpg'],cwd=folder,timeout=100)
            marks=json.loads((folder/'pet.jpg.json').read_text())
        except (OSError,RuntimeError,subprocess.TimeoutExpired):
            st.warning(t('הזיהוי לא זמין. אפשר לסמן את הפה ידנית.','Detection unavailable. Mark the mouth manually.'))
    if marks:
        mid=lambda a,b:tuple((marks[a][k]+marks[b][k])/2 for k in (0,1))
        left,right,mouth=mid(0,1),mid(2,3),mid(7,8)
        dist=math.dist(left,right)
        if dist>min(im.size)*.042 and left[0]<mouth[0]<right[0] and 0.18*dist<mouth[1]-(left[1]+right[1])/2<2*dist and 0<mouth[1]<im.height:
            return photo,im.size,[mouth[0]/im.width,mouth[1]/im.height],dist,math.degrees(math.atan2(right[1]-left[1],right[0]-left[0]))
    return photo,im.size,None,min(im.size)*.32,0

ENGINE='lite-2'
def sound_seconds(sound):
    """How long the video will be, for estimating the wait."""
    if sound[:4]==b'RIFF':return min(30,(len(sound)-44)/32000)
    with tempfile.TemporaryDirectory(prefix='length-') as tmp:
        (Path(tmp)/'sound').write_bytes(sound)
        try:return min(30,float(run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0','sound'],cwd=tmp,timeout=20).stdout))
        except (RuntimeError,ValueError,subprocess.TimeoutExpired):return 30

def wanted_effects(names,idx):
    # Glasses and crown need marked eyes, which an uploaded photo does not have.
    return tuple(sorted(key for key,_,eyes in EFFECTS if key in names and not (eyes and idx==-1)))

@st.cache_data(max_entries=60,show_spinner=False)
def animal_frame(idx,effects):
    import cv2
    from lite_render import FACES
    return greeting.still(cv2.imread(str(zoo/f'{idx}.jpg')),FACES[idx],effects,idx)

def frame_for(wanted):
    """The picture behind the greeting editor. A failure is reported so the editor can offer to retry."""
    key=str(wanted.get('key',''))[:200]
    try:
        idx=int(wanted['animal'])
        if not -1<=idx<len(ANIMALS):raise ValueError('Unknown animal')
        effects=wanted_effects(wanted['effects'],idx)
        if idx==-1:
            import cv2,numpy as np
            from lite_render import pet_face
            pet,scale=own()['pet_ready'],own().get('pet_scale',100)
            cached=(hashlib.sha256(pet).hexdigest(),scale,effects)
            if own().get('pet_frame',(None,))[0]!=cached:
                image=cv2.imdecode(np.frombuffer(pet,np.uint8),cv2.IMREAD_COLOR)
                own()['pet_frame']=(cached,greeting.still(image,pet_face(scale),effects,None))
            jpeg=own()['pet_frame'][1]
        else:
            jpeg=animal_frame(idx,effects)
        return dict(key=key,url=data_url('image/jpeg',jpeg))
    except Exception:
        logging.exception('greeting frame failed')
        return dict(key=key,failed=True,id=stamp())

def asset(path):
    return f'app/static/{path.relative_to(static).as_posix()}?v={int(path.stat().st_mtime)}' if path.exists() else None

def animal_data(number,name,gender):
    from lite_render import FACES
    folder=static/'loops'
    info=folder/f'{number}.json'
    return dict(json.loads(info.read_text()) if info.exists() else {},zones=greeting.zones(FACES[number]),name=name,female=gender=='f',own=False,
                poster=asset(folder/f'{number}.jpg'),thumb=asset(folder/f'{number}-thumb.jpg'),video=asset(folder/f'{number}.mp4'),
                glasses=asset(folder/f'{number}-glasses.png'),crown=asset(folder/f'{number}-crown.png'))

my_vault().sweep()
if LOCAL:
    from music_library import scan,catalog
    rows=scan(library)
    tracks,failed=catalog(rows,he)
    tracks={label.split(' – ',1)[-1]:(clip,None) for label,(clip,_) in tracks.items()}
else:
    listing,problems=licensed.load(public)
    for problem in problems:logging.warning('song not offered: %s',problem)
    # The examples to try come first, so the first of them is what a visitor hears on entering.
    listing.sort(key=lambda song:not song.get('try'))
    tracks,failed={song['title']:(public/song['file'],song) for song in listing},[]

@st.fragment(run_every=5)
def watch():
    """Notices new songs on the owner's machine, and a visitor's files whose time is up."""
    if LOCAL and (scan(library)!=rows or catalog(rows,he)[1]!=failed):
        st.rerun()
    mine=my_vault()
    mine.sweep()
    if mine.deleted!=st.session_state.get('told'):
        st.session_state.told=mine.deleted
        st.rerun()

# Each edition serves its songs from its own folder, so the public one can never hand out a private file.
served=static/('songs' if LOCAL else 'licensed')
def listed(title,clip,song):
    """A listed song, copied where the browser can fetch it. Personal audio never goes there."""
    target=served/clip.name
    if not target.exists():
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(clip,target)
    about=dict(creator=song['creator'],license=song['license'],license_url=song['license_url'],
               source=song['source'],credit=song['credit'],example=bool(song.get('try'))) if song else {}
    return dict(about,id=clip.stem,title=title,url=asset(target))

songs=[listed(title,clip,song) for title,(clip,song) in tracks.items()]
# A song that is no longer offered is no longer served either.
for old in served.glob('*'):
    if old.name not in {clip.name for clip,_ in tracks.values()}:old.unlink(missing_ok=True)
def waiting_text(ahead,seconds):
    if not ahead:return 'מתחילים…'
    line='יש אחד לפניך' if ahead==1 else f'יש {ahead} לפניך'
    if seconds is None:return line
    minutes=round(seconds/60)
    about='פחות מדקה' if seconds<45 else 'בערך דקה' if minutes<=1 else 'בערך שתי דקות' if minutes==2 else f'בערך {minutes} דקות'
    return f'{line}, {about}'

def cancel():
    wanted=own().pop('job',None)
    if wanted:render_queue().cancel(wanted['job'])

@st.fragment(run_every=1)
def waiting_room():
    """The place in line, then the progress. When there is nothing left to wait for, the whole page runs again."""
    wanted=own().get('job')
    if not wanted:st.rerun()
    state,ahead,seconds=render_queue().status(wanted['job'])
    if state not in ('waiting','running'):st.rerun()
    if state=='running':
        percent=int(wanted['job'].progress*100)
        inside=f'<i style="--p:{percent}">{percent}%</i>החיה מתחממת לקראת ההופעה…'
    else:inside=waiting_text(ahead,seconds)
    st.markdown(f'<div class="zoo-busy" role="status">{inside}</div>',unsafe_allow_html=True)
    st.button('ביטול',key='cancel',on_click=cancel)

# Everything below handles a visitor's files. It runs inside a function so that nothing of theirs stays
# behind in the script's variables, which the server keeps until that visitor's next run.
def page():
    clips=own().setdefault('clips',{})
    making=st.session_state.pop('making',None)
    greeting_now=st.session_state.pop('greeting_now',None)
    frame_wanted=st.session_state.pop('frame_wanted',None)
    if frame_wanted:own()['frame']=frame_for(frame_wanted)

    # One place for the covering message, there in every run: an element that comes and goes above the screen
    # would move it, and the screen would be built again without the visitor's choices.
    box=st.empty()
    def overlay_box(text):
        box.markdown(f'<div class="zoo-busy" role="status">{text}</div>',unsafe_allow_html=True)

    def result_of(base,text,confetti=None):
        """The base video with the greeting and, when the licence asks for it, the credit laid over it."""
        layer=greeting.with_credit(text,base['credit']) if base['burn'] else text
        if layer:
            with short_lock('greeting'):video=greeting.overlay(base['video'],layer)
        else:video=base['video']
        return dict(id=stamp(),video=base64.b64encode(video).decode(),credit=base['credit'],
                    confetti='confetti' in base['effects'] if confetti is None else confetti)

    def finish(wanted,video):
        """The video has been made: keep it without the greeting, and show it with it."""
        base=own()['base']=dict(wanted['base'],video=video)
        if wanted['saved']:
            wanted['saved'].parent.mkdir(parents=True,exist_ok=True)
            part=wanted['saved'].with_suffix('.part')
            part.write_bytes(video)
            os.replace(part,wanted['saved'])
        own()['result']=result_of(base,wanted['text'])
        keep_personal()
        st.session_state.made=stamp()

    def make(job):
        """Checks what the screen asked for, then takes a place in the queue unless the video is already there."""
        # Checked first, so a bad picture fails before the long part.
        text=greeting.picture(job['greeting']) if job.get('greeting') else None
        idx=int(job['animal'])
        if not -1<=idx<len(ANIMALS):raise ValueError('Unknown animal')
        pet=own().get('pet_ready') if idx==-1 else None
        keep_personal()
        if idx==-1 and not pet:raise Expired
        keep=job['song'] not in clips
        about=None
        if keep:
            found=next((value for value in tracks.values() if value[0].stem==job['song']),None)
            if not found:raise Expired      # a recording or upload that has been deleted, or a song no longer listed
            clip,about=found
            sound=clip.read_bytes()
        else:
            sound=clips[job['song']]['data']
        effects=wanted_effects(job['effects'],idx)
        scale=own().get('pet_scale',100) if idx==-1 else 0
        key=hashlib.sha256(repr((ENGINE,idx,effects,scale,len(pet or b''))).encode()+(pet or b'')+sound).hexdigest()
        facts=dict(key=key,effects=effects,credit=about['credit'] if about else '',
                   burn=bool(about) and licensed.needs_credit_on_video(about))
        # The video without a greeting is kept for this visitor, so a new greeting only lays the text again.
        base=own().get('base')
        if base and base['key']==key:
            overlay_box(t('מכינים את הסרטון…','Preparing the video…'))
            return finish(dict(base=dict(facts),text=text,saved=None),base['video'])
        # A built-in animal singing a listed song is rendered once and kept; personal content never is.
        saved=None
        if keep and pet is None and LOCAL:
            name=hashlib.sha256(repr((ENGINE,idx,effects)).encode()+sound).hexdigest()
            saved=ROOT/'.model/video-cache'/f'{name}.mp4'
            if saved.exists():return finish(dict(base=facts,text=text,saved=None),saved.read_bytes())
        vault_,ttl=my_vault(),TTL
        def release():       # called by the queue's thread, also when the visitor has gone
            vault_.held=False
            vault_.touch(ttl)
        waiting=jobs.Job(get_script_run_ctx().session_id,sound,sound_seconds(sound),effects,
                         number=None if idx==-1 else idx,picture=pet,scale=scale or 100,release=release)
        vault_.held=True
        try:render_queue().submit(waiting)
        except jobs.Full:
            release()
            raise
        own()['job']=dict(job=waiting,base=facts,text=text,saved=saved)

    def greet_again(job):
        """A new greeting, or none, on the video that is already there."""
        base=own().get('base')
        if not base:raise Expired
        return result_of(base,greeting.picture(job['greeting']) if job.get('greeting') else None,confetti=False)

    def render_failed():
        logging.exception('render failed')
        fail(t('היצירה נכשלה. בדקו שהקטע מכיל שמע ונסו שוב.','Could not render. Check the audio and try again.'),retry=True)

    # All of this comes before the screen is drawn, so that what happened is shown in the same run.
    if making and not own().get('job'):      # a second tap while one is on its way asks for nothing
        own().pop('result',None)
        try:
            make(making)
        except Expired:
            fail(t('הקבצים שלכם כבר נמחקו מהשרת. העלו או הקליטו שוב וצרו סרטון חדש.','Your files were deleted. Send them again.'))
        except jobs.Full:
            fail(t('יש עומס כרגע, נסו שוב בעוד כמה דקות. הבחירות שלכם נשמרו.','Busy right now. Try again in a few minutes.'),retry=True)
        except Exception:
            render_failed()
    elif greeting_now:
        overlay_box(t('מוסיפים את הברכה…','Adding the greeting…'))
        try:
            own()['result']=greet_again(greeting_now)
        except Expired:
            st.session_state.late=stamp()      # said quietly on the result screen
        except Exception:
            # The greeting arrives only as a picture, so its text cannot end up in the log.
            logging.exception('greeting failed')
            fail(t('לא הצלחנו להוסיף את הברכה. נסו שוב.','Could not add the greeting. Try again.'),retry='greet')

    wanted=own().get('job')
    if wanted:
        state=wanted['job'].state
        if state not in ('waiting','running'):
            own().pop('job')
            try:
                if state=='done':
                    overlay_box(t('מכינים את הסרטון…','Preparing the video…'))
                    video=render_queue().take(wanted['job'])
                    if video is None:state='gone'
                    else:finish(wanted,video)
            except Exception:
                render_failed()
            if state=='failed':fail(t('היצירה נכשלה. בדקו שהקטע מכיל שמע ונסו שוב.','Could not render.'),retry=True)
            elif state=='timeout':fail(t('היצירה ארכה יותר מדי ונעצרה. נסו שוב.','It took too long and was stopped.'),retry=True)
            elif state=='gone':fail(t('התור שלכם פג. הבחירות שלכם נשמרו.','Your place in line was given up.'),retry=True)

    box.empty()

    mark=None
    if own().get('pet_raw'):
        found=pet_photo()
        if found:
            key,(photo,size,auto,dist,angle)=found
            mark=dict(id=key,photo=data_url('image/jpeg',photo),point=own().get('pet_point') or auto,
                      scale=own().get('pet_scale',100))
    result=own().get('result')

    screen=st.components.v2.component('zoo_sentence',html=(UI/'sentence.html').read_text('utf8'),
                                      css=(UI/'sentence.css').read_text('utf8'),
                                      js=(UI/'greeting.js').read_text('utf8')+(UI/'sentence.js').read_text('utf8'))
    screen(key='sentence',on_pet_change=on_pet,on_make_change=on_make,on_again_change=on_again,
           on_frame_change=on_frame,on_greet_change=on_greet,data=dict(
        animals=[animal_data(i,name,gender) for i,(name,gender) in enumerate(ANIMALS)],
        songs=songs,
        clips=[dict(id=kind,title=clip['label'],url=data_url('audio/wav',clip['data'])) for kind,clip in clips.items()],
        effects=[dict(id=key,name=name,eyes=eyes) for key,name,eyes in EFFECTS],
        pet=own().get('pet_card'),mark=mark,
        select=st.session_state.get('select'),error=st.session_state.get('error'),result=result,late=st.session_state.get('late'),
        making=bool(own().get('job')),greeting=bool(greeting_now),frame=own().get('frame'),greetSide=greeting.SIDE,
        edition='local' if LOCAL else 'public',contact=licensed.report_address(public),expired=my_vault().deleted,
        minutes=max(1,round(TTL/60)),analytics=bool(ANALYTICS),
        warning=t('לא ניתן לקרוא כרגע: ','Currently unavailable: ')+', '.join(failed) if failed else '',
        share=dict(url=os.getenv('ZOO_PUBLIC_URL','' if LOCAL else SITE),text=t('גם לכם יש חיה ששרה?','Make your own singing animal')),
        fonts=(static/'fonts/fonts.css').read_text('utf8').replace('BASE','app/static/fonts/'),
        legal=t('הנפשה לפי הצליל והקצב · לשימוש אישי ומחקרי לא מסחרי','Sound-driven animation · Personal and non-commercial research use'),
        privacy=t(f'השתמשו רק בתוכן שמותר לכם לשתף. הקבצים והסרטונים נמחקים מהשרת תוך כ-{max(1,round(TTL/60))} דקות.',
                  f'Use content you may share. Files and videos are deleted from the server within about {max(1,round(TTL/60))} minutes.')))

    # The screen opens these pickers itself, and hands them recordings and dropped files.
    with st.container(key='pickers'):
        for widget,types in (('photo',PHOTO_TYPES),('audio',AUDIO_TYPES),('voice',AUDIO_TYPES),('drop',PHOTO_TYPES+AUDIO_TYPES)):
            with st.container(key=f'pick_{widget}'):
                st.file_uploader(widget,type=types,key=f'{widget}_{st.session_state.get("uploads",0)}',on_change=receive,args=(widget,))
        if ANALYTICS:      # kept with the hidden widgets, so that it takes no room on the screen
            st.components.v2.component('zoo_analytics',html='<span></span>',js=(UI/'analytics.js').read_text('utf8'))(
                key='analytics',data=dict(id=ANALYTICS,page=SITE,made=st.session_state.get('made')))
    watch()

    if result and result['confetti']:
        st.components.v2.component('zoo_party',html='<span></span>',js=(ROOT/'party.js').read_text('utf8'))(data=result['id'],key='party')
    if own().get('job'):waiting_room()

page()
