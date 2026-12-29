"""Optional video effects. They are drawn into the frames, so they stay when a video is shared."""
import cv2,numpy as np

NAMES=('confetti','lights','glasses','crown','disco','notes','equalizer','zoom')
# OpenCV colours are blue, green, red.
COLOURS=[(193,237,105),(120,90,255),(70,200,255),(255,170,80),(200,110,255)]
GOLD=(60,200,255)
# Where the crown sits on every animal (bottom centre, 560x560 picture).
CROWNS=[(280,112),(290,128),(295,75),(290,125),(292,80),(292,100),(290,85),(290,105),
        (294,80),(290,88),(293,98),(295,155),(298,128),(295,85),(290,80),(295,135),(300,108)]

def accessories(face,names,number,size):
    """One transparent layer with the glasses and crown, drawn once per video."""
    layer=np.zeros((size,size,4),np.uint8)
    if not face['eyes']:return None          # an uploaded photo has no marked eyes
    (ax,ay),(bx,by)=face['eyes']
    span=float(np.hypot(bx-ax,by-ay))
    solid=lambda c:(*c,255)
    if 'crown' in names and number is not None:
        cx,base=CROWNS[number]
        w=float(np.clip(span*.75,80,140));h=w*.62
        base=max(base,int(h*1.12)+14)          # keep the whole crown inside the picture
        pts=np.array([(cx-w/2,base),(cx-w*.56,base-h),(cx-w*.24,base-h*.52),(cx,base-h*1.12),
                      (cx+w*.24,base-h*.52),(cx+w*.56,base-h),(cx+w/2,base)],np.int32)
        cv2.fillPoly(layer,[pts],solid(GOLD),cv2.LINE_AA)
        cv2.polylines(layer,[pts],True,solid((20,110,190)),3,cv2.LINE_AA)
        cv2.rectangle(layer,(int(cx-w/2),int(base-h*.2)),(int(cx+w/2),int(base)),solid((35,160,230)),-1)
        for k,colour in zip((-1,0,1),((90,60,235),(220,150,40),(90,60,235))):
            cv2.circle(layer,(int(cx+k*w*.28),int(base-h*.1)),max(3,int(w*.055)),solid(colour),-1,cv2.LINE_AA)
        for p in (pts[1],pts[3],pts[5]):
            cv2.circle(layer,(int(p[0]),int(p[1])),max(4,int(w*.06)),solid((180,235,255)),-1,cv2.LINE_AA)
    if 'glasses' in names:
        rx=int(max(span*.3,face['eye'][0]*1.35));ry=int(rx*.74)
        tilt=float(np.degrees(np.arctan2(by-ay,bx-ax)))
        thick=max(4,int(rx*.13))
        frame=solid((25,20,20))
        for (x,y),side in (((ax,ay),-1),((bx,by),1)):
            cv2.line(layer,(x+side*rx,y-ry//4),(int(x+side*rx*1.65),y-ry//2),frame,thick,cv2.LINE_AA)
            cv2.ellipse(layer,(x,y),(rx,ry),tilt,0,360,(45,28,22,235),-1,cv2.LINE_AA)
            cv2.ellipse(layer,(x,y),(rx,ry),tilt,0,360,frame,thick,cv2.LINE_AA)
            cv2.ellipse(layer,(x,y),(int(rx*.68),int(ry*.68)),tilt,200,250,(255,245,235,255),max(2,thick//2),cv2.LINE_AA)
        cv2.line(layer,(ax+rx-2,ay-ry//3),(bx-rx+2,by-ry//3),frame,thick,cv2.LINE_AA)
    return layer if layer[...,3].any() else None

def overlay(img,layer):
    alpha=layer[...,3:].astype(np.float32)/255
    return (img*(1-alpha)+layer[...,:3]*alpha).astype(np.uint8)

def heart(img,x,y,r,colour):
    t=np.linspace(0,2*np.pi,30)
    px=16*np.sin(t)**3
    py=-(13*np.cos(t)-5*np.cos(2*t)-2*np.cos(3*t)-np.cos(4*t))
    cv2.fillPoly(img,[np.stack([x+px*r/16,y+py*r/16],1).astype(np.int32)],colour,cv2.LINE_AA)

def note(img,x,y,r,colour):
    head,stem=(int(x),int(y)),(int(x+r*.55),int(y))
    cv2.ellipse(img,head,(int(r*.62),int(r*.46)),-20,0,360,colour,-1,cv2.LINE_AA)
    top=(stem[0],int(y-r*2))
    cv2.line(img,stem,top,colour,max(2,int(r*.2)),cv2.LINE_AA)
    cv2.line(img,top,(int(top[0]+r*.7),int(top[1]+r*.6)),colour,max(2,int(r*.28)),cv2.LINE_AA)

class Effects:
    def __init__(self,names,face,number,opening,fps,size,seed=7):
        self.names,self.face,self.fps,self.size=set(names),face,fps,size
        r=np.random.default_rng(seed)
        count=70
        self.x,self.y=r.uniform(0,size,count),r.uniform(0,size+80,count)
        self.speed,self.phase=r.uniform(1.6,4.2,count),r.uniform(0,6.3,count)
        self.width=r.uniform(4,8,count)
        self.tint=r.integers(0,len(COLOURS),count)
        self.layer=accessories(face,self.names,number,size)
        # A new note or heart leaves the mouth while it is open, at most five times a second.
        self.born=[]
        for i,o in enumerate(opening):
            if o>.3 and (not self.born or i-self.born[-1]>=5):self.born.append(i)
        self.drift=r.uniform(-2.6,2.6,len(self.born))
        self.spots=list(zip(r.uniform(30,190,22),r.uniform(0,6.3,22),r.uniform(6,11,22),r.integers(0,len(COLOURS),22)))

    def draw(self,img,i,beat,bars,motion):
        """img is a BGR frame after the head moved; motion is (angle, dx, dy) of the head."""
        size,names=self.size,self.names
        if self.layer is not None:
            angle,dx,dy=motion
            a=np.radians(angle);px,py=self.face['neck']
            turn=np.array([[np.cos(a),np.sin(a)],[-np.sin(a),np.cos(a)]])
            shift=np.array([px+dx,py+dy])-turn@np.array([px,py])
            img=overlay(img,cv2.warpAffine(self.layer,np.column_stack([turn,shift]),(size,size)))
        if 'disco' in names:
            small=np.zeros((140,140,3),np.uint8)
            for radius,angle,dot,tint in self.spots:
                a=angle+i/self.fps*(.9 if tint%2 else -.7)
                cv2.circle(small,(int(70+radius*.55*np.cos(a)),int(70+radius*.55*np.sin(a))),int(dot*.55+beat*2),COLOURS[tint],-1,cv2.LINE_AA)
            glow=cv2.resize(cv2.GaussianBlur(small,(7,7),1.6),(size,size))
            img=cv2.add((img*.86).astype(np.uint8),(glow*(.55+.35*beat)).astype(np.uint8))
        img=np.ascontiguousarray(img)
        if 'confetti' in names:
            for k in range(len(self.x)):
                y=(self.y[k]+self.speed[k]*i)%(size+80)-40
                x=self.x[k]+14*np.sin(i*.09+self.phase[k])
                spin=i*.16+self.phase[k]
                box=((float(x),float(y)),(float(self.width[k]),float(1+self.width[k]*1.6*abs(np.cos(spin)))),float(spin*40%360))
                cv2.fillConvexPoly(img,cv2.boxPoints(box).astype(np.int32),COLOURS[self.tint[k]],cv2.LINE_AA)
        if 'notes' in names:
            mx,my=self.face['mouth']
            for n,(start,drift) in enumerate(zip(self.born,self.drift)):
                age=i-start
                if not 0<=age<45:continue
                x=mx+drift*age*1.6+np.sin(age*.2+n)*9
                y=my-age*4.2+age*age*.02
                radius=8+min(age,20)*.5
                (heart if n%3==2 else note)(img,x,y,radius,COLOURS[n%len(COLOURS)])
        if 'zoom' in names:
            mx,my=self.face['mouth']
            grow=cv2.getRotationMatrix2D((float(mx),float(my-60)),0,1+.09*float(beat))
            img=cv2.warpAffine(img,grow,(size,size),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REFLECT_101)
        if 'equalizer' in names:
            under=img.copy()
            step=size/len(bars)
            for k,value in enumerate(bars):
                x=int(k*step+3);top=int(size-8-value*95)
                cv2.rectangle(under,(x,top),(int(x+step-6),size-8),COLOURS[k%len(COLOURS)],-1)
            img=cv2.addWeighted(under,.8,img,.2,0)
        return img
