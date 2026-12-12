# ESCO skill assistant (web app + MCP server) for the university VM.
# The VM's own Python is 3.8; the app needs 3.10+, so it runs in this image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HOME=/hf HOME=/tmp

WORKDIR /app

# CPU-only torch first, so sentence-transformers does not pull the CUDA build
# (the 300M embedding model only encodes short queries here).
COPY requirements.txt .
RUN pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt

# GPU build, only for the linker profile course_lines_rerank (deploy/LINKER_PROFILES.md):
#   docker compose build --build-arg TORCH_VARIANT=cu126
# The default (cpu) leaves the layers above untouched and this step changes nothing,
# so the usual deploy builds the same image. The CUDA variant must exist for
# torch 2.14.0 and suit the VM's driver (nvidia-smi); the second pip line re-asserts
# the pins, and pip check fails the build on a broken set. The GPU build also gets a C
# compiler: Triton (used by torch on CUDA) compiles kernels at run time.
ARG TORCH_VARIANT=cpu
RUN if [ "$TORCH_VARIANT" != "cpu" ]; then \
      apt-get update \
   && apt-get install -y --no-install-recommends gcc libc6-dev \
   && rm -rf /var/lib/apt/lists/* \
   && pip uninstall -y torch \
   && pip install torch==2.14.0 --index-url "https://download.pytorch.org/whl/$TORCH_VARIANT" \
   && pip install -r requirements.txt \
   && pip check; \
    fi

# Saved in every session file, so results can be tied to the code that produced them:
#   GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build
ARG GIT_COMMIT=unknown
ENV ESCO_VERSION=$GIT_COMMIT

COPY pyproject.toml README.md ./
COPY src ./src
# With the "tracing" extra: langfuse and OpenTelemetry, at the pins in pyproject.toml. They are only loaded with
# LANGFUSE_TRACING=1 and the keys set (docs/tracing.md). The package has no other dependencies of its own.
RUN pip install ".[tracing]" && pip check

EXPOSE 8090
CMD ["python", "-m", "esco_agent.web"]
