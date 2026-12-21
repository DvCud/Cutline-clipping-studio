"""Local hardware budgets. Never change system-wide power settings."""
import os
import shutil
import subprocess
import threading
import time

import durable

MODES = ('auto', 'background', 'eco')
mode = 'auto'
cores = os.cpu_count() or 2
_probe_lock = threading.Lock()
_next_probe = 0
_free = None
retry_at = 0


def free_vram():
    """First NVIDIA adapter, MiB. None leaves ASR's native probe in charge."""
    global _next_probe, _free
    with _probe_lock:
        if time.monotonic() >= _next_probe:
            try:
                result = subprocess.check_output(
                    ['nvidia-smi', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
                    timeout=2, stderr=subprocess.DEVNULL)
                _free = int(result.splitlines()[0])
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
                _free = None
            _next_probe = time.monotonic() + 15
        return _free


def allow_lookahead():
    # Keep space for the encoder and the next speech window on smaller GPUs.
    if not parallel():
        return False
    free=free_vram()
    return free is None or free>=768


def model_changed():
    global _next_probe
    with _probe_lock:
        _next_probe=0


def nvenc(live):
    if time.monotonic() < retry_at:
        return False
    free = free_vram()
    return live if free is None else free >= 512


def parallel():
    return mode == 'auto' and cores >= 6


def threads():
    return min(4, max(1, cores // {'auto': 2, 'background': 3, 'eco': 6}[mode]))


def preview():
    return 720 if mode == 'eco' else 1280 if parallel() else 960


class LowSpace(OSError):
    pass


def check_space(folder, job, estimate):
    job['forecastBytes'] = int(estimate) + durable.reserve
    if shutil.disk_usage(folder).free < job['forecastBytes']:
        raise LowSpace(f"Estimated free space needed: {job['forecastBytes']/1024**3:.2f} GiB including reserve.")


def track_size(track, duration):
    return track.get('filesize') or track.get('filesize_approx') or (duration or 0)*(track.get('tbr') or 0)*125


def cleanup(root):
    # Called before recovering jobs. Never touch durable capture or library directories.
    cutoff = time.time() - 86400
    for path in root.glob('cutline-scratch-*'):
        if (path.is_dir() and not path.is_symlink() and not path.is_junction()
                and (path/'.cutline-temp').is_file() and path.stat().st_mtime < cutoff):
            shutil.rmtree(path, ignore_errors=True)
