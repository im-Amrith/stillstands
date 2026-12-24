# Only for measuring. Render uses its own Python build, not this file.
FROM python:3.12.6-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY data/law.db data/law.db.sha256 data/dpdp_rules.yaml data/dpdp_commencement.json data/
COPY data/sample_pdfs data/sample_pdfs
COPY samples samples
COPY static static
COPY scripts/fetch_db.py scripts/
COPY stillstands stillstands
CMD ["uvicorn", "stillstands.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
