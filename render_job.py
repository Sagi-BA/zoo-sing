"""Renders one video of the queue (jobs.py): python render_job.py <folder>."""
import json,os,sys
from pathlib import Path
import cv2,numpy as np
from lite_render import FACES,ROOT,pet_face,render

folder=Path(sys.argv[1])
job=json.loads((folder/'job.json').read_text())

def progress(done):
    (folder/'progress.part').write_text(str(done))
    try:os.replace(folder/'progress.part',folder/'progress')
    except OSError:pass      # Windows: the queue was reading it this very moment

cv2.setNumThreads(2)
number=job['number']
if number is None:
    image=cv2.imdecode(np.frombuffer((folder/'picture').read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    face=pet_face(job['scale'])
else:
    image,face=cv2.imread(str(ROOT/f'zoo/{number}.jpg')),FACES[number]
render(image,face,folder/'sound',folder/'result.mp4',effects=tuple(job['effects']),progress=progress,number=number)
