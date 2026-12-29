"""Light engine: the mouth, eyes and head move by image warping, without an AI model.
Runs on an NVIDIA GPU when there is one, and on the CPU otherwise."""
import logging,shutil,subprocess,sys,time
from functools import lru_cache
from pathlib import Path
import cv2,numpy as np
from scipy.ndimage import gaussian_filter1d as smooth
from scipy.signal import butter,sosfiltfilt
from effects import NAMES,Effects

ROOT=Path(__file__).resolve().parent
FPS,RATE=25,16000
# Face points of every animal, on a 560x560 version of its picture.
SIZE=560
FACES={
 0:dict(mouth=(286, 291),half=41,drop=30,curve=5,eyes=[(249, 213),(310, 209)],eye=(14, 10),head=(286, 230),radius=(135, 150),neck=(290, 370)),
 1:dict(mouth=(289, 410),half=42,drop=34,curve=6,eyes=[(204, 266),(370, 268)],eye=(31, 26),head=(290, 270),radius=(230, 240),neck=(290, 500)),
 2:dict(mouth=(298, 412),half=72,drop=40,curve=12,eyes=[(193, 183),(383, 175)],eye=(22, 17),head=(295, 260),radius=(240, 250),neck=(295, 500)),
 3:dict(mouth=(292, 437),half=60,drop=30,curve=-20,eyes=[(160, 235),(418, 233)],eye=(24, 23),head=(290, 270),radius=(210, 230),neck=(290, 520)),
 4:dict(mouth=(295, 348),half=88,drop=32,curve=-15,eyes=[(182, 263),(402, 252)],eye=(22, 20),head=(290, 270),radius=(260, 260),neck=(290, 500)),
 5:dict(mouth=(295, 412),half=40,drop=30,curve=6,eyes=[(215, 268),(368, 268)],eye=(20, 19),head=(295, 270),radius=(230, 240),neck=(295, 480)),
 6:dict(mouth=(292, 393),half=42,drop=28,curve=4,eyes=[(182, 253),(397, 252)],eye=(22, 22),head=(290, 290),radius=(200, 260),neck=(290, 520)),
 7:dict(mouth=(290, 393),half=46,drop=30,curve=-3,eyes=[(188, 263),(386, 262)],eye=(18, 18),head=(290, 290),radius=(230, 240),neck=(290, 500)),
 8:dict(mouth=(296, 302),half=62,drop=30,curve=14,eyes=[(186, 165),(399, 166)],eye=(21, 22),head=(290, 220),radius=(220, 220),neck=(290, 450)),
 9:dict(mouth=(292, 416),half=74,drop=42,curve=22,eyes=[(202, 210),(373, 208)],eye=(22, 16),head=(290, 270),radius=(250, 260),neck=(290, 500)),
 10:dict(mouth=(298, 415),half=42,drop=28,curve=5,eyes=[(212, 253),(374, 253)],eye=(22, 21),head=(290, 270),radius=(250, 240),neck=(290, 480)),
 11:dict(mouth=(297, 410),half=28,drop=24,curve=5,eyes=[(206, 262),(379, 260)],eye=(14, 23),head=(295, 330),radius=(210, 250),neck=(295, 520)),
 12:dict(mouth=(303, 381),half=70,drop=38,curve=-6,eyes=[(220, 232),(375, 224)],eye=(22, 20),head=(295, 250),radius=(230, 240),neck=(295, 470)),
 13:dict(mouth=(298, 441),half=58,drop=34,curve=-4,eyes=[(217, 264),(372, 264)],eye=(18, 17),head=(290, 270),radius=(250, 250),neck=(290, 500)),
 14:dict(mouth=(292, 432),half=50,drop=30,curve=6,eyes=[(173, 228),(408, 228)],eye=(14, 16),head=(290, 290),radius=(250, 260),neck=(290, 500)),
 15:dict(mouth=(298, 451),half=40,drop=28,curve=6,eyes=[(211, 278),(375, 278)],eye=(25, 18),head=(295, 290),radius=(230, 240),neck=(295, 500)),
 16:dict(mouth=(304, 388),half=40,drop=32,curve=10,eyes=[(211, 261),(389, 260)],eye=(33, 28),head=(300, 270),radius=(240, 240),neck=(300, 480)),
}

def pet_face(scale=100):
    """An uploaded photo is already cropped so the chosen mouth point sits at (280,377)."""
    k=scale/100
    return dict(mouth=(280,377),half=int(56*k),drop=int(36*k),curve=5,eyes=[],eye=(1,1),
                head=(280,300),radius=(230,250),neck=(280,500))

