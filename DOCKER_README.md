# Docker Guide — Drowsiness Detection System

This guide explains how to build and run the drowsiness detection system in Docker on **macOS** and **Linux**.

---

## ⚠️ Critical macOS Limitation — Read This First

**Docker Desktop for Mac cannot pass USB webcam devices into containers.** This is a fundamental limitation of how Docker works on macOS: it runs Linux containers inside a lightweight VM (LinuxKit), and the hypervisor layer does not expose USB devices (including webcams) to that VM.

This means the script's `cv2.VideoCapture(0)` call will fail to find a camera inside a Docker container on macOS.

### Your Options on macOS

| Option | Webcam | Audio | GUI | Effort |
|--------|--------|-------|-----|--------|
| **A) Run natively** (recommended) | ✅ | ✅ | ✅ | Low |
| **B) Linux VM (UTM / Multipass)** | ✅ | ✅ | ✅ | Medium |
| **C) Docker on macOS (display only)** | ❌ | ⚠️ | ⚠️ | Medium |

**Option A is strongly recommended for day-to-day use.** Docker is most useful for deployment to a Linux server or for CI testing without a camera.

---

## Option A — Run Natively on macOS (Recommended)

This is the fastest, most reliable way to run the project on your Mac.

### Prerequisites

- Python 3.10 installed (`python3 --version`)
- pip up to date (`pip3 install --upgrade pip`)

### Steps

```bash
# 1. Navigate to the project folder
cd ~/Desktop/drawness\ project

# 2. Create a virtual environment (optional but recommended)
python3 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the detector
python3 drowsiness_detection_1.py
```

That's it — your Mac webcam, speakers, and display all work natively.

---

## Option B — Linux VM with Docker (Full Support)

Using a Linux virtual machine gives you a real Linux environment where Docker device passthrough works properly.

### Using UTM (free, Apple Silicon + Intel)

