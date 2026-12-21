"""Stage pinned Windows dependencies before replacing a working runtime."""
import argparse
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent


def activate(root, staged):
    live = root / '.runtime'
    previous = root / '.runtime-previous'
    if live.exists():
        if previous.exists():
            previous.rename(root / ('.runtime-backup-' + uuid.uuid4().hex))
        live.rename(previous)
    try:
        staged.rename(live)
    except OSError:
        if previous.exists() and not live.exists():
            previous.rename(live)
        raise


def recover(root):
    live = root / '.runtime'
    previous = root / '.runtime-previous'
    if not live.exists() and previous.is_dir():
        previous.rename(live)
        print('Recovered previous runtime after interrupted installation.')


def install(action):
    recover(ROOT)
    if action == 'start' and (ROOT/'.runtime/yt_dlp/__init__.py').exists():
        return
    with socket.socket() as guard:
        try:
            guard.bind(('127.0.0.1', 8741))
        except OSError:
            raise SystemExit('Close Cutline before installing or restoring dependencies.')
        if action == 'restore':
            previous = ROOT/'.runtime-previous'
            if not previous.is_dir():
                raise SystemExit('No previous runtime available.')
            swap = ROOT/('.runtime-backup-' + uuid.uuid4().hex)
            previous.rename(swap)
            try:
                activate(ROOT, swap)
            except OSError:
                if swap.exists() and not previous.exists():
                    swap.rename(previous)
                raise
            return
        with tempfile.TemporaryDirectory(dir=ROOT, prefix='.runtime-stage-') as folder:
            stage = Path(folder)/'packages'
            subprocess.run([sys.executable,'-m','pip','install','--target',str(stage),
                            '-r',str(ROOT/'requirements.txt')],check=True)
            subprocess.run([sys.executable,'-S',str(ROOT/'check_runtime.py'),str(stage)],check=True)
            activate(ROOT,stage)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['start','repair','restore'])
    install(parser.parse_args().action)
