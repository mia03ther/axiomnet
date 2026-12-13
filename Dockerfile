FROM python:3.12-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# Pinned Lean 4 toolchain (every validator must run the same kernel version)
COPY lean-toolchain ./
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --default-toolchain "$(tr -d '[:space:]' < lean-toolchain)"
ENV PATH="/root/.elan/bin:${PATH}"
ENV PYTHONUTF8=1
ENV PYTHONIOENCODING=utf-8

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir -e . \
    && python scripts/verify_benchmarks.py --require-lean

EXPOSE 8000
# Bind to 0.0.0.0 inside the container so `docker run -p 8000:8000` works from the host.
CMD ["python", "-m", "axiomnet.api.server", "--host", "0.0.0.0", "--port", "8000"]