1. Download [UTM](https://mac.getutm.app/) and create an Ubuntu 22.04 VM.
2. In the VM settings, enable **USB sharing** and pass through your webcam.
3. Inside the VM, install Docker: `curl -fsSL https://get.docker.com | sh`
4. Transfer the project files to the VM.
5. Follow the **Linux instructions** below.

### Using Multipass (lightweight Ubuntu VM)

```bash
# Install Multipass
brew install multipass

# Launch an Ubuntu VM
multipass launch --name drowsiness --cpus 2 --memory 2G --disk 10G

# Transfer project files
multipass transfer -r ~/Desktop/drawness\ project drowsiness:/home/ubuntu/

# Shell into the VM
multipass shell drowsiness

# Then follow Linux Docker steps below
```

---

## Option C — Docker on macOS (No Webcam — Testing Only)

You can run the container on macOS for testing the display pipeline, but the webcam will not work. This can be useful for checking that dependencies install correctly.

### Prerequisites

- [Docker Desktop for Mac](https://www.docker.com/products/docker-desktop/)
- [XQuartz](https://www.xquartz.org/) — macOS X11 server for the GUI window

### Install and configure XQuartz

```bash
brew install --cask xquartz
# Log out and back in after installing XQuartz
```

Open XQuartz, go to **Preferences → Security**, and check:
- ✅ Allow connections from network clients

### Build the image

```bash
cd ~/Desktop/drawness\ project
docker build -t drowsiness-detection .
```

### Run (display only, no webcam)

```bash
# Allow X connections from localhost
xhost +localhost

# Get your local IP (XQuartz needs this on macOS)
export DISPLAY=host.docker.internal:0

# Run — note: webcam will fail, but you can test audio/display
docker run --rm -it \
  -e DISPLAY=host.docker.internal:0 \
  -v /tmp/.X11-unix:/tmp/.X11-unix \
  -v "$(pwd)/data:/app/data" \
  drowsiness-detection
```

The script will start but `cv2.VideoCapture(0)` will fail or hang because there is no webcam available. You can modify `CAMERA_INDEX` in the script to test other parts of the pipeline.

---

## Linux — Full Docker Support ✅

On Linux, Docker can pass through webcam devices, audio, and X11 displays natively.

### Prerequisites

```bash
# Install Docker
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # add yourself to the docker group
newgrp docker                   # apply group change without logout

# Install Docker Compose plugin
sudo apt-get install -y docker-compose-plugin
```

### Quick Start (docker compose)

```bash
cd ~/drawness\ project   # or wherever you put the project

# Allow the container to use your display
xhost +local:docker

# Build and run
docker compose up --build
```

Logs and reports are saved to `./data/` on your host machine.

To stop: press `q` in the OpenCV window, or `Ctrl+C` in the terminal.

### Manual docker run (without Compose)

```bash
# Allow display access
xhost +local:docker

docker run --rm -it \
  --device /dev/video0:/dev/video0 \
  --device /dev/snd:/dev/snd \
  -e DISPLAY=$DISPLAY \
  -v /tmp/.X11-unix:/tmp/.X11-unix:rw \
  -v "$(pwd)/data:/app/data" \
  -v "$XDG_RUNTIME_DIR/pulse/native:/run/user/1000/pulse/native" \
  --group-add video \
  --group-add audio \
  drowsiness-detection
```

### Finding your webcam device

```bash
ls /dev/video*
# Typical output: /dev/video0  /dev/video2

# Check which device is the real camera (not metadata):
v4l2-ctl --list-devices
```

If your webcam is at `/dev/video2` instead of `/dev/video0`, edit `docker-compose.yml`:
```yaml
devices:
  - /dev/video2:/dev/video0   # maps host video2 → container video0
```

### Audio on Linux

The Compose file tries PulseAudio via socket first (`XDG_RUNTIME_DIR/pulse/native`). If audio doesn't work, try:

```bash
# Force ALSA
SDL_AUDIODRIVER=alsa docker compose up

# Disable audio entirely (no alerts, everything else works)
SDL_AUDIODRIVER=dummy docker compose up
```

---

## Building the Image

```bash
cd ~/Desktop/drawness\ project    # macOS path
# or
cd ~/drawness\ project             # Linux VM path

docker build -t drowsiness-detection .
```

Build time: ~3–5 minutes (first time, mostly downloading MediaPipe).  
Subsequent builds are fast due to Docker layer caching.

Check image size after build:
```bash
docker images drowsiness-detection
```

---

## Environment Variables

You can override these at runtime with `-e VAR=value` or in `docker-compose.yml`:

| Variable | Default | Description |
|----------|---------|-------------|
| `DISPLAY` | `:0` | X11 display for GUI window |
| `SDL_AUDIODRIVER` | `alsa` | Audio backend: `alsa`, `pulseaudio`, `dummy` |
| `SDL_VIDEODRIVER` | `x11` | Video backend for Pygame |
| `PYTHONUNBUFFERED` | `1` | Real-time log output |

---

## Data Persistence

All session data is written to `/app/data/` inside the container, which is mounted to `./data/` on the host:

```
drawness project/
└── data/
    ├── logs.csv           ← Session event log (appended each run)
    ├── session_report.pdf ← PDF report generated at session end
    └── ear_graph.png      ← EAR trend graph
```

Data persists between container restarts because it's a bind mount, not a container layer.

---

## Troubleshooting

### "Cannot connect to X server"
```bash
xhost +local:docker   # Linux
# or
xhost +localhost       # macOS with XQuartz
```
Make sure `DISPLAY` is set correctly: `echo $DISPLAY`

### "No such file or directory: /dev/video0"
Your webcam may be at a different path. Run `ls /dev/video*` and update the `devices:` section in `docker-compose.yml`.

### "ALSA: Couldn't open audio device"
Try switching the audio driver:
```bash
SDL_AUDIODRIVER=pulseaudio docker compose up
# or disable audio:
SDL_AUDIODRIVER=dummy docker compose up
```

### MediaPipe install fails during build
MediaPipe has strict Python version requirements. The Dockerfile uses Python 3.10 to match the `.pyc` file found in the project (`cpython-310`). Do not change the base image to Python 3.11+ without testing.

### Container exits immediately
Run interactively to see the error:
```bash
docker run --rm -it drowsiness-detection bash
python3 drowsiness_detection_1.py
```

---

## Summary

| Platform | Recommended Approach |
|----------|----------------------|
| macOS (development) | Run natively with `python3 drowsiness_detection_1.py` |
| macOS (containerized) | Use a Linux VM (UTM or Multipass) + Docker |
| Linux (desktop/server) | `docker compose up --build` — full support |
| CI/testing (no camera) | Docker with `SDL_AUDIODRIVER=dummy`, mock camera input |
