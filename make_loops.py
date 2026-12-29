"""Builds what the record on the main screen shows: a picture of every animal, its glasses and crown
layers, and a short silent looping video. Uses the engine's own drawing steps without changing them.

    python make_loops.py          pictures for all animals, a loop for the monkey
    python make_loops.py all      pictures and loops for all animals
    python make_loops.py 0 4 9    loops for these animals
"""
import json,subprocess,sys
from pathlib import Path
import cv2,numpy as np
from lite_render import FACES,FPS,SIZE,CPU,Puppet
from effects import accessories

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'static/loops'
SIDE=480          # size of the pictures and videos
SECONDS=4         # length of one loop; every movement repeats after exactly this long

def view_of(face):
    """The square around the head that goes into the round window, so the face is not cut."""
    hx,hy=face['head']
    side=2.7*max(face['radius'])
    cx,cy=hx,hy+10
    if side<=SIZE:cx,cy=(min(max(v,side/2),SIZE-side/2) for v in (cx,cy))
    k=SIDE/side
    return np.float32([[k,0,SIDE/2-cx*k],[0,k,SIDE/2-cy*k]])

def framed(picture,matrix,backdrop):
    """The picture seen through the view; what falls outside it is filled with a blurred copy."""
    shown=cv2.warpAffine(picture,matrix,(SIDE,SIDE),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    cover=cv2.warpAffine(np.full(picture.shape[:2],255,np.uint8),matrix,(SIDE,SIDE))
    if cover.min()==255:return shown
    soft=cv2.GaussianBlur(cv2.erode(cover,np.ones((45,45))),(0,0),11).astype(np.float32)[...,None]/255
    return (shown*soft+backdrop*(1-soft)).astype(np.uint8)

def movement(i):
    """Mouth, beat and blink for frame i: a little song that loops."""
    t=i/FPS
    wave=lambda n:np.sin(2*np.pi*n*t/SECONDS)
    bump=lambda at,width:np.exp(-((t-at)/width)**2)
    opening=min(1,sum(h*bump(at,.11) for at,h in ((.3,.9),(.75,.55),(1.2,.8),(1.75,1),(2.25,.6),(2.85,.85),(3.45,.7))))
    wide=.5+.4*wave(3)
    beat=max(0,np.cos(2*np.pi*2*t))**8
    blink=min(1,bump(2.55,.09))
    angle=3.2*wave(1)+1.4*wave(2)*opening
    return opening,wide,blink,(angle,3*wave(1),7*beat+3.5*opening)

def build(number,loop):
    face=FACES[number]
    picture=cv2.resize(cv2.imread(str(ROOT/f'zoo/{number}.jpg')),(SIZE,SIZE),interpolation=cv2.INTER_CUBIC)
    matrix=view_of(face)
    backdrop=cv2.GaussianBlur(cv2.resize(picture,(SIDE,SIDE)),(0,0),18).astype(np.float32)
    cv2.imwrite(str(OUT/f'{number}.jpg'),framed(picture,matrix,backdrop),[cv2.IMWRITE_JPEG_QUALITY,88])
    cv2.imwrite(str(OUT/f'{number}-thumb.jpg'),cv2.resize(framed(picture,matrix,backdrop),(160,160),interpolation=cv2.INTER_AREA),[cv2.IMWRITE_JPEG_QUALITY,85])
    for name in ('glasses','crown'):
        layer=accessories(face,{name},number,SIZE)
        if layer is not None:cv2.imwrite(str(OUT/f'{number}-{name}.png'),cv2.warpAffine(layer,matrix,(SIDE,SIDE)))
    point=lambda p:[round(float(v)/SIDE,4) for v in matrix@np.array([p[0],p[1],1])]
    scale=float(matrix[0,0])/SIDE          # picture pixels -> fraction of the window
    frames=[movement(i) for i in range(SECONDS*FPS)]
    info=dict(mouth=point(face['mouth']),neck=point(face['neck']),
              motion=[[round(float(a),3),round(float(dx)*scale,5),round(float(dy)*scale,5)] for *_,(a,dx,dy) in frames])
    (OUT/f'{number}.json').write_text(json.dumps(info,separators=(',',':')))
    if not loop:return
    puppet=Puppet(picture,face,CPU())
    target=OUT/f'{number}.mp4'
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{SIDE}x{SIDE}','-r',str(FPS),'-i','-',
                           '-an','-c:v','libx264','-preset','slow','-crf','23','-maxrate','900k','-bufsize','1800k',
                           '-profile:v','main','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],stdin=subprocess.PIPE)
    for opening,wide,blink,motion in frames:
        img=puppet.mouth(puppet.blink(puppet.im,float(blink)),float(opening),float(wide))
        proc.stdin.write(framed(puppet.move(img,*motion),matrix,backdrop).tobytes())
    proc.stdin.close()
    if proc.wait():raise RuntimeError('Encoding error')
    print(number,'loop',round(target.stat().st_size/1024),'KB')

if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    args=sys.argv[1:]
    loops=set(FACES) if args==['all'] else {int(a) for a in args} or {0}
    for number in FACES:build(number,number in loops)
