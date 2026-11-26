# Isolated pilot environment: text-to-cad's `cad` toolkit (build123d, OpenCascade 8). Run containers with --network none.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libxrender1 libxext6 libx11-6 libgomp1 libfontconfig1 libexpat1 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 cad && mkdir -p /home/cad/work && chown -R cad:cad /home/cad
ENV DO_NOT_TRACK=1 CAD_TELEMETRY=off PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir "cad[build123d]==0.11.17" "bd_warehouse==0.4.0"
USER cad
WORKDIR /home/cad/work
# build the server's worker environments now, while there is network, so that runs work offline
RUN printf '%s\n' '# /// script' '# dependencies = ["bd_warehouse==0.4.0"]' '# ///' 'import build123d as bd' 'import bd_warehouse.gear' 'from cad import model' '@model' 'def prime():' '    return bd.Box(1, 2, 3)' 'if __name__ == "__main__":' '    prime()' > prime.py \
 && cad update auto off && cad server start && cad run prime.py && cad server stop
