"""Install local vision assets independently of the speech model environment."""
import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path

root=Path(__file__).resolve().parent/'.models'
url='https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'
digest='64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff'

if __name__=='__main__':
    root.mkdir(exist_ok=True)
    subprocess.run([sys.executable,'-m','pip','install','--upgrade','--target',str(root/'vision-lib'),
                    '--only-binary=:all:','--no-deps','mediapipe==1.4.0','opencv-python-headless==5.1.0.95',
                    'absl-py==2.5.1','flatbuffers==26.12.11','cffi==2.1.1','pycparser==3.12','sounddevice==0.5.6','matplotlib==3.11.2','contourpy==1.4.0',
                    'cycler==0.12.1','fonttools==4.69.1','kiwisolver==1.5.1','pillow==13.0.0','pyparsing==3.3.4','python-dateutil==4.0.0','six==1.17.0','packaging==26.4'],check=True)
    with urllib.request.urlopen(url,timeout=60) as response:
        model=response.read()
    if hashlib.sha256(model).hexdigest()!=digest:
        raise ValueError('Unexpected face landmark model checksum')
    tmp=root/'face_landmarker.tmp'
    tmp.write_bytes(model)
    tmp.replace(root/'face_landmarker.task')
