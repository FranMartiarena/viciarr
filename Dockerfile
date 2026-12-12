FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY viciarr ./viciarr
COPY locales ./locales

# Unprivileged user; /data is where state.json lives (mount a volume there)
RUN useradd --uid 10001 --no-create-home viciarr && mkdir /data && chown 10001:10001 /data
USER viciarr
VOLUME /data

CMD ["python", "-m", "viciarr"]