def features(track,seconds):
    """Per frame: how open the mouth is, how wide it is, where the beat hits, and equalizer bars."""
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(track),'-t',str(seconds),'-ar',str(RATE),'-ac','1','-f','f32le','-'])
    x=np.frombuffer(raw,np.float32)
    if len(x)<RATE//2 or abs(x).max()<.0005:raise ValueError('Silent or short audio')
    step=RATE//FPS
    n=len(x)//step
    frames=lambda y:y[:n*step].reshape(n,step)
    band=lambda lo_hi,kind:sosfiltfilt(butter(4,lo_hi,kind,fs=RATE,output='sos'),x)
    loud=lambda y:np.sqrt((frames(y)**2).mean(1))
    voice=loud(band([300,3000],'bandpass'))
    level=np.clip((voice/(np.percentile(voice,95)+1e-6)-.18)/.82,0,1)
    opening=smooth(level**.8,.6)
    power=np.abs(np.fft.rfft(frames(x)*np.hanning(step),axis=1))**2
    freq=np.fft.rfftfreq(step,1/RATE)
    centroid=(power*freq).sum(1)/(power.sum(1)+1e-9)
    wide=smooth(np.clip((centroid-500)/1800,0,1),1.5)
    bass=loud(band(160,'lowpass'))
    hit=np.maximum(0,np.diff(bass,prepend=bass[0]))
    beat=smooth(np.clip(hit/(np.percentile(hit,96)+1e-6),0,1),1.6)
    edges=np.geomspace(2,power.shape[1]-1,15).astype(int)
    bars=np.stack([power[:,a:max(b,a+1)].mean(1) for a,b in zip(edges[:-1],edges[1:])],1)**.3
    bars=np.clip(smooth(bars/(np.percentile(bars,97,axis=0)+1e-9),.7,axis=0),0,1)
    return opening,wide,beat,bars

@lru_cache(maxsize=1)
def gpu_torch():
    """torch, when it can use a CUDA GPU; otherwise None."""
    if not shutil.which('nvidia-smi'):return None
    try:
        import torch
        return torch if torch.cuda.is_available() else None
    except Exception:
        return None

@lru_cache(maxsize=1)
def has_nvenc():
    return subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=s=560x560:d=0.2','-c:v','h264_nvenc','-f','null','-'],capture_output=True).returncode==0

# The same drawing code runs on numpy arrays (CPU) and torch tensors (GPU).
class CPU:
    xp=np
    def up(self,a):return a
    def down(self,img):return img
    def f32(self,a):return a.astype(np.float32)
    def u8(self,a):return a.astype(np.uint8)
    def colour(self,c):return np.array(c,np.float32)
    def zeros(self,shape):return np.zeros(shape,np.float32)
    def blur(self,a,size,sigma):return cv2.GaussianBlur(a,(size,size),sigma)
    def remap(self,img,mx,my):return cv2.remap(img,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)

