# Drawness Project — Comprehensive Summary
**Driver Drowsiness Detection System**
*Generated: April 16, 2026*

---

## 1. Project Purpose & Overview

The Drawness project is a real-time **driver drowsiness detection system** designed to reduce the risk of accidents caused by fatigue. Using a standard webcam, the system continuously monitors a driver's facial behavior — eye closure, yawning, blink rate, and head posture — and escalates alerts when drowsiness is detected.

The system is built around **MediaPipe** facial landmark detection and **OpenCV** video processing. It runs on a **Raspberry Pi 4 Model B** and uses a **Konftel Cam10 Business Webcam** for live video capture. It includes a personal calibration phase so it adapts to individual eye characteristics, triggers hardware alerts via an **Arduino Mega 2560** (driving an **active buzzer** and a **SIM7020E NB-IoT module** for SMS alerts), generates **PDF session reports**, and logs every frame to a **CSV file** for post-session analysis. A **3.5-inch RPi LCD Touchscreen** displays the live detection HUD, and a **Voltage Level Shifter** safely bridges the 5V Arduino and 3.3V RPi GPIO.

It runs natively on Raspberry Pi OS (Linux), and also ships with full **Docker** support for Linux deployment.

---

## 2. Full File & Folder Structure

```
drawness project/
├── drowsiness_detection_1.py               ← Main application (1,059 lines)
├── requirements.txt                        ← Python dependencies
├── Dockerfile                              ← Docker build config (Linux)
├── docker-compose.yml                      ← Docker orchestration
├── .dockerignore                           ← Docker ignore rules
├── DOCKER_README.md                        ← Docker usage guide (304 lines)
├── 121908__1jmorrisoncafe291__office_fire_alarm.wav  ← Alarm audio (CC0)
├── DRAWNESS_PROJECT_SUMMARY.md             ← This document
├── data/
│   ├── logs.csv                            ← Session event log (1,739 rows)
│   ├── session_report.pdf                  ← Auto-generated PDF report
│   └── ear_graph.png                       ← EAR trend graph (embedded in PDF)
└── __pycache__/
    └── drowsiness_detection_1.cpython-310.pyc
```

---

## 3. How the System Works — Technical Overview

### Startup Flow

1. Camera opens and begins capturing at 640×480 @ 30 FPS
2. **10-second calibration phase**: collects EAR samples from the driver to establish a personal baseline
3. Real-time detection loop begins
4. On quit (`Q` key), a PDF session report is generated and saved

### Detection Pipeline (per frame)

```
Webcam Frame
  → Night Mode Check (CLAHE enhancement if brightness < 80)
  → MediaPipe FaceMesh (468 landmarks, refine_landmarks=True)
  → EAR Calculation   (eye closure)
  → MAR Calculation   (yawn detection)
  → Blink Rate Update (sliding 60s window)
  → Head Pose Calc    (pitch & roll angles)
  → Drowsiness State  (boolean: EAR < threshold for 15+ frames)
  → Confidence Level  (NORMAL / LOW / MEDIUM / HIGH)
  → Escalation Update (level 0→1→2→3 based on time drowsy)
  → GUI Render        (HUD + EAR graph overlay)
  → Logger            (append row to logs.csv)
  → Hardware Alert    (Arduino Mega 2560 serial if escalation ≥ 2 → buzzer + SIM7020E SMS)
```

---

## 4. Detection Algorithms

### Eye Aspect Ratio (EAR) — Primary Drowsiness Indicator

Measures the ratio of eye height to eye width using 6 MediaPipe landmarks per eye:

```
EAR = (||p2 - p6|| + ||p3 - p5||) / (2 × ||p1 - p4||)
```

- Open eye: EAR ≈ 0.30–0.40
- Closed eye: EAR ≈ 0.10
- Threshold (default): **0.25** (personalized via calibration − 0.08 from baseline)
- Trigger: 15 consecutive frames below threshold → drowsy state

### Mouth Aspect Ratio (MAR) — Yawn Detection

Same geometric approach applied to mouth landmarks:

```
MAR = (||p3 - p9|| + ||p4 - p8||) / (2 × ||p1 - p7||)
```

- Threshold: **0.6**
- Trigger: 20 consecutive frames above threshold → yawn confirmed

### Blink Rate Monitoring

- Tracks eye-close → eye-open transitions over a **60-second sliding window**
- High blink rate alert threshold: **25 blinks/min**
- Abnormally high or low rates indicate fatigue

### Head Pose Estimation

Uses facial landmark geometry (chin, nose tip, eye midpoints):

```
pitch = arctan2(chin_y − nose_y, chin_x − nose_x)   → head nod / droop
roll  = arctan2(right_eye_y − left_eye_y, right_eye_x − left_eye_x)  → tilt
```

- Pitch threshold: **20°**
- Roll threshold: **15°**

### Confidence Level Scoring

```
HIGH   → drowsy AND (yawning OR high blink rate OR head alert)
MEDIUM → drowsy only
LOW    → not drowsy, but yawning / high blink rate / head alert present
NORMAL → no indicators
```

