"""Local transcription and conservative, extractive receipt fields."""
import importlib.util
import os
import re
import wave
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(os.getenv('WHISPER_MODEL_PATH', Path(__file__).parent / 'models' / 'ggml-base-q5_1.bin'))
LANGUAGES = {'en-IN': 'en', 'kn-IN': 'kn', 'hi-IN': 'hi', 'unknown': 'auto'}
LABELS = {
    'device': r'device(?: name)?|phone model|model|ಮಾದರಿ|ಮೊಬೈಲ್ ಮಾದರಿ|ಮಾಡೆಲ್|मॉडल|फ़ोन मॉडल|फोन मॉडल',
    'problem': r'(?:reported )?problem|issue|ಸಮಸ್ಯೆ|ದೋಷ|समस्या|दिक्कत',
    'condition': r'(?:visible )?conditions?|(?:visible )?damage(?=\s*[:;,])|ಸ್ಥಿತಿ|ಹಾನಿ|हालत|स्थिति',
    'accessories': r'accessor(?:ies|y)(?: received)?|ಜೊತೆಗಿನ ವಸ್ತುಗಳು|ಪರಿಕರಗಳು|सामान|एक्सेसरीज़|एक्सेसरीज',
}
LABEL = re.compile(r'(?<!\w)(?:' + '|'.join(f'(?P<{name}>{words})' for name, words in LABELS.items()) + r')(?!\w)', re.IGNORECASE)
# Short unlabeled notes are split only at familiar, distinct repair phrases. The
# output always uses the original text. An uncertain boundary is left for review.
DEVICE = re.compile(r'^(?:samsung|apple|iphone|redmi|realme|oneplus|one plus|pixel|google|motorola|moto|nokia|iqoo|poco|vivo|oppo)\b', re.I)
PROBLEM = re.compile(r"(?<!\w)(?:(?:not |never |sometimes |stops? )?charg(?:ing|es)|won['’]?t (?:charge|start)|does(?:n['’]?t| not) (?:charge|start|turn on)|(?:screen|speaker|camera|battery|display) (?:is |won['’]?t |does|keeps |stops|flicker)|charging port)", re.I)
CONDITION = re.compile(r'(?<!\w)(?:(?:no (?:visible )?|a |small |minor |deep )?(?:scratch(?:es|ed)?|crack(?:s|ed)?|dent(?:s|ed)?)(?!\w)|no visible damage|not inspected)', re.I)
ACCESSORIES = re.compile(r'(?<!\w)(?:(?:with(?:out)? |only (?:a |the )?|no |one |a |the )?(?:charger|cable|case|earphones?)\b|no accessories|not checked)', re.I)
TRIM = ' \t\r\n,.;:!?।–—-'


def available():
    return MODEL_PATH.is_file() and importlib.util.find_spec('pywhispercpp') is not None


@lru_cache(maxsize=1)
def model():
    from pywhispercpp.model import Model
    return Model(str(MODEL_PATH.resolve()), n_threads=min(4, os.cpu_count() or 1),
                 print_realtime=False, print_progress=False, print_timestamps=False,
                 no_context=True, redirect_whispercpp_logs_to=None)


def transcribe(path, language):
    import numpy as np
    with wave.open(str(path), 'rb') as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').astype('float32') / 32768
    if len(samples) == 0 or np.max(np.abs(samples)) < 0.002:
        return ''
    segments = model().transcribe(samples, language=LANGUAGES[language], translate=False)
    return ' '.join(s.text.strip() for s in segments if s.text.strip()).strip()


def empty(status='missing'):
    return {'value': '', 'quote': '', 'status': status, 'source': 'none'}


def parse_note(text):
    fields = {name: empty() for name in LABELS}
    def put(name, fragment):
        value = fragment.strip(TRIM)
        if not value:
            return
        if fields[name]['status'] != 'missing' or len(value) > 1000:
            fields[name] = empty('ambiguous')
        else:
            fields[name] = {'value': value, 'quote': value, 'status': 'present', 'source': 'extracted'}

    labels = list(LABEL.finditer(text))
    if labels:
        # Label-led speech makes the boundaries explicit in any supported script.
        if text[:labels[0].start()].strip(TRIM):
            prefix = text[:labels[0].start()].strip(TRIM)
            if DEVICE.match(prefix) and not PROBLEM.search(prefix):
                put('device', prefix)
        for i, label in enumerate(labels):
            end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
            put(label.lastgroup, text[label.end():end])
        return fields

    note = text.strip(TRIM)
    starts = []
    if DEVICE.match(note):
        starts.append((0, 'device'))
    for field, pattern in [('problem', PROBLEM), ('condition', CONDITION), ('accessories', ACCESSORIES)]:
        match = pattern.search(note)
        if match:
            starts.append((match.start(), field))
    starts.sort()
    for i, (start, field) in enumerate(starts):
        end = starts[i+1][0] if i+1 < len(starts) else len(note)
        # Unrecognised lead-ins can contain a negation. Keep the span intact.
        if i == 0 and start > 0:
            start = 0
        put(field, note[start:end])
    return fields