class GPU:
    def __init__(self,torch):self.xp=torch
    def up(self,a):return self.xp.from_numpy(np.ascontiguousarray(a)).cuda().float()
    def down(self,img):return img.clamp(0,255).byte().contiguous().cpu().numpy()
    def f32(self,a):return a.float()
    def u8(self,a):return a
    def colour(self,c):return self.xp.tensor(c,dtype=self.xp.float32,device='cuda')
    def zeros(self,shape):return self.xp.zeros(shape,device='cuda')
    def blur(self,a,size,sigma):
        torch=self.xp
        k=torch.exp(-((torch.arange(size,device='cuda')-size//2)**2)/(2*sigma**2))
        k=k/k.sum()
        t=a[None,None]
        t=torch.nn.functional.pad(t,(size//2,)*4,mode='reflect')
        t=torch.nn.functional.conv2d(t,k.view(1,1,1,-1))
        return torch.nn.functional.conv2d(t,k.view(1,1,-1,1))[0,0]
    def remap(self,img,mx,my):
        h,w=img.shape[:2]
        grid=self.xp.stack([mx*2/(w-1)-1,my*2/(h-1)-1],-1)[None]
        out=self.xp.nn.functional.grid_sample(img.permute(2,0,1)[None],grid,mode='bilinear',padding_mode='reflection',align_corners=True)
        return out[0].permute(1,2,0)

class Puppet:
    def __init__(self,image,face,backend=None):
        self.b=backend or CPU()
        self.face,self.shut=face,None
        self.picture,self.im=image,self.b.up(image)
        h,w=image.shape[:2]
        x,y=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32))
        self.x,self.y=x,y
        hx,hy=face['head'];rx,ry=face['radius']
        dist=np.sqrt(((self.x-hx)/rx)**2+((self.y-hy)/ry)**2)
        fade=np.clip((1.55-dist)/.75,0,1)
        self.head=self.b.up((fade*fade*(3-2*fade)).astype(np.float32))
        self.x,self.y=self.b.up(x),self.b.up(y)

    def mouth(self,img,opening,wide):
        xp,be=self.b.xp,self.b
        mx,my=self.face['mouth']
        half=self.face['half']*(.82+.28*wide)
        u=(self.x-mx)/half
        across=xp.clip(1-u*u,0,1)
        line=my+self.face['curve']*u*u                  # follows the closed lips, smiling or not
        gap=self.face['drop']*opening*across**.75
        below=self.y-line
        # Jaw: skin under the lips slides down and settles back towards the chest.
        side=xp.clip(1.35-xp.abs(u),0,1)
        jaw=self.face['drop']*opening*xp.where(xp.abs(u)<1,across**.55,0)*side
        reach=xp.clip(1-(below-jaw)/62,0,1)
        src_y=xp.where(below>0,self.y-jaw*reach,self.y)
        src_y=be.f32(xp.where(below>0,xp.maximum(src_y,line),src_y))
        out=be.remap(img,self.x,src_y)
        if opening<.03:return out
        inside=xp.clip(below+.5,0,1)*xp.clip(gap-below+.5,0,1)*(across>0)
        depth=xp.clip(below/(gap+1e-3),0,1)[...,None]
        colour=be.colour((28,18,58))*(1-depth)+be.colour((45,35,105))*depth
        tongue=xp.clip(1.3-xp.sqrt((u/.66)**2+((below-gap*.95)/(gap*.45+1e-3))**2)*1.3,0,1)*.9
        colour=colour*(1-tongue[...,None])+be.colour((105,100,185))*tongue[...,None]
        teeth=xp.clip(1-xp.abs(below-2)/2.2,0,1)*xp.clip((.62-xp.abs(u))*8,0,1)*min(1,opening*1.8)
        colour=colour*(1-teeth[...,None])+be.colour((190,205,215))*teeth[...,None]
        alpha=be.blur(be.f32(inside),3,.8)[...,None]
        lips=xp.clip(1-xp.abs(below-gap-1.5)/2.5,0,1)*(across>.04)*min(1,opening*2)
        out=be.f32(out)*(1-.3*lips[...,None])
        return be.u8(xp.clip(out*(1-alpha)+colour*alpha,0,255))

    def closed_eyes(self):
        """The picture with both eyes shut: the surrounding fur is filled in and a lash line drawn."""
        rx,ry=self.face['eye']
        mask=np.zeros(self.picture.shape[:2],np.uint8)
        for centre in self.face['eyes']:
            cv2.ellipse(mask,centre,(int(rx*1.08),int(ry*1.08)),0,0,360,255,-1)
        shut=cv2.inpaint(self.picture,mask,6,cv2.INPAINT_TELEA)
        lines=shut.copy()
        for ex,ey in self.face['eyes']:
            cv2.ellipse(lines,(ex,int(ey-ry*.15)),(int(rx*.92),int(ry*.55)),0,15,165,(22,26,40),max(2,int(ry*.16)),cv2.LINE_AA)
        soft=cv2.GaussianBlur(mask,(7,7),2).astype(np.float32)[...,None]/255
        return (self.picture*(1-soft)+lines*soft).astype(np.uint8)

    def blink(self,img,amount):
        if amount<.05 or not self.face['eyes']:return img
        if self.shut is None:self.shut=self.b.up(self.closed_eyes())
        be=self.b
        ry=self.face['eye'][1]
        cover=be.zeros(self.picture.shape[:2])
        for ex,ey in self.face['eyes']:
            top,edge=int(ey-ry*1.3),int(ey-ry*1.1+2.4*ry*amount)
            cover[top:edge,ex-int(self.face['eye'][0]*1.3):ex+int(self.face['eye'][0]*1.3)]=1
        cover=be.blur(cover,3,1)[...,None]
        return be.u8(img*(1-cover)+self.shut*cover)

    def move(self,img,angle,dx,dy):
        xp,be=self.b.xp,self.b
        px,py=self.face['neck']
        a=float(np.radians(angle))*self.head
        cx,cy=self.x-px-float(dx)*self.head,self.y-py-float(dy)*self.head
        map_x=be.f32(xp.cos(a)*cx-xp.sin(a)*cy+px)
        map_y=be.f32(xp.sin(a)*cx+xp.cos(a)*cy+py)
        return be.remap(img,map_x,map_y)

    def frame(self,i,opening,wide,beat):
        opening,wide,beat=float(opening),float(wide),float(beat)
        t=i/FPS
        blink=max(np.exp(-((t-b)/.09)**2) for b in np.arange(1.6,400,3.3))
        img=self.mouth(self.blink(self.im,float(min(1,blink))),opening,wide)
        angle=3.2*np.sin(t*2.1)+1.4*np.sin(t*3.7)*opening
        self.motion=(angle,3*np.sin(t*1.3),7*beat+3.5*opening)
        return self.move(img,*self.motion)

class Lights:
    """Coloured stage lights that flash with the beat."""
    COLOURS=[(193,237,105),(120,90,255),(70,200,255),(255,170,80),(200,110,255)]
    def __init__(self,backend,size=SIZE):
        self.b=backend
        yy,xx=np.mgrid[0:size,0:size].astype(np.float32)/size
        glow=lambda cx:np.clip(1-np.sqrt((xx-cx)**2+yy**2)/.8,0,1)[...,None]**2
        self.left,self.right=self.b.up(glow(0)),self.b.up(glow(1))

    def light(self,img,i,beat):
        turn=int(i/FPS/1.6)
        a,b=(self.b.colour(self.COLOURS[(turn+k)%len(self.COLOURS)]) for k in (0,2))
        light=(self.left*a+self.right*b)*(.12+.55*float(beat))
        return self.b.u8(self.b.xp.clip(img+light,0,255))

def still(image,face,effects=(),number=None):
    """One frame of the video, mouth half open, for trying effects on before rendering."""
    image=cv2.resize(image,(SIZE,SIZE),interpolation=cv2.INTER_CUBIC)
    puppet=Puppet(image,face)
    img=puppet.mouth(puppet.im,.45,.5)
    if 'lights' in effects:img=Lights(puppet.b).light(img,0,.7)
    # Frame 24 of a pretend song: notes are in the air and the equalizer is up.
    extra=Effects(effects,face,number,[1]*24,FPS,SIZE)
    bars=.35+.6*np.abs(np.sin(np.arange(14)*1.7))
    return extra.draw(img,24,.6,bars,(0,0,0))

def render(image,face,track,out,seconds=30,effects=(),progress=None,number=None):
    """image is a BGR picture; face is FACES[n] or pet_face(). effects holds names from effects.NAMES."""
    image=cv2.resize(image,(SIZE,SIZE),interpolation=cv2.INTER_CUBIC)
    sound=features(track,seconds)
    torch=gpu_torch()
    if torch:
        try:
            return encode(image,face,track,out,sound,effects,progress,number,GPU(torch),has_nvenc())
        except Exception:
            # For example the GPU is full: finish the job on the CPU.
            logging.exception('GPU render failed, using the CPU')
    encode(image,face,track,out,sound,effects,progress,number,CPU(),False)

def encode(image,face,track,out,sound,effects,progress,number,backend,nvenc):
    puppet=Puppet(image,face,backend)
    opening,wide,beat,bars=sound
    lights=Lights(backend) if 'lights' in effects else None
    extra=Effects(effects,face,number,opening,FPS,SIZE)
    video=['h264_nvenc','-preset','p4','-rc','vbr','-cq','28','-b:v','0'] if nvenc else ['libx264','-preset','veryfast','-crf','25']
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{SIZE}x{SIZE}','-r',str(FPS),'-i','-','-i',str(track),'-map','0:v','-map','1:a:0','-t',str(len(opening)/FPS),'-c:v',*video,'-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart',str(out)],stdin=subprocess.PIPE)
    try:
        for i,values in enumerate(zip(opening,wide,beat)):
            img=puppet.frame(i,*values)
            if lights:img=lights.light(img,i,values[2])
            img=extra.draw(backend.down(img),i,float(values[2]),bars[i],puppet.motion)
            proc.stdin.write(img.tobytes())
            if progress and i%10==0:progress(i/len(opening))
    finally:
        proc.stdin.close()
        if proc.wait():raise RuntimeError('Encoding error')

if __name__=='__main__':
    # python lite_render.py <picture number> <audio file> <output.mp4> [effect,effect]
    cv2.setNumThreads(2)
    start=time.time()
    number=int(sys.argv[1])
    chosen=sys.argv[4].split(',') if len(sys.argv)>4 else ()
    render(cv2.imread(str(ROOT/f'zoo/{number}.jpg')),FACES[number],Path(sys.argv[2]),Path(sys.argv[3]),effects=chosen,number=number)
    print('seconds',round(time.time()-start,1))
