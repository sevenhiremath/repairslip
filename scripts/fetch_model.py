"""Fetch and verify the public multilingual Whisper weights before the first run."""
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

FILENAME = 'ggml-base-q5_1.bin'
URL = ('https://huggingface.co/ggerganov/whisper.cpp/resolve/'
       'f281eb45af861ab5e5297d23694b7d46e090c02c/' + FILENAME)
SHA256 = '422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898'


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch(directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / FILENAME
    if target.exists() and checksum(target) == SHA256:
        return target
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as out:
        temp = Path(out.name)
    try:
        req = Request(URL, headers={'User-Agent': 'RepairSlip-model-setup/1.0'})
        with urlopen(req, timeout=120) as source, temp.open('wb') as dest:
            shutil.copyfileobj(source, dest)
        if checksum(temp) != SHA256:
            raise ValueError('Incomplete download or model checksum mismatch. Run setup again.')
        os.chmod(temp, 0o644)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


if __name__ == '__main__':
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / 'models'
    print(fetch(root))
