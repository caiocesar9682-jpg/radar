FROM python:3.12-slim
WORKDIR /app
COPY radar_relay.py .
CMD ["sh", "-c", "python radar_relay.py --host 0.0.0.0 --port ${PORT:-8765}"]
