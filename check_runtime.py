"""Offline checks for the Windows launcher. No downloads or credential access."""
import os,sys,shutil,subprocess
from pathlib import Path

def check(runtime=None):
    root=Path(__file__).resolve().parent
    sys.path.insert(0,str(runtime or root/'.runtime'))
    if shutil.disk_usage(root).free<1024**3:
        print('Cutline needs at least 1 GiB free. Long recordings need additional space.')
        return 2
    try:
        import av,yt_dlp,ctranslate2,imageio_ffmpeg,numpy,requests,faster_whisper,curl_cffi
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-version'],check=True,capture_output=True,timeout=10)
    except (ImportError,RuntimeError,OSError,subprocess.SubprocessError) as e:
        print('Runtime check failed.',type(e).__name__,'Run Repair Cutline.cmd.')
        return 1
    try:gpu=ctranslate2.get_cuda_device_count()>0
    except RuntimeError:gpu=False
    print('FFmpeg ready.', 'CUDA detected. Cached GPU models will be tried first.' if gpu else 'Using CPU speech recognition.')
    if not shutil.which('node'): print('Node missing. Some YouTube links may need Node.js.')
    if not (root/'.models/face_landmarker.task').exists():print('Tracking unavailable. Run Repair Cutline.cmd.')
    return 0
if __name__=='__main__':sys.exit(check(sys.argv[1] if len(sys.argv)>1 else None))
