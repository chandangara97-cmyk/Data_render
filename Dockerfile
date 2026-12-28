FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# CPU build of PyTorch keeps the image much smaller
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Fetch the models now; if this fails they are fetched on the first scan
RUN mineru-kit models download --tier standard || echo "models will download on first scan"
COPY portal_server.py mineru_scan.py hr_reader.py placer.py rules.json synonyms.json hr_data.html index.html asi_live.html localdb.py db_rules.json vikesh.css ./
COPY vendor ./vendor
# Give APP_PASSWORD when starting the container; the server will not start without it
ENV PYTHONUNBUFFERED=1 MINERU_TIER=standard HOST=0.0.0.0
CMD ["python", "portal_server.py"]
