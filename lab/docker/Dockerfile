FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN adduser --disabled-password --gecos "" jarvis
WORKDIR /workspace
USER jarvis

CMD ["python", "--version"]
