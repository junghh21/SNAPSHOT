FROM python:3.11-slim

LABEL org.opencontainers.image.source="https://github.com/junghh21/SNAPSHOT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Seoul

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    libgomp1 \
    procps \
    tzdata \
    git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY llm_chain.py /app/llm_chain.py
COPY market_briefing.py /app/market_briefing.py
COPY lpg_briefing.py /app/lpg_briefing.py
