"""Optional local dialogue models. Run once using Python 3.13."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

root=Path(__file__).resolve().parent/'.models'
base='https://github.com/k2-fsa/sherpa-onnx/releases/download/'
para='sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8'
speaker='wespeaker_en_voxceleb_resnet34_LM.onnx'


def fetch(path,asset,digest,base=base):
    if path.is_file():
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()==digest:return
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        partial=Path(scratch)/'download'
        with urllib.request.urlopen(base+asset,timeout=120) as response, partial.open('wb') as dest:
            shutil.copyfileobj(response,dest)
        with partial.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
                raise ValueError('Unexpected model checksum')
        os.replace(partial,path)


if __name__=='__main__':
    root.mkdir(exist_ok=True)
    subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','--upgrade','--target',
                    str(root/'parakeet-lib'),'sherpa-onnx==2.0.4','sherpa-onnx-core==2.0.4','--no-deps'],check=True)
    fetch(root/'phase11-speaker.onnx','speaker-recongition-models/'+speaker,
          'ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b')
    archive=root/(para+'.tar.bz2')
    fetch(archive,'asr-models/'+archive.name,
          '6fc4426b54aa549a0019b8a75b8dea59164e71790a37ac56a045ad57f915f714')
    target=root/para
    target.mkdir(exist_ok=True)
    names={'tokens.txt','encoder.int8.onnx','decoder.int8.onnx','joiner.int8.onnx'}
    with tempfile.TemporaryDirectory(dir=root) as scratch,tarfile.open(archive,'r|bz2') as tar:
        for entry in tar:
            name=Path(entry.name).name
            if not entry.isfile() or name not in names:continue
            with tar.extractfile(entry) as src,(Path(scratch)/name).open('wb') as dest:
                shutil.copyfileobj(src,dest)
            os.replace(Path(scratch)/name,target/name)
            names.remove(name)
    if names:raise ValueError('Missing model files')
    print('Local speaker and dialogue models installed.')
