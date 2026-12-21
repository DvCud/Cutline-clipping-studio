"""Build a Windows source distribution from a fixed public file list."""
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
MODULES = """app bilingual captions check_runtime clip connect coverage_check dialogue durable
export_check framing gaming_speech highlights hinglish install_runtime kick_replay library lipsync live_review
moment_quality monitor performance personalization postiz_link quality_gate recording setup_bilingual
setup_dialogue setup_vision signals smoke speech_engine speech_review studio topics voice_profile workflow"""
FILES = [m+'.py' for m in MODULES.split()] + [
    'Start Clipping.cmd','Repair Cutline.cmd','Restore Runtime.cmd','Connect Postiz.cmd',
    'requirements.txt','index.html','README.md','ClipsAI-LICENSE.txt','docs/guide.md',
    'docs/cutline.svg','docs/dashboard.png','docs/demo.gif','docs/editor.png',
    'docs/layouts.svg','docs/library.png']


def build():
    out = ROOT/'dist'/'Cutline-Windows.zip'
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix('.tmp')
    with ZipFile(tmp,'w',ZIP_DEFLATED) as archive:
        for name in FILES:
            path = ROOT/name
            if path.resolve()!=path or not path.is_file():
                raise ValueError(name)
            archive.write(path,'Cutline/'+name)
    with ZipFile(tmp) as archive:
        if archive.testzip() is not None:
            raise ValueError('Archive integrity check failed')
    tmp.replace(out)
    with out.open('rb') as f:
        digest = hashlib.file_digest(f,'sha256').hexdigest()
    out.with_suffix('.sha256').write_text(digest+'  '+out.name+'\n',encoding='ascii')
    return out


if __name__ == '__main__':
    print(build())
