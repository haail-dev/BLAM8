#!/usr/bin/env bash
# Build only the isolated WhatsApp pilot. No audio or credentials in build inputs.
set -euo pipefail
python -m pip install --only-binary=:all: fastapi==0.135.2 uvicorn==0.32.1 httpx==0.28.1 \
    pydantic-settings==2.7.1 redis==5.2.1 aiortc==1.17.2 av==19.1.0 espeakng-loader==0.2.4 \
    numpy==2.2.6 soundfile==0.13.1 pywhispercpp==1.5.1
mkdir -p data
model=data/ggml-tiny.en-q5_1.bin
digest=c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b
if ! echo "$digest  $model" | sha256sum -c --status; then
    curl --fail --silent --show-error --location --proto '=https' --max-time 150 --retry 2 \
        https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-tiny.en-q5_1.bin \
        --output "$model.part"
    echo "$digest  $model.part" | sha256sum -c -
    mv "$model.part" "$model"
fi
OPENBLAS_NUM_THREADS=1 python -I src/app/whatsapp_transcribe.py --check
python -I -c 'import aiortc, av'
echo 'Speech check' | python -I src/app/whatsapp_speak.py > /dev/null
