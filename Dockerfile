FROM python:3.13.1-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY tests/ ./tests/
COPY data/ ./data/
COPY README.md SUBMISSION.md Makefile ./

RUN pip install --no-cache-dir --no-deps -e .

CMD ["sh", "-c", "pytest && python -m bond_engine.cli --input data/sample_portfolio.json --benchmark 10000"]
