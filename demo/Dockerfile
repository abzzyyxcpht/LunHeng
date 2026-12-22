# 论衡 (LunHeng) — 评委一键体验镜像（零密钥离线可用 + 可选多协议 openJiuwen 联网智能体）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    LUNHENG_WORKSWARM_PYTHON=/opt/workswarm-venv/bin/python

WORKDIR /app

# Optional pip index override at build time (unset by default; default PyPI stays unchanged for judges)
ARG PIP_INDEX_URL

# 1. Install main application dependencies (openJiuwen agent-core + FastMCP + pypdf)
COPY requirements.txt requirements-workswarm.txt ./
RUN python -m venv /opt/lunheng-venv \
    && /opt/lunheng-venv/bin/pip install --upgrade pip \
    && /opt/lunheng-venv/bin/pip install -r requirements.txt

# 2. Install isolated WorkSwarm orchestration environment (SwarmFlow + BudgetLedger + WAL)
# The worker resolves its interpreter path before spawning it. Keep that path in the venv.
RUN python -m venv --copies /opt/workswarm-venv \
    && /opt/workswarm-venv/bin/pip install --upgrade pip \
    && /opt/workswarm-venv/bin/pip install -r requirements-workswarm.txt

# 3. Copy LunHeng application code, config, sample data, and ecosystem assets
COPY config/model.json ./config/model.json
COPY examples/ ./examples/
COPY prototype/ ./prototype/
COPY ecosystem/ ./ecosystem/
COPY evidence/benchmark/ ./evidence/benchmark/
COPY tools/serve_mcp.py ./tools/serve_mcp.py

RUN mkdir -p /app/.local

EXPOSE 8770

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD /opt/lunheng-venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8770/api/health', timeout=3)" || exit 1

CMD ["/opt/lunheng-venv/bin/python", "-B", "-X", "utf8", "-m", "prototype.server", "--host", "0.0.0.0", "--port", "8770", "--engine", "openjiuwen-workflow"]
