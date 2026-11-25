FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.6.0 torchvision==0.21.0 && pip install --no-cache-dir -r requirements.txt
COPY *.py .
RUN groupadd -g 10001 worker && useradd -u 10001 -g worker -m worker && mkdir /models /data && chown worker:worker /models /data
USER worker
WORKDIR /models
ENV PYTHONUNBUFFERED=1 OPENCV_FFMPEG_CAPTURE_OPTIONS=rtsp_transport;tcp YOLO_CONFIG_DIR=/models
CMD ["python", "/app/main.py"]
