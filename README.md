# RepairSlip

A voice receipt for the moment someone leaves a phone at a repair counter. The worker speaks the model, reported problem, visible condition and accessories, checks the draft with the customer, then saves a numbered receipt. Built for small mobile repair shops in Bengaluru, in the **Livelihoods and small business** track of Build for Bharat.

## Start with Docker

From a machine with Docker and Compose installed:

```sh
git clone https://github.com/sevenhiremath/repairslip.git
cd repairslip
docker compose up --build
```

Open **http://localhost:8000**. The default build uses the CPU and starts with no `.env`, account or API key. On the first build Docker needs internet to install Python packages, FFmpeg and a checksum-verified 60 MB multilingual Whisper model. The resulting image can transcribe without an external speech service. Saved receipts use a named SQLite volume. Stop it with `docker compose down`; that keeps the volume.

## Try a handover

1. Open **New receipt**. Tap **Start recording** and allow the microphone. Say “Device Samsung Galaxy. Problem charging stops sometimes. Condition scratch on the back.” Tap **Stop**, or wait for the 25 second limit. Chrome and Edge can use the microphone on localhost or HTTPS. **Open a voice note** also accepts an existing recording.
2. The draft shows the model, issue and condition. Since you left out the accessories, the app asks about them. Record “The customer did not leave the phone charger.” Read the proposed change and tap **Accept**. Use **Record again** if a word is wrong. The example audio files in `examples/` contain these two fictional lines, spoken by a synthetic English voice. Both files run through the same recognition service as microphone input.
3. Use **Correct** beside any field to change just that field. If you could not verify the condition or accessories, explicitly choose **Not inspected** or **Not checked**. Inspect the four details with the customer, mark them checked, and **Save receipt**. The server returns the receipt number. Open **Recent receipts** or **Print receipt** to retrieve it.

## How it works

The browser records a short voice note. FastAPI decodes it with FFmpeg and runs multilingual Whisper base (quantized Q5_1) through `pywhispercpp`. A small parser copies text into candidate fields. Speaking a field name before its value gives the clearest boundaries. The app asks about missing or ambiguous values. It preserves the words it recognized, including negatives and mixed-language model names. A plausible speech error can still survive that process, so the operator reviews every field.

A field correction stays a proposal until the operator accepts it. The revision check rejects stale edits. Confirming a receipt happens in one SQLite transaction, with an idempotency key that the browser keeps for retries. A retry of the same save returns the same receipt. Server-side audio files are temporary. The browser keeps a replay in memory during review, with a 30 minute timeout. Confirming clears the full transcript from the draft. In the default Compose demo receipts belong to the browser that created them; keep its cookies to reopen them later. Use fictional details when sharing a demo.

## Language and evidence

The interface has English, Kannada and Hindi options and uses the selected language as a speech recognition hint. The English demonstration uses synthetic recordings. It includes a genuine transcription error that the worker catches. Kannada and Hindi labels and text intake have automated checks. Recognition quality for real speakers, regional accents and mixed-language speech at a noisy counter still needs shop testing. The planned three-shop trial and 25% time-saving target are proposals.

## Checks

```sh
docker compose exec app python -m unittest discover -s tests -v
python scripts/check_running.py http://localhost:8000
```

The second command runs against the actual server. It uploads both fictional recordings, checks the missing field, accepts the answer and retries the save. The GitHub Actions Compose check starts from a fresh checkout, runs both checks and reopens the saved receipt after a restart.

## Run with Python instead

Use Python 3.12 and FFmpeg on your PATH. Create and activate a virtual environment, then run:

```sh
python -m pip install -r requirements.txt
python scripts/fetch_model.py
python run.py
```

## Optional settings

`.env.example` lists optional settings. Leave `SARVAM_API_KEY` empty for the local voice flow. Setting that variable explicitly switches speech and summary extraction to Sarvam and sends the note to that provider. A provider outage or exhausted credit leaves the draft available for correction. The cloud adapter has mock tests only. The public demo requires no paid service or key.

Whisper model source and license: [ggerganov/whisper.cpp on Hugging Face](https://huggingface.co/ggerganov/whisper.cpp). Speech bindings: [pywhispercpp](https://github.com/absadiki/pywhispercpp). The setup script pins and verifies the model file. The prototype records handovers only. Diagnosis, pricing and payments are outside its scope.
