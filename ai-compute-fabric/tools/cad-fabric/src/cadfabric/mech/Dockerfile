# Sandbox for mechanical mode: model-written code runs only in containers of this image, started with --network none.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libxrender1 libxext6 libx11-6 libgomp1 libfontconfig1 libexpat1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "build123d==0.13.0" "bd_warehouse==0.4.0"
RUN useradd -m -u 1000 cad && mkdir -p /home/cad/work && chown -R cad:cad /home/cad
USER cad
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /home/cad/work
