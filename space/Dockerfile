# partscribe on Hugging Face Spaces (Docker SDK). Copy this file and README.md into a new Space.
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends git ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Spaces run as user 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PARTSCRIBE_LIBRARY=/tmp/partscribe \
    PYTHONUNBUFFERED=1
WORKDIR /home/user/app

# The small CPU build of PyTorch first (Spaces' free hardware has no graphics card),
# then partscribe with full-song support.
RUN pip install --no-cache-dir --user torch torchaudio --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir --user \
       "partscribe[separate] @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"

EXPOSE 7860
# --public: no shared library between visitors, uploads deleted after a day.
CMD ["partscribe", "app", "--public", "--port", "7860"]
