# The renderer: the worker image (same Python, FFmpeg and shared modules) plus the pinned Blender. Build context: repo root.
ARG BASE=ghcr.io/solcredio-admin/fphouse-worker:latest
FROM ${BASE}
USER root
# libraries Blender loads at start, even in the background and without a screen
RUN apt-get update && apt-get install -y --no-install-recommends curl xz-utils procps libegl1 libgl1 libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 \
      libxkbcommon0 libsm6 libice6 libgomp1 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL -o /tmp/blender.tar.xz https://download.blender.org/release/Blender5.3/blender-5.3.1-linux-x64.tar.xz \
 && echo "32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe  /tmp/blender.tar.xz" | sha256sum -c - \
 && mkdir /opt/blender && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 && rm /tmp/blender.tar.xz
WORKDIR /fphouse
COPY backend/worker/*.py backend/worker/
COPY styles styles
COPY schemas schemas
COPY sfx sfx
COPY fonts fonts
COPY worker/mac worker/mac
ENV BLENDER=/opt/blender/blender PYTHONDONTWRITEBYTECODE=1
USER fphouse
CMD ["python", "worker/mac/render_worker.py"]