---

## 5. Alert System

### 3-Level Escalation

| Level | Trigger | Response |
|-------|---------|----------|
| 1 — Warning   | Drowsy state detected (0–5 sec)  | Visual HUD banner |
| 2 — Alarm     | Drowsy for ≥ 5 seconds           | Audio alarm + Arduino signal "1" |
| 3 — Critical  | Drowsy for ≥ 10 seconds          | CRITICAL banner + continuous alarm + Arduino |

Alert resets when driver wakes up (EAR rises above threshold). Arduino receives "0" to cancel.

### Audio
- **File:** `121908__1jmorrisoncafe291__office_fire_alarm.wav` (Freesound, Creative Commons 0)
- Loaded via **pygame.mixer**, loops continuously during Level 2+

### Visual
- Real-time HUD panel displaying: EAR, MAR, blink rate, pitch, roll, state, confidence, escalation level
- Live 300-frame EAR graph overlay (220×80px window)
- Night mode indicator when CLAHE is active

### Keyboard Controls
- `Q` → Quit (triggers PDF report generation)
- `D` → Toggle detection on/off
- `A` → Toggle alarm on/off

---

## 6. Calibration System

At startup, the `Calibrator` class runs for **10 seconds**, collecting EAR samples from the live camera feed. It computes the mean baseline EAR for that specific driver.

```
threshold = mean_baseline_EAR − 0.08
```

