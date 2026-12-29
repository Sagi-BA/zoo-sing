"""The greeting on a video. The browser draws the text as a transparent picture; here it is checked and
laid over a finished video. The text itself never reaches the server."""
import base64,binascii,io,subprocess,tempfile
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
from effects import Effects
from lite_render import FPS,SIZE,Lights,Puppet

SIDE=560                  # width of the finished video that carries a greeting
MAX_BYTES=2*1024*1024
HEADER='data:image/png;base64,'

def zones(face):
    """Where the open mouth and the eyes are, head movement included, as parts of the frame."""
    mx,my=face['mouth']
    half=face['half']*1.1
    mouth=(mx-half-6,my+min(face['curve'],0)-8,mx+half+6,my+face['drop']+12)
    if face['eyes']:
        rx,ry=face['eye']
        xs,ys=[x for x,_ in face['eyes']],[y for _,y in face['eyes']]
        eyes=(min(xs)-rx*1.4,min(ys)-ry*1.3-8,max(xs)+rx*1.4,max(ys)+ry*1.3+12)
    else:
        # An uploaded photo has no marked eyes: take the area above the mouth where the crop puts them.
        k=face['half']/56
        eyes=(mx-140*k,my-230*k,mx+140*k,my-90*k)
    part=lambda box:[round(float(v)/SIZE,4) for v in box]
    return dict(mouth=part(mouth),eyes=part(eyes),centre=[mx/SIZE,(my-60)/SIZE])

def still(image,face,effects,number):
    """A frame of the video with the mouth wide open, as a JPEG for the editor."""
    image=cv2.resize(image,(SIZE,SIZE),interpolation=cv2.INTER_CUBIC)
    puppet=Puppet(image,face)
    img=puppet.mouth(puppet.im,1.0,1.0)
    if 'lights' in effects:img=Lights(puppet.b).light(img,0,.7)
    # Frame 24 of a pretend song, so notes are in the air and the equalizer is up.
    extra=Effects(effects,face,number,[1]*24,FPS,SIZE)
    bars=.35+.6*np.abs(np.sin(np.arange(14)*1.7))
    img=extra.draw(img,24,.5,bars,(0,0,0))
    return cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,90])[1].tobytes()

def picture(data_url,side=SIDE):
    """Accepts only a PNG with transparency, of the video's size; returns it rewritten."""
    if not isinstance(data_url,str) or not data_url.startswith(HEADER) or len(data_url)>MAX_BYTES*4//3+100:
        raise ValueError('Bad greeting')
    try:
        raw=base64.b64decode(data_url[len(HEADER):],validate=True)
        if len(raw)>MAX_BYTES or raw[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Bad greeting')
        with Image.open(io.BytesIO(raw),formats=['PNG']) as im:
            if im.size!=(side,side) or im.mode!='RGBA':raise ValueError('Bad greeting')
            clean=io.BytesIO()
            im.save(clean,'PNG')
    except (binascii.Error,OSError,SyntaxError,Image.DecompressionBombError) as err:
        raise ValueError('Bad greeting') from err
    return clean.getvalue()

def with_credit(png,text,side=SIDE):
    """One picture holding the greeting, if any, and a small credit line in the top corner."""
    layer=Image.open(io.BytesIO(png)).convert('RGBA') if png else Image.new('RGBA',(side,side))
    credit=Image.new('RGBA',(side,side))
    draw=ImageDraw.Draw(credit)
    size=side//40
    while size>8 and draw.textlength(text,font=ImageFont.load_default(size=size))>side*.94:size-=1
    font=ImageFont.load_default(size=size)
    box=draw.textbbox((12,8),text,font=font)
    draw.rounded_rectangle((box[0]-6,box[1]-4,box[2]+6,box[3]+4),6,fill=(0,0,0,150))
    draw.text((12,8),text,font=font,fill=(255,255,255,235))
    result=io.BytesIO()
    Image.alpha_composite(layer,credit).save(result,'PNG')
    return result.getvalue()

def overlay(video,png,side=SIDE):
    """Lays the picture over every frame of the video. The sound is copied as it is."""
    with tempfile.TemporaryDirectory(prefix='greet-') as temp:
        folder=Path(temp)
        (folder/'base.mp4').write_bytes(video)
        (folder/'text.png').write_bytes(png)
        grow='' if side==SIZE else f'scale={side}:{side}:flags=lanczos,'
        out=subprocess.run(['ffmpeg','-v','error','-y','-i','base.mp4','-i','text.png',
                            '-filter_complex',f'[0:v]{grow}null[base];[base][1:v]overlay=0:0:format=auto,format=yuv420p[v]',
                            '-map','[v]','-map','0:a:0','-c:v','libx264','-preset','medium','-crf','18',
                            '-c:a','copy','-movflags','+faststart','out.mp4'],cwd=folder,capture_output=True,timeout=300)
        if out.returncode:raise RuntimeError('Greeting overlay failed')
        return (folder/'out.mp4').read_bytes()
