"""One queue of videos for the whole server: made one at a time, in the order they were asked for.

One thread looks after everything. The video is rendered in a process of its own (render_job.py),
so that one that runs too long, is cancelled or whose visitor has left can really be stopped."""
import json,logging,os,shutil,signal,subprocess,sys,tempfile,threading,time
from collections import deque
from pathlib import Path

ROOT=Path(__file__).resolve().parent
FOLDER='zoo-job-'

class Full(Exception):
    pass

class Job:
    def __init__(self,session,sound,seconds,effects,number=None,picture=None,scale=100,release=None):
        """number is a built-in animal; otherwise picture and scale are the visitor's pet.
        release is called once, when the queue no longer needs the visitor's files."""
        self.session,self.seconds=session,max(1.0,seconds)
        self.inputs=dict(sound=sound,picture=picture,number=number,scale=scale,effects=list(effects))
        self.release=release
        self.state='waiting'       # running, then done, failed, timeout, cancelled or gone
        self.progress=0.0
        self.video=None
        self.submitted=self.seen=time.time()
        self.started=None

class Queue:
    def __init__(self,present,limit=300,grace=30,room=10,command=None):
        """present(session) tells whether that visitor's page is still connected."""
        self.present,self.limit,self.grace,self.room=present,limit,grace,room
        self.command=command or [sys.executable,str(ROOT/'render_job.py')]
        self.waiting=[]
        self.running=None
        self.finished=[]                  # done, and not yet taken by their visitor
        self.rates=deque(maxlen=10)       # seconds of work for each second of sound, of the latest videos
        self.lock=threading.Lock()
        self.process=self.folder=None
        self.swept=0
        threading.Thread(target=self._run,daemon=True,name='zoo-queue').start()

    def submit(self,job):
        with self.lock:
            if len(self.waiting)+bool(self.running)>self.room:raise Full      # one being made and `room` behind it
            self.waiting.append(job)

    def cancel(self,job):
        with self.lock:
            if job.state=='waiting':
                self.waiting.remove(job)
                self._end(job,'cancelled')
            elif job.state=='running':job.state='cancelled'     # the thread stops the process
            elif job in self.finished:
                self.finished.remove(job);job.video=None

    def take(self,job):
        """The finished video, handed over once."""
        with self.lock:
            if job in self.finished:self.finished.remove(job)
            video,job.video=job.video,None
            return video

    def status(self,job):
        """(state, how many are before this one, about how many seconds until it starts or None)."""
        with self.lock:
            if job.state!='waiting':return job.state,0,None
            before=self.waiting[:self.waiting.index(job)]
            ahead=len(before)+bool(self.running)
            if not self.rates:return 'waiting',ahead,None
            rate=sum(self.rates)/len(self.rates)
            seconds=sum(other.seconds for other in before)*rate
            if self.running:seconds+=self.running.seconds*rate*(1-self.running.progress)
            return 'waiting',ahead,seconds

    def _end(self,job,state):
        job.state,job.inputs=state,None      # the queue keeps nothing of the visitor's
        if job.release:
            try:job.release()
            except Exception:logging.exception('release failed')

    def _run(self):
        while True:
            time.sleep(.2)
            try:
                with self.lock:self._tick()
            except Exception:
                logging.exception('queue failed')

    def _tick(self):
        now=time.time()
        if now-self.swept>=60:
            self.swept=now;self._remove_leftovers(now)
        for job in [*self.waiting,*self.finished,*([self.running] if self.running else [])]:
            if self.present(job.session):job.seen=now
        away=lambda job:now-job.seen>self.grace
        for job in [j for j in self.waiting if away(j)]:
            self.waiting.remove(job);self._end(job,'gone')
        for job in [j for j in self.finished if away(j)]:
            self.finished.remove(job);job.video,job.state=None,'gone'
        if self.running:self._watch(away(self.running),now)
        if not self.running:
            # A page that is away for the moment keeps its place, and the next connected one goes ahead.
            ready=next((j for j in self.waiting if j.seen==now),None)
            if ready:
                self.waiting.remove(ready);self._start(ready)

    def _remove_leftovers(self,now):
        """A server that stopped in the middle of a render leaves the visitor's sound on the disk.
        No render lasts longer than the limit, so an older folder belongs to none."""
        for folder in Path(tempfile.gettempdir()).glob(FOLDER+'*'):
            try:old=now-folder.stat().st_mtime>self.limit+60
            except OSError:continue
            if old and folder!=self.folder:shutil.rmtree(folder,ignore_errors=True)

    def _start(self,job):
        self.running,job.state,job.started=job,'running',time.time()
        try:
            self.folder=Path(tempfile.mkdtemp(prefix=FOLDER))
            given=job.inputs
            (self.folder/'sound').write_bytes(given['sound'])
            if given['picture'] is not None:(self.folder/'picture').write_bytes(given['picture'])
            (self.folder/'job.json').write_text(json.dumps({k:given[k] for k in ('number','scale','effects')}))
            with open(self.folder/'log','wb') as log:
                self.process=subprocess.Popen([*self.command,str(self.folder)],stdout=log,stderr=log,cwd=ROOT,
                                              env=dict(os.environ,PYTHONUTF8='1'),start_new_session=os.name!='nt')
        except Exception:
            logging.exception('could not start the render')
            self._finish('failed')

    def _watch(self,away,now):
        job=self.running
        try:job.progress=float((self.folder/'progress').read_text())
        except (OSError,ValueError):pass
        code=self.process.poll()
        if job.state=='cancelled':self._finish('cancelled')
        elif code==0 and (self.folder/'result.mp4').exists():
            job.video=(self.folder/'result.mp4').read_bytes()
            self._finish('done')
        elif code is not None:
            logging.error('render failed: %s',(self.folder/'log').read_text('utf8','replace')[-3000:])
            self._finish('failed')
        elif now-job.started>self.limit:self._finish('timeout')
        elif away:self._finish('gone')

    def _finish(self,state):
        """Stops what is still running, and only then frees the place for the next one."""
        job,process=self.running,self.process
        if process and process.poll() is None:
            # The whole tree: the render has ffmpeg under it.
            if os.name=='nt':subprocess.run(['taskkill','/F','/T','/PID',str(process.pid)],capture_output=True)
            else:
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            process.wait()
        if self.folder:shutil.rmtree(self.folder,ignore_errors=True)
        self.running=self.process=self.folder=None
        took=time.time()-job.started
        if state=='done':
            self.rates.append(took/job.seconds)
            self.finished.append(job)
        # For measuring the live server: no names, files or text.
        print(f'zoo-render result={state} sound={job.seconds:.1f}s waited={job.started-job.submitted:.1f}s took={took:.1f}s waiting={len(self.waiting)}',flush=True)
        self._end(job,state)
