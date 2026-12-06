# Isolated sandbox for Architectural & BIM mode (`cadfabric-arch`), started with --network none.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libxrender1 libxext6 libx11-6 libgomp1 libfontconfig1 libexpat1 \
    fonts-dejavu-core fonts-noto-core && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir \
    "ifcopenshell>=0.8.0" "ifctester>=0.8.0" "shapely>=2.0" "ortools>=9.10" \
    "ezdxf>=1.3" "build123d>=0.13.0" "openpyxl>=3.1" "reportlab>=4.0" \
    "pillow>=10.0" "pygltflib>=1.16"
RUN useradd -m -u 1000 cad && mkdir -p /home/cad/work && chown -R cad:cad /home/cad
USER cad
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /home/cad/work