This ensures the system adapts to individual facial geometry (e.g., people with naturally smaller eye openings won't get false alerts).

---

## 7. Hardware Integration

### Component List

| Component | Role |
|-----------|------|
| **Raspberry Pi 4 Model B** | Main processing unit — runs the Python drowsiness detection system |
| **Arduino Mega 2560** | Microcontroller — drives the active buzzer and relays NB-IoT commands |
| **Konftel Cam10 Business Webcam** | USB webcam — captures driver face at 640×480 @ 30 FPS |
| **3.5-inch RPi LCD Touchscreen** | Displays the real-time HUD and detection overlay |
| **SIM7020E NB-IoT Module** | Sends SMS emergency alerts via NB-IoT network |
| **Active Buzzer** | Audible alert hardware triggered at escalation level 2+ |
| **Voltage Level Shifter** | Bridges 5V Arduino Mega logic to 3.3V Raspberry Pi 4B GPIO safely |

### Communication Architecture

The Raspberry Pi 4B is the central hub. It runs the detection software and communicates with the Arduino Mega 2560 over USB serial (`/dev/ttyUSB0`, 9600 baud). The Arduino Mega in turn drives the **active buzzer** directly and controls the **SIM7020E NB-IoT module** via SoftwareSerial (pins 10/11). A **Voltage Level Shifter** is placed between the Arduino Mega's 5V logic and the Raspberry Pi's 3.3V GPIO lines to prevent damage.

The **Konftel Cam10 Business Webcam** is connected via USB directly to the Raspberry Pi 4B. The **3.5-inch RPi LCD Touchscreen** connects via the GPIO header and displays the live OpenCV GUI.

### Serial Protocol (RPi → Arduino Mega)

- **Port:** `/dev/ttyUSB0`
- **Baud rate:** 9600
- **Commands:**
  - Send `"1"` → activate buzzer + trigger SIM7020E SMS alert
  - Send `"0"` → deactivate buzzer / clear alert
- Graceful fallback: if the serial port is unavailable, hardware alerts are silently skipped (system continues running in software-only mode)

---

## 8. Data Logging & Reporting

### CSV Logging (`data/logs.csv`)

Every frame is appended to `logs.csv` with the following columns:

| Column | Description |
|--------|-------------|
| `timestamp` | ISO datetime with millisecond precision |
| `state` | NORMAL or DROWSY |
| `confidence` | NORMAL / LOW / MEDIUM / HIGH |
| `ear` | Eye Aspect Ratio value |
| `mar` | Mouth Aspect Ratio value |
| `yawn` | Boolean — yawn detected |
| `blink_rate` | Blinks per minute (60s window) |
| `pitch` | Head pitch angle (degrees) |
| `roll` | Head roll angle (degrees) |
| `head_alert` | Boolean — abnormal head pose |
| `escalation` | Alert level (0–3) |
| `alert_triggered` | Boolean — alert fired this frame |

Current log file contains **1,739 rows** from a ~75-second test session on 2026-04-04.

### PDF Session Report (`data/session_report.pdf`)

Auto-generated on quit via **ReportLab**. Contains:

- Session summary table: duration, total frames, drowsy %, alert count, yawn count, avg EAR, avg blink rate, baseline EAR, threshold used
- **EAR trend graph** (Matplotlib): EAR over time with threshold and baseline reference lines
- **Drowsiness assessment** (color-coded):
  - 🟢 Green: < 5% drowsy frames — minimal signs
  - 🟡 Yellow: 5–20% — moderate, take a break
  - 🔴 Red: > 20% — significant, dangerous

---

## 9. Dependencies & Tech Stack

| Library | Version | Purpose |
|---------|---------|---------|
| `opencv-python` | 4.10.0.84 | Camera capture, image processing, GUI display |
| `mediapipe` | 0.10.14 | Face mesh landmark detection (468 points) |
| `numpy` | 1.26.4 | Geometric calculations (EAR, MAR, head pose) |
| `pygame` | 2.6.1 | Audio alarm playback |
| `pyserial` | 3.5 | Arduino serial communication |
| `reportlab` | 4.2.5 | PDF session report generation |
| `matplotlib` | 3.9.4 | EAR trend graph rendering |

All optional packages (`pygame`, `pyserial`, `reportlab`, `matplotlib`) degrade gracefully — the system continues functioning without them.

---

## 10. Docker Setup

### Architecture

- **Base image:** `python:3.10-slim`
- **System dependencies:** `libgl1`, `libsm6`, `libx11`, `libasound2`, `libusb-1.0-0`, fonts, `gcc`
- **Volume mounts:**
  - `./data → /app/data` (log & report persistence)
  - `/tmp/.X11-unix` (X11 display socket for GUI)
  - PulseAudio socket (optional, for sound)
- **Device passthrough:** `/dev/video0` (webcam), `/dev/snd` (audio)
- **Resource limits:** 2.0 CPUs, 1 GB RAM
- **Groups:** `video`, `audio` (for device access)

### Platform Notes

> **macOS Limitation:** Docker Desktop for Mac cannot pass USB webcam devices into containers.

| Platform | Recommended Approach |
|----------|---------------------|
| **macOS** | Run natively with virtualenv |
| **Linux** | Full Docker support — `docker compose up --build` |
| **Windows** | Native Python or WSL2 + Docker |

### Quick Start (Linux)
```bash
xhost +local:docker
docker compose up --build
```

### Quick Start (macOS — recommended)
```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python3 drowsiness_detection_1.py
```

---

## 11. Recent Session Data

**Session date:** 2026-04-04, 20:22:35 → 20:23:50 (~75 seconds)
**Total frames logged:** 1,739

**Key observations:**
- No drowsiness events recorded — all frames marked `NORMAL`
- Head alert was `True` throughout the session, likely due to camera angle (roll angles of ~170–180° suggest the camera or face was nearly inverted relative to expected orientation)
- EAR values were stable around **0.24–0.35**, well above the 0.25 threshold
- Blink rate ramped from 0 → 9 blinks/min over the session duration
- No yawn events (MAR mostly below 0.6)
- No alerts triggered

This appears to be a **calibration or testing session** — no actual drowsiness was simulated.

---

## 12. Code Architecture — Class Summary

| Class | Role |
|-------|------|
| `FaceDetector` | Wraps MediaPipe FaceMesh; extracts 468 landmarks per frame |
| `DrowsinessDetector` | Core logic: EAR/MAR/blink/head pose calculations + state tracking |
| `Calibrator` | 10-second baseline EAR collection at startup |
| `Camera` | Video capture with night mode (CLAHE in LAB color space) |
| `HardwareInterface` | Arduino serial alerts (send "1"/"0") |
| `Logger` | Frame-by-frame CSV appending |
| `GUI` | OpenCV HUD rendering + EAR graph overlay |
| Sound system | Pygame audio loading + looping playback |
| `generate_report()` | ReportLab PDF + Matplotlib EAR graph on session end |

---

## 13. Current State — What's Complete vs. What Could Be Improved

### ✅ Complete & Working
- Full drowsiness detection pipeline (EAR, MAR, blink rate, head pose)
- Personal calibration system
- 3-level alert escalation (visual, audio, hardware)
- Night mode / low-light adaptation
- Glasses support (`refine_landmarks=True`, lowered confidence thresholds)
- Arduino Mega 2560 hardware integration (active buzzer + SIM7020E NB-IoT via level shifter)
- Frame-by-frame CSV logging
- PDF session report with graph
- Docker containerization for Linux
- Graceful degradation for all optional dependencies
- Keyboard control system (Q/D/A)

### ⚠️ Potential Improvements
- **macOS Docker**: Webcam passthrough is unsupported — a native macOS Docker workaround (e.g., using a virtual camera) would improve portability
- **Head pose calibration**: The roll angle anomaly (~170°) in the test session suggests the head pose thresholds or coordinate frame may need adjustment for certain camera mounting positions
- **Windows COM port auto-detection**: Arduino port is hardcoded; could auto-scan available COM ports
- **Multi-driver profiles**: Calibration baselines are per-session only; saving/loading profiles would improve repeat-use experience
- **REST API or dashboard**: The CSV log is rich but no real-time web dashboard exists for remote monitoring
- **Unit tests**: No test suite found in the project
- **Configuration file**: All constants are hardcoded in the Python file; a `config.yaml` or `.env` would make tuning easier without code changes
- **GUI improvements**: Currently pure OpenCV; a tkinter or PyQt UI could offer settings adjustment at runtime

---

*This document was auto-generated from a full codebase analysis of the Drawness project.*
