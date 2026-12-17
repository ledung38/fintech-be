# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /tmp/build

# Compile TA-Lib C library (x86_64 Linux) & build Python virtualenv
RUN apt-get update \
  && apt-get install -y --no-install-recommends build-essential wget ca-certificates \
  && wget -q https://downloads.sourceforge.net/project/ta-lib/ta-lib/0.4.0/ta-lib-0.4.0-src.tar.gz \
  && tar -xzf ta-lib-0.4.0-src.tar.gz \
  && cd ta-lib \
  && ./configure --prefix=/usr/local \
  && make -j"$(nproc)" \
  && make install \
  && ldconfig \
  && rm -rf /tmp/build /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
  && pip install --no-cache-dir -r requirements.txt

# Slim runtime image
FROM python:3.11-slim AS runner

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PATH="/opt/venv/bin:$PATH"

COPY --from=builder /usr/local/lib/libta_lib* /usr/local/lib/
COPY --from=builder /usr/local/include/ta-lib /usr/local/include/ta-lib
COPY --from=builder /opt/venv /opt/venv
RUN ldconfig \
  && useradd --create-home --shell /bin/bash quant

WORKDIR /app
COPY --chown=quant:quant . .

USER quant

CMD ["python", "main.py"]
