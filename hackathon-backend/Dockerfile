# syntax=docker/dockerfile:1

# Placeholder stage for the local nyra-services checkout. Supplying
# `--build-context nyra=<checkout path>` (wired from NYRA_LOCAL_CONTEXT in
# docker-compose.yaml) overrides this stage with the local source, so the
# backend image installs nyra-services directly from the local checkout, with
# no git token. Without the context the stage stays empty and the install is
# skipped.
FROM scratch AS nyra

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ARG HTTP_PROXY
ARG HTTPS_PROXY
ARG FTP_PROXY
ARG NO_PROXY=.intel.com,intel.com,localhost,127.0.0.1
ARG http_proxy
ARG https_proxy
ARG ftp_proxy
ARG no_proxy=.intel.com,intel.com,localhost,127.0.0.1

ENV HTTP_PROXY=${HTTP_PROXY}
ENV HTTPS_PROXY=${HTTPS_PROXY}
ENV FTP_PROXY=${FTP_PROXY}
ENV NO_PROXY=${NO_PROXY}
ENV http_proxy=${http_proxy}
ENV https_proxy=${https_proxy}
ENV ftp_proxy=${ftp_proxy}
ENV no_proxy=${no_proxy}

ENV UV_NO_DEV=1
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    bash \
    git \
    build-essential \
    unixodbc \
    unixodbc-dev \
    openssl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Trust the Intel corporate CA only when intel-ca.crt is present in the build
# context (needed inside Intel networks). On external hosts the file is absent,
# so the install step is skipped and the public CA bundle is used.
RUN --mount=type=bind,target=/build-context \
    if [ -f /build-context/intel-ca.crt ]; then \
      cp /build-context/intel-ca.crt /usr/local/share/ca-certificates/intel-ca.crt \
      && update-ca-certificates; \
    else \
      echo "intel-ca.crt not in build context; skipping corporate CA install"; \
    fi

COPY requirements.txt /app/requirements.txt

RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system -r requirements.txt

# Optional internal-only package, installed directly from the local
# nyra-services checkout supplied as the `nyra` build context (see FROM
# scratch AS nyra above); docker-compose.yaml wires that context from
# NYRA_LOCAL_CONTEXT. With no checkout supplied the install is skipped and the
# chat endpoint returns a clean error until the package and NYRA_API_KEY are
# configured.
RUN --mount=type=bind,from=nyra,source=.,target=/nyra-src \
    if [ -f /nyra-src/pyproject.toml ]; then \
      echo "Installing nyra-services from the local nyra build context"; \
      uv pip install --system --native-tls /nyra-src \
        || echo "WARNING: local nyra-services install failed; chat will be disabled."; \
    else \
      echo "No local nyra checkout in the nyra build context; skipping the nyra-services install"; \
    fi

COPY . /app

EXPOSE 8004

# Run the application
CMD ["uvicorn", "main:app", "--port", "8004", "--host", "0.0.0.0", "--workers", "1"]
