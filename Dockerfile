# ============================================================
# Drowsiness Detection System — Dockerfile
# Base: Python 3.10 on Debian Slim
# ============================================================
# NOTE FOR macOS USERS:
#   Docker Desktop for Mac cannot pass USB webcam devices into
#   containers. See DOCKER_README.md for options and workarounds.
# ============================================================

FROM python:3.10-slim

# ── System metadata ─────────────────────────────────────────
LABEL maintainer="Ali"
LABEL description="Real-time driver drowsiness detection using OpenCV + MediaPipe"

# ── Prevent interactive apt prompts ─────────────────────────
ENV DEBIAN_FRONTEND=noninteractive

# ── Install system-level dependencies ───────────────────────
# libgl1, libglib2.0-0          → OpenCV runtime (libGL.so, libgthread)
# libsm6 libxext6 libxrender1   → X11 support for cv2.imshow
# libx11-6 libxcb1              → Low-level X display
# libasound2 libasound2-dev     → ALSA audio for Pygame
# libpulse0                     → PulseAudio client (fallback)
# portaudio19-dev               → PortAudio (used by some audio libs)
# libgl1-mesa-glx               → Mesa OpenGL (fallback for headless)
# v4l-utils                     → Video4Linux utilities (webcam on Linux)
# libusb-1.0-0                  → USB device support
# fonts-dejavu-core             → Font support for Matplotlib/ReportLab
# gcc                           → C compiler (needed for some pip builds)
RUN apt-get update && apt-get install -y --no-install-recommends \
    # OpenCV display / X11
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libx11-6 \
    libxcb1 \
    libxkbcommon0 \
    # Audio (ALSA + PulseAudio)
    libasound2 \
    libasound2-dev \
    libpulse0 \
    portaudio19-dev \
    # Webcam / USB
    v4l-utils \
    libusb-1.0-0 \
    # Font / rendering
    fonts-dejavu-core \
    # Build tools
    gcc \
    && rm -rf /var/lib/apt/lists/*

# ── Set working directory ────────────────────────────────────
WORKDIR /app

# ── Copy and install Python dependencies ────────────────────
COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Copy application source ──────────────────────────────────
COPY drowsiness_detection_1.py .
COPY *.wav ./

# Copy assets folder if it exists (empty is fine)
COPY assets/ ./assets/

# ── Create the data output directory ────────────────────────
RUN mkdir -p /app/data

# ── Environment configuration ───────────────────────────────
# DISPLAY is set at runtime via docker-compose or -e flag
# SDL_AUDIODRIVER: try 'alsa', 'pulseaudio', or 'dummy' (no audio)
ENV PYTHONUNBUFFERED=1
ENV SDL_AUDIODRIVER=alsa
ENV SDL_VIDEODRIVER=x11

# ── Default run command ──────────────────────────────────────
CMD ["python3", "drowsiness_detection_1.py"]
