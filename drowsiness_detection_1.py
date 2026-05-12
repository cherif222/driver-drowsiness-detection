# =============================================================================
#  DRIVER DROWSINESS DETECTION SYSTEM — FULL VERSION
#  Features:
#    - EAR eye closure detection
#    - MAR yawn detection
#    - Blink rate monitoring
#    - Confidence levels (NORMAL / LOW / MEDIUM / HIGH)
#    - Head pose detection (drowsy head droop)
#    - Startup calibration (personal EAR baseline per driver)
#    - Alert escalation (visual → sound → hardware)
#    - Live EAR graph in GUI
#    - Night mode (auto brightness adaptation)
#    - Session PDF report on quit
#    - CSV logging
#    - Arduino Mega 2560 hardware alert (active buzzer)
#    - Telegram Bot emergency alert (via WiFi)
#
#  Install:
#      pip install opencv-python mediapipe numpy pygame pyserial reportlab matplotlib requests
#
#  Run:
#      python3 drowsiness_detection.py
#
#  Keys:
#      Q — quit + generate PDF report
#      D — toggle detection on/off
#      A — toggle alarm on/off
# =============================================================================

import cv2
import mediapipe as mp
import numpy as np
import csv
import os
import sys
import time
from datetime import datetime
from collections import deque

# Base directory — always relative to this script, regardless of CWD
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    import pygame
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False
    print("[Sound] pygame not installed. Run: pip install pygame")

try:
    import serial
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib import colors as rl_colors
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False
    print("[Report] reportlab not installed. Run: pip install reportlab")

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False
    print("[Graph] matplotlib not installed. Run: pip install matplotlib")

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    print("[Telegram] requests not installed. Run: pip install requests")


# =============================================================================
#  CONFIGURATION
# =============================================================================

CAMERA_INDEX     = 0
CAMERA_WIDTH     = 640
CAMERA_HEIGHT    = 480
CAMERA_FPS       = 30

# EAR
EAR_THRESHOLD    = 0.25
FRAME_THRESHOLD  = 8    # frames eyes must be closed to enter DROWSY (~0.27s at 30fps)
EAR_EXIT_FRAMES  = 6    # frames eyes must be OPEN before resetting DROWSY (prevents timer resets)

# MAR yawn
MAR_THRESHOLD        = 0.6
YAWN_FRAME_THRESHOLD = 20

# Blink rate
BLINK_RATE_WINDOW = 60
HIGH_BLINK_RATE   = 25

# Head pose
HEAD_PITCH_THRESHOLD = 20
HEAD_ROLL_THRESHOLD  = 15

# Calibration
CALIBRATION_SECONDS  = 10
CALIBRATION_MARGIN   = 0.08

# Alert escalation (seconds of drowsiness before each level)
ESCALATION_LEVEL_2   = 2    # alarm fires after 2 seconds of sustained drowsiness
ESCALATION_LEVEL_3   = 5    # critical alert after 5 seconds

# Hardware — Arduino Mega 2560 (shows up as /dev/ttyUSB0 on Linux/Raspberry Pi 4B)
# Arduino Mega handles BOTH the active buzzer (pin 8) and SIM7020E NB-IoT (Serial1: TX1=18, RX1=19)
# A Voltage Level Shifter is used between the 5V Arduino Mega and the 3.3V SIM7020E UART lines
#
# Command protocol (RPi → Arduino via USB serial):
#   "DROWSY\n"  → activate buzzer + send SMS once
#   "NORMAL\n"  → stop buzzer + reset SMS flag
ARDUINO_PORT     = "/dev/ttyUSB0"
ARDUINO_BAUD     = 115200
HARDWARE_ENABLED = True

# Telegram Bot Alert — sends a message via Telegram Bot API over WiFi (Raspberry Pi)
TELEGRAM_ENABLED  = True
TELEGRAM_BOT_TOKEN = "8670449390:AAGzjmVr4EBZM-8KYHoSmliMtr5ckmUSYmE"
TELEGRAM_CHAT_ID   = "2037340077"

# Sound — looks for alarm.wav in an "assets" folder next to this script
ALARM_SOUND_PATH = os.path.join(BASE_DIR, "121908__1jmorrisoncafe291__office_fire_alarm.wav")
SOUND_ENABLED    = True

# Logging
LOG_PATH         = os.path.join(BASE_DIR, "data", "logs.csv")
LOGGING_ENABLED  = True

# Report
REPORT_PATH      = os.path.join(BASE_DIR, "data", "session_report.pdf")
GRAPH_PATH       = os.path.join(BASE_DIR, "data", "ear_graph.png")

# Display
WINDOW_TITLE     = "Driver Drowsiness Detection System"
SHOW_EAR         = True
SHOW_COUNTER     = True
SHOW_LANDMARKS   = True
GRAPH_HISTORY    = 300


# =============================================================================
#  LANDMARK INDICES
# =============================================================================

LEFT_EYE  = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33,  160, 158, 133, 153, 144]
MOUTH     = [61,  291, 39,  181, 0,   17, 269, 405]
NOSE_TIP  = 1
CHIN      = 152
LEFT_EYE_L  = 263
RIGHT_EYE_R = 33
LEFT_MOUTH  = 61
RIGHT_MOUTH = 291


# =============================================================================
#  COLORS (BGR)
# =============================================================================

COLOR_GREEN  = (0,   210,  80)
COLOR_YELLOW = (0,   200, 255)
COLOR_ORANGE = (0,   140, 255)
COLOR_RED    = (0,     0, 220)
COLOR_WHITE  = (255, 255, 255)
COLOR_GRAY   = (160, 160, 160)
COLOR_DARK   = (20,   20,  20)


# =============================================================================
#  FACE DETECTOR
# =============================================================================

class FaceDetector:
    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh
        # refine_landmarks=True enables the iris/eye-contour sub-model which
        # greatly improves accuracy for glasses wearers.
        # Confidence thresholds are lowered slightly so that partially-occluded
        # eyes (behind thick frames) are still detected reliably.
        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.4,
            min_tracking_confidence=0.4
        )

    def process_frame(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.face_mesh.process(rgb)
        if not results.multi_face_landmarks:
            return None
        return results.multi_face_landmarks[0].landmark

    def _extract(self, landmarks, indices, frame_shape):
        h, w = frame_shape[:2]
        return [(int(landmarks[i].x * w), int(landmarks[i].y * h))
                for i in indices]

    def get_eye_landmarks(self, landmarks, frame_shape):
        return {
            "left":  self._extract(landmarks, LEFT_EYE,  frame_shape),
            "right": self._extract(landmarks, RIGHT_EYE, frame_shape)
        }

    def get_mouth_landmarks(self, landmarks, frame_shape):
        return self._extract(landmarks, MOUTH, frame_shape)

    def get_head_pose_points(self, landmarks, frame_shape):
        h, w = frame_shape[:2]
        def pt(i):
            return (int(landmarks[i].x * w), int(landmarks[i].y * h))
        return {
            "nose":        pt(NOSE_TIP),
            "chin":        pt(CHIN),
            "left_eye":    pt(LEFT_EYE_L),
            "right_eye":   pt(RIGHT_EYE_R),
            "left_mouth":  pt(LEFT_MOUTH),
            "right_mouth": pt(RIGHT_MOUTH)
        }

    def draw_landmarks(self, frame, eye_coords, mouth_coords=None):
        for pt in eye_coords["left"] + eye_coords["right"]:
            cv2.circle(frame, pt, 2, (0, 255, 0), -1)
        if mouth_coords:
            for pt in mouth_coords:
                cv2.circle(frame, pt, 2, (0, 255, 255), -1)
        return frame


# =============================================================================
#  DROWSINESS DETECTOR
# =============================================================================

class DrowsinessDetector:
    def __init__(self):
        self.ear_threshold  = EAR_THRESHOLD
        self.ear_counter    = 0
        self.ear_open_counter = 0   # counts consecutive open-eye frames before exiting DROWSY
        self.drowsy         = False
        self.eye_was_closed = False
        self.blink_times    = []
        self.yawn_counter   = 0
        self.yawning        = False
        self.drowsy_since   = None
        self.escalation     = 0

    def set_threshold(self, baseline_ear):
        self.ear_threshold = max(0.15, baseline_ear - CALIBRATION_MARGIN)
        print(f"[Calibration] Personal EAR threshold set to {self.ear_threshold:.3f}")

    def _dist(self, p1, p2):
        return np.linalg.norm(np.array(p1) - np.array(p2))

    def _calculate_ear(self, eye):
        A = self._dist(eye[1], eye[5])
        B = self._dist(eye[2], eye[4])
        C = self._dist(eye[0], eye[3])
        if C == 0:
            return 0.0
        return (A + B) / (2.0 * C)

    def _calculate_mar(self, mouth):
        A = self._dist(mouth[2], mouth[6])
        B = self._dist(mouth[3], mouth[7])
        C = self._dist(mouth[0], mouth[1])
        if C == 0:
            return 0.0
        return (A + B) / (2.0 * C)

    def _calculate_head_pose(self, pose_points):
        nose  = np.array(pose_points["nose"])
        chin  = np.array(pose_points["chin"])
        l_eye = np.array(pose_points["left_eye"])
        r_eye = np.array(pose_points["right_eye"])
        eye_vec  = r_eye - l_eye
        roll     = np.degrees(np.arctan2(eye_vec[1], eye_vec[0]))
        face_vec = chin - nose
        pitch    = np.degrees(np.arctan2(face_vec[0], face_vec[1]))
        return abs(pitch), abs(roll)

    def _update_blink_rate(self, eye_closed):
        now = time.time()
        if self.eye_was_closed and not eye_closed:
            self.blink_times.append(now)
        self.eye_was_closed = eye_closed
        self.blink_times = [t for t in self.blink_times
                            if now - t <= BLINK_RATE_WINDOW]
        return round((len(self.blink_times) / BLINK_RATE_WINDOW) * 60, 1)

    def _update_escalation(self):
        if not self.drowsy:
            self.drowsy_since = None
            self.escalation   = 0
            return 0
        if self.drowsy_since is None:
            self.drowsy_since = time.time()
        elapsed = time.time() - self.drowsy_since
        if elapsed >= ESCALATION_LEVEL_3:
            self.escalation = 3
        elif elapsed >= ESCALATION_LEVEL_2:
            self.escalation = 2
        else:
            self.escalation = 1
        return self.escalation

    def _confidence(self, blink_rate, yawning, head_alert):
        if self.drowsy and (yawning or blink_rate > HIGH_BLINK_RATE or head_alert):
            return "HIGH"
        elif self.drowsy:
            return "MEDIUM"
        elif yawning or blink_rate > HIGH_BLINK_RATE or head_alert:
            return "LOW"
        return "NORMAL"

    def update(self, eye_coords, mouth_coords=None, pose_points=None):
        # EAR
        avg_ear    = (self._calculate_ear(eye_coords["left"]) +
                      self._calculate_ear(eye_coords["right"])) / 2.0
        eye_closed = avg_ear < self.ear_threshold

        if eye_closed:
            self.ear_counter      += 1
            self.ear_open_counter  = 0   # reset open counter while eyes are closed
        else:
            self.ear_open_counter += 1
            self.ear_counter       = 0
            # Only exit DROWSY after eyes have been open for EAR_EXIT_FRAMES consecutive frames
            # This prevents brief eye openings from resetting the escalation timer
            if self.ear_open_counter >= EAR_EXIT_FRAMES:
                self.drowsy = False

        if self.ear_counter >= FRAME_THRESHOLD:
            self.drowsy = True

        # Blink rate
        blink_rate = self._update_blink_rate(eye_closed)

        # MAR
        avg_mar = 0.0
        if mouth_coords:
            avg_mar = self._calculate_mar(mouth_coords)
            if avg_mar > MAR_THRESHOLD:
                self.yawn_counter += 1
            else:
                self.yawn_counter = 0
                self.yawning      = False
            if self.yawn_counter >= YAWN_FRAME_THRESHOLD:
                self.yawning = True

        # Head pose
        pitch, roll = 0.0, 0.0
        head_alert  = False
        if pose_points:
            pitch, roll = self._calculate_head_pose(pose_points)
            head_alert  = (pitch > HEAD_PITCH_THRESHOLD or
                           roll  > HEAD_ROLL_THRESHOLD)

        escalation = self._update_escalation()

        return {
            "state":      "DROWSY" if self.drowsy else "NORMAL",
            "confidence": self._confidence(blink_rate, self.yawning, head_alert),
            "ear":        round(avg_ear, 3),
            "mar":        round(avg_mar, 3),
            "yawn":       self.yawning,
            "blink_rate": blink_rate,
            "pitch":      round(pitch, 1),
            "roll":       round(roll,  1),
            "head_alert": head_alert,
            "escalation": escalation
        }

    def reset(self):
        self.ear_counter      = 0
        self.ear_open_counter = 0
        self.drowsy           = False
        self.eye_was_closed   = False
        self.blink_times      = []
        self.yawn_counter   = 0
        self.yawning        = False
        self.drowsy_since   = None
        self.escalation     = 0


# =============================================================================
#  CALIBRATOR
# =============================================================================

class Calibrator:
    def __init__(self):
        self.samples    = []
        self.start_time = None
        self.done       = False
        self.baseline   = None

    def start(self):
        self.start_time = time.time()
        print(f"[Calibration] Starting {CALIBRATION_SECONDS}s — keep eyes open! (glasses wearers: make sure lenses are clean)")

    def update(self, ear):
        if self.done:
            return True
        self.samples.append(ear)
        return (time.time() - self.start_time) >= CALIBRATION_SECONDS

    def finish(self):
        if self.samples:
            self.baseline = float(np.mean(self.samples))
            self.done     = True
            print(f"[Calibration] Baseline EAR = {self.baseline:.3f}")
        return self.baseline

    def draw_overlay(self, frame):
        elapsed   = time.time() - self.start_time
        remaining = max(0, CALIBRATION_SECONDS - elapsed)
        progress  = min(1.0, elapsed / CALIBRATION_SECONDS)
        h, w      = frame.shape[:2]
        overlay   = frame.copy()
        cv2.rectangle(overlay, (0, 0), (w, h), COLOR_DARK, -1)
        cv2.addWeighted(overlay, 0.5, frame, 0.5, 0, frame)
        bar_w = int(w * 0.6)
        bar_x = (w - bar_w) // 2
        bar_y = h // 2 + 30
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + 20), COLOR_GRAY, 2)
        cv2.rectangle(frame, (bar_x, bar_y),
                      (bar_x + int(bar_w * progress), bar_y + 20), COLOR_GREEN, -1)
        cv2.putText(frame, "CALIBRATING — Keep eyes open",
                    (w // 2 - 220, h // 2 - 20),
                    cv2.FONT_HERSHEY_DUPLEX, 0.8, COLOR_WHITE, 2)
        cv2.putText(frame, f"{remaining:.1f}s remaining",
                    (w // 2 - 100, h // 2 + 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, COLOR_YELLOW, 2)
        return frame


# =============================================================================
#  CAMERA
# =============================================================================

class Camera:
    def __init__(self):
        self.cap     = None
        self.running = False

    def start(self):
        # Konftel Cam10 Business Webcam connected via USB to Raspberry Pi 4B
        # Try V4L2 backend first (standard for USB webcams on Linux/RPi)
        self.cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_V4L2)
        if not self.cap.isOpened():
            # Generic fallback for other systems
            self.cap = cv2.VideoCapture(CAMERA_INDEX)
        if not self.cap.isOpened():
            raise RuntimeError(
                f"Cannot open Konftel Cam10 at index {CAMERA_INDEX}. "
                "Ensure the webcam is plugged into a USB port on the Raspberry Pi 4B. "
                "Check that the camera is detected: run `lsusb` and `ls /dev/video*`."
            )
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAMERA_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
        self.cap.set(cv2.CAP_PROP_FPS,          CAMERA_FPS)
        self.running = True

    def get_frame(self):
        if not self.running or self.cap is None:
            return None
        ret, frame = self.cap.read()
        return frame if ret else None

    def get_brightness(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return float(np.mean(gray))

    def enhance_for_dark(self, frame):
        """Apply CLAHE (adaptive histogram equalisation) so MediaPipe can
        detect faces and landmarks reliably in low-light conditions.
        Works in LAB colour space to avoid colour distortion."""
        lab        = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l, a, b    = cv2.split(lab)
        clahe      = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        l_enhanced = clahe.apply(l)
        enhanced   = cv2.merge((l_enhanced, a, b))
        return cv2.cvtColor(enhanced, cv2.COLOR_LAB2BGR)

    def stop(self):
        if self.cap:
            self.cap.release()
        self.running = False


# =============================================================================
#  HARDWARE INTERFACE
# =============================================================================

class HardwareInterface:
    def __init__(self):
        self.conn       = None
        self.connected  = False
        self.last_state = None

    def connect(self):
        if not HARDWARE_ENABLED:
            print("[Hardware] Disabled — software-only mode.")
            return
        if not SERIAL_AVAILABLE:
            print("[Hardware] pyserial not installed.")
            return
        try:
            self.conn      = serial.Serial(ARDUINO_PORT, ARDUINO_BAUD, timeout=1)
            self.connected = True
            print(f"[Hardware] Connected on {ARDUINO_PORT}")
        except Exception as e:
            print(f"[Hardware] Could not connect: {e}")

    def send_alert(self, is_drowsy):
        if not self.connected or self.conn is None:
            return
        signal = "DROWSY" if is_drowsy else "NORMAL"
        if signal == self.last_state:
            return
        try:
            self.conn.write((signal + "\n").encode())
            self.last_state = signal
            print(f"[Hardware] Sent: {signal}")
        except Exception as e:
            print(f"[Hardware] Write error: {e}")

    def disconnect(self):
        if self.conn and self.connected:
            self.send_alert(False)
            self.conn.close()
            self.connected = False

    def is_connected(self):
        return self.connected


# =============================================================================
#  TELEGRAM ALERTS
# =============================================================================

class TelegramAlert:
    """Sends a Telegram message via Bot API over WiFi. Fires once per alert session."""

    def __init__(self):
        self.alert_sent = False

    def send(self, message):
        if not TELEGRAM_ENABLED:
            return
        if not REQUESTS_AVAILABLE:
            print("[Telegram] requests library not available.")
            return
        if self.alert_sent:
            return
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {"chat_id": TELEGRAM_CHAT_ID, "text": message}
            response = requests.post(url, json=payload, timeout=5)
            if response.status_code == 200:
                print("[Telegram] Alert sent successfully.")
                self.alert_sent = True
            else:
                print(f"[Telegram] Failed to send: {response.text}")
        except Exception as e:
            print(f"[Telegram] Error: {e}")

    def reset(self):
        """Call this when driver wakes up so next alert can fire."""
        self.alert_sent = False

    def disconnect(self):
        pass


# =============================================================================
#  DRIVER PROFILE MANAGER (Multi-Session Personalized Learning)
# =============================================================================

# =============================================================================
#  LOGGER
# =============================================================================

class Logger:
    HEADERS = ["timestamp", "state", "confidence", "ear", "mar",
                "yawn", "blink_rate", "pitch", "roll",
                "head_alert", "escalation", "alert_triggered"]

    def __init__(self):
        self.file    = None
        self.writer  = None
        self.active  = False
        self.records = []

    def start(self):
        if not LOGGING_ENABLED:
            return
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        new_file    = not os.path.isfile(LOG_PATH)
        self.file   = open(LOG_PATH, "a", newline="")
        self.writer = csv.DictWriter(self.file, fieldnames=self.HEADERS)
        if new_file:
            self.writer.writeheader()
        self.active = True
        print(f"[Logger] Logging to {LOG_PATH}")

    def log(self, result, alert_triggered=False):
        if not self.active:
            return
        row = {
            "timestamp":       datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "state":           result.get("state",       "NORMAL"),
            "confidence":      result.get("confidence",  "NORMAL"),
            "ear":             result.get("ear",          0.0),
            "mar":             result.get("mar",          0.0),
            "yawn":            result.get("yawn",         False),
            "blink_rate":      result.get("blink_rate",   0.0),
            "pitch":           result.get("pitch",        0.0),
            "roll":            result.get("roll",         0.0),
            "head_alert":      result.get("head_alert",   False),
            "escalation":      result.get("escalation",   0),
            "alert_triggered": alert_triggered
        }
        self.writer.writerow(row)
        self.file.flush()
        self.records.append(row)

    def stop(self):
        if self.file:
            self.file.close()
            self.active = False


# =============================================================================
#  SESSION REPORT (PDF)
# =============================================================================

def generate_report(records, baseline_ear, ear_threshold, session_start):
    if not REPORTLAB_AVAILABLE or not records:
        print("[Report] Cannot generate — reportlab not installed or no data.")
        return

    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)

    total_frames   = len(records)
    drowsy_frames  = sum(1 for r in records if r["state"] == "DROWSY")
    drowsy_pct     = round((drowsy_frames / total_frames) * 100, 1) if total_frames else 0
    yawn_events    = sum(1 for r in records if str(r["yawn"]) == "True")
    alert_events   = sum(1 for r in records if str(r["alert_triggered"]) == "True")
    avg_ear        = round(np.mean([float(r["ear"]) for r in records]), 3)
    avg_blink_rate = round(np.mean([float(r["blink_rate"]) for r in records]), 1)
    session_dur    = round(time.time() - session_start, 1)

    # EAR graph
    graph_path = None
    if MATPLOTLIB_AVAILABLE:
        ears = [float(r["ear"]) for r in records]
        fig, ax = plt.subplots(figsize=(10, 3))
        ax.plot(ears, color="#378ADD", linewidth=0.8, label="EAR")
        ax.axhline(y=float(ear_threshold), color="#E24B4A",
                   linewidth=1.2, linestyle="--",
                   label=f"Threshold ({ear_threshold:.3f})")
        if baseline_ear:
            ax.axhline(y=float(baseline_ear), color="#1D9E75",
                       linewidth=1.0, linestyle=":",
                       label=f"Baseline ({baseline_ear:.3f})")
        ax.set_xlabel("Frame")
        ax.set_ylabel("EAR")
        ax.set_title("Eye Aspect Ratio Over Session")
        ax.legend(fontsize=8)
        ax.set_ylim(0, 0.5)
        plt.tight_layout()
        plt.savefig(GRAPH_PATH, dpi=120)
        plt.close()
        graph_path = GRAPH_PATH

    # PDF
    doc    = SimpleDocTemplate(REPORT_PATH, pagesize=A4,
                               leftMargin=2.5*cm, rightMargin=2.5*cm,
                               topMargin=2.5*cm,  bottomMargin=2.5*cm)
    styles = getSampleStyleSheet()
    h1     = ParagraphStyle('h1', parent=styles['Normal'], fontSize=16,
                             fontName='Helvetica-Bold', spaceAfter=6)
    h2     = ParagraphStyle('h2', parent=styles['Normal'], fontSize=12,
                             fontName='Helvetica-Bold', spaceBefore=14, spaceAfter=4)
    body   = ParagraphStyle('body', parent=styles['Normal'], fontSize=10,
                             fontName='Helvetica', leading=16, spaceAfter=6)
    story  = []

    story.append(Paragraph("Driver Drowsiness Detection — Session Report", h1))
    story.append(Paragraph(
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", body))
    story.append(Spacer(1, 12))
    story.append(Paragraph("Session Summary", h2))

    summary_data = [
        ["Parameter",           "Value"],
        ["Session duration",    f"{session_dur} seconds"],
        ["Total frames",        str(total_frames)],
        ["Drowsy frames",       f"{drowsy_frames} ({drowsy_pct}%)"],
        ["Alert events",        str(alert_events)],
        ["Yawn events",         str(yawn_events)],
        ["Average EAR",         str(avg_ear)],
        ["Average blink rate",  f"{avg_blink_rate} blinks/min"],
        ["Baseline EAR",        str(round(baseline_ear, 3)) if baseline_ear else "N/A"],
        ["EAR threshold used",  str(round(ear_threshold, 3))],
    ]
    t = Table(summary_data, colWidths=[8*cm, 8*cm])
    t.setStyle(TableStyle([
        ('BACKGROUND',     (0, 0), (-1, 0), rl_colors.HexColor("#185FA5")),
        ('TEXTCOLOR',      (0, 0), (-1, 0), rl_colors.white),
        ('FONTNAME',       (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',       (0, 0), (-1, -1), 10),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [rl_colors.HexColor("#F1EFE8"), rl_colors.white]),
        ('GRID',           (0, 0), (-1, -1), 0.5, rl_colors.HexColor("#B4B2A9")),
        ('PADDING',        (0, 0), (-1, -1), 6),
    ]))
    story.append(t)
    story.append(Spacer(1, 14))
    story.append(Paragraph("Drowsiness Assessment", h2))

    if drowsy_pct < 5:
        assessment = "The driver showed minimal signs of drowsiness during this session."
        acolor     = "#1D9E75"
    elif drowsy_pct < 20:
        assessment = "Moderate drowsiness detected. The driver should consider taking a break."
        acolor     = "#BA7517"
    else:
        assessment = "Significant drowsiness detected. Driving in this condition is dangerous."
        acolor     = "#A32D2D"

    story.append(Paragraph(assessment,
        ParagraphStyle('a', parent=body,
                       textColor=rl_colors.HexColor(acolor),
                       fontName='Helvetica-Bold')))
    story.append(Spacer(1, 14))

    if graph_path and os.path.isfile(graph_path):
        story.append(Paragraph("EAR Over Session", h2))
        from reportlab.platypus import Image as RLImage
        story.append(RLImage(graph_path, width=15*cm, height=4.5*cm))

    doc.build(story)
    print(f"[Report] PDF saved to {REPORT_PATH}")


# =============================================================================
#  GUI
# =============================================================================

class GUI:
    def __init__(self):
        self.detection_active  = True
        self.alarm_enabled     = True
        self.ear_history       = deque([0.0] * GRAPH_HISTORY, maxlen=GRAPH_HISTORY)
        self.night_mode        = False
        self.current_threshold = EAR_THRESHOLD  # updated after calibration

    def start(self):
        cv2.namedWindow(WINDOW_TITLE, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW_TITLE, 860, 540)
        print("[GUI] Window opened.  Q=quit  D=toggle detection  A=toggle alarm")

    def _draw_ear_graph(self, frame):
        h, w   = frame.shape[:2]
        gw, gh = 220, 80
        gx, gy = w - gw - 10, h - gh - 10
        cv2.rectangle(frame, (gx, gy), (gx + gw, gy + gh), COLOR_DARK, -1)
        cv2.rectangle(frame, (gx, gy), (gx + gw, gy + gh), COLOR_GRAY, 1)
        thresh_y = gy + gh - int((self.current_threshold / 0.5) * gh)
        cv2.line(frame, (gx, thresh_y), (gx + gw, thresh_y), COLOR_RED, 1)
        history = list(self.ear_history)
        step    = gw / len(history)
        for i in range(1, len(history)):
            x1 = int(gx + (i - 1) * step)
            x2 = int(gx + i * step)
            y1 = gy + gh - int(min(history[i-1], 0.5) / 0.5 * gh)
            y2 = gy + gh - int(min(history[i],   0.5) / 0.5 * gh)
            cv2.line(frame, (x1, y1), (x2, y2), COLOR_GREEN, 1)
        cv2.putText(frame, "EAR live", (gx + 4, gy + 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, COLOR_GRAY, 1)

    def render(self, frame, result, counter, hw_connected=False):
        display    = frame.copy()
        state      = result.get("state",      "NORMAL")
        confidence = result.get("confidence", "NORMAL")
        ear        = result.get("ear",         0.0)
        mar        = result.get("mar",         0.0)
        yawn       = result.get("yawn",        False)
        blink_rate = result.get("blink_rate",  0.0)
        pitch      = result.get("pitch",       0.0)
        roll       = result.get("roll",        0.0)
        head_alert = result.get("head_alert",  False)
        escalation = result.get("escalation",  0)

        self.ear_history.append(ear)

        if self.night_mode:
            night = display.copy()
            cv2.rectangle(night, (0, 0),
                          (display.shape[1], display.shape[0]), (0, 0, 40), -1)
            cv2.addWeighted(night, 0.3, display, 0.7, 0, display)

        conf_color = {"NORMAL": COLOR_GREEN, "LOW": COLOR_YELLOW,
                      "MEDIUM": COLOR_ORANGE, "HIGH": COLOR_RED}.get(
                      confidence, COLOR_GREEN)

        # Escalation banner
        if state == "DROWSY":
            if escalation >= 3:
                cv2.rectangle(display, (0, 0),
                              (display.shape[1], 65), COLOR_RED, -1)
                cv2.putText(display, "!! CRITICAL — PULL OVER NOW !!",
                            (20, 44), cv2.FONT_HERSHEY_DUPLEX, 1.1, COLOR_WHITE, 2)
            elif escalation == 2:
                cv2.rectangle(display, (0, 0),
                              (display.shape[1], 65), (0, 60, 180), -1)
                cv2.putText(display, "DROWSY — ALARM ACTIVE",
                            (20, 44), cv2.FONT_HERSHEY_DUPLEX, 1.1, COLOR_WHITE, 2)
            else:
                cv2.rectangle(display, (0, 0),
                              (display.shape[1], 65), (0, 100, 200), -1)
                cv2.putText(display, "DROWSY DETECTED — Stay alert!",
                            (20, 44), cv2.FONT_HERSHEY_DUPLEX, 1.0, COLOR_WHITE, 2)

        if head_alert:
            cv2.putText(display, "HEAD DROOPING",
                        (display.shape[1] // 2 - 100, 100),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, COLOR_ORANGE, 2)

        # State badge
        badge_color = COLOR_RED if state == "DROWSY" else COLOR_GREEN
        (tw, th), _ = cv2.getTextSize(f"  {state}  ",
                                       cv2.FONT_HERSHEY_SIMPLEX, 1.1, 2)
        bx = display.shape[1] - tw - 20
        cv2.rectangle(display, (bx - 6, 72),
                      (bx + tw + 6, 72 + th + 10), badge_color, -1)
        cv2.putText(display, f"  {state}  ", (bx, 72 + th + 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, COLOR_WHITE, 2)

        # HUD panel
        py = display.shape[0] - 310
        cv2.rectangle(display, (0, py),
                      (340, display.shape[0]), COLOR_DARK, -1)
        cv2.rectangle(display, (0, py),
                      (340, display.shape[0]), COLOR_GRAY, 1)

        y = py + 32
        def hud(label, val, color=COLOR_WHITE):
            nonlocal y
            cv2.putText(display, f"{label}: {val}", (10, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.72, color, 2)
            y += 32

        hud("Confidence", confidence, conf_color)
        hud("EAR",  f"{ear:.3f}", COLOR_RED if ear < EAR_THRESHOLD else COLOR_WHITE)
        hud("MAR",  f"{mar:.3f}", COLOR_YELLOW if mar > MAR_THRESHOLD else COLOR_WHITE)
        hud("Blinks/min", f"{blink_rate:.1f}",
            COLOR_YELLOW if blink_rate > HIGH_BLINK_RATE else COLOR_WHITE)
        hud("Yawn", "YES" if yawn else "no",
            COLOR_YELLOW if yawn else COLOR_WHITE)
        hud("Pitch", f"{pitch:.1f} deg",
            COLOR_ORANGE if pitch > HEAD_PITCH_THRESHOLD else COLOR_WHITE)
        hud("Roll",  f"{roll:.1f} deg",
            COLOR_ORANGE if roll > HEAD_ROLL_THRESHOLD else COLOR_WHITE)
        if SHOW_COUNTER:
            hud("Counter", str(counter), COLOR_GRAY)
        esc_colors = [COLOR_GREEN, COLOR_YELLOW, COLOR_ORANGE, COLOR_RED]
        hud("Alert level", f"Level {escalation}", esc_colors[min(escalation, 3)])

        # Status bar
        sx = display.shape[1] - 300
        sy = display.shape[0] - 110
        cv2.putText(display,
                    f"[D] Detection: {'ON' if self.detection_active else 'OFF'}",
                    (sx, sy), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                    COLOR_GREEN if self.detection_active else COLOR_GRAY, 2)
        cv2.putText(display,
                    f"[A] Alarm: {'ON' if self.alarm_enabled else 'OFF'}",
                    (sx, sy + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                    COLOR_GREEN if self.alarm_enabled else COLOR_GRAY, 2)
        cv2.putText(display,
                    f"HW: {'Connected' if hw_connected else 'Not connected'}",
                    (sx, sy + 56), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                    COLOR_GREEN if hw_connected else COLOR_GRAY, 2)
        cv2.putText(display,
                    f"Night mode: {'ON' if self.night_mode else 'OFF'}",
                    (sx, sy + 84), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                    COLOR_YELLOW if self.night_mode else COLOR_GRAY, 2)
        cv2.putText(display, "Q:quit  D:detect  A:alarm",
                    (10, display.shape[0] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, COLOR_GRAY, 2)

        self._draw_ear_graph(display)
        cv2.imshow(WINDOW_TITLE, display)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            return "quit"
        elif key == ord('d'):
            self.detection_active = not self.detection_active
            return "toggle_detection"
        elif key == ord('a'):
            self.alarm_enabled = not self.alarm_enabled
            return "toggle_alarm"
        return None

    def show_no_face(self, frame):
        display = frame.copy()
        cv2.putText(display, "No face detected", (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, COLOR_ORANGE, 2)
        cv2.imshow(WINDOW_TITLE, display)
        return cv2.waitKey(1) & 0xFF == ord('q')

    def stop(self):
        cv2.destroyAllWindows()


# =============================================================================
#  SOUND HELPERS
# =============================================================================

def init_sound():
    if not SOUND_ENABLED or not PYGAME_AVAILABLE:
        return False
    try:
        pygame.mixer.init()
        pygame.mixer.music.load(ALARM_SOUND_PATH)
        return True
    except Exception as e:
        print(f"[Sound] Could not load alarm: {e}")
        return False

def play_alarm(sound_ready, alarm_playing):
    if sound_ready and not alarm_playing:
        pygame.mixer.music.play(-1)
        return True
    return alarm_playing

def stop_alarm(sound_ready, alarm_playing):
    if sound_ready and alarm_playing:
        pygame.mixer.music.stop()
        return False
    return alarm_playing


# =============================================================================
#  MAIN
# =============================================================================

def main():
    print("=" * 55)
    print("  Driver Drowsiness Detection System — Full Version")
    print("=" * 55)

    camera     = Camera()
    detector   = FaceDetector()
    logic      = DrowsinessDetector()
    calibrator = Calibrator()
    hardware   = HardwareInterface()
    sim800l    = TelegramAlert()
    logger     = Logger()
    gui        = GUI()

    sound_ready   = init_sound()
    alarm_playing = False
    session_start = time.time()
    calibrated    = False
    baseline_ear  = None

    # Ensure output directories exist before anything tries to write to them
    os.makedirs(os.path.join(BASE_DIR, "data"),   exist_ok=True)
    os.makedirs(os.path.join(BASE_DIR, "assets"), exist_ok=True)

    try:
        camera.start()
        print("[Camera] Started.")
    except RuntimeError as e:
        print(f"[Camera] ERROR: {e}")
        sys.exit(1)

    hardware.connect()
    # SIM7020E shares the same Arduino USB serial connection
    # Telegram alert needs no connection setup
    logger.start()
    gui.start()

    calibrator.start()
    print("[System] Calibrating — look at the camera with eyes open...")
    print("[System] Glasses OK | Low-light enhancement active when dark")
    print("-" * 55)

    def quick_ear(eye):  # defined once, reused every calibration frame
        """Compute EAR for a single eye (used during calibration)."""
        d = lambda a, b: np.linalg.norm(np.array(a) - np.array(b))
        A = d(eye[1], eye[5])
        B = d(eye[2], eye[4])
        C = d(eye[0], eye[3])
        return (A + B) / (2.0 * C) if C != 0 else 0.0

    try:
      while True:
        frame = camera.get_frame()
        if frame is None:
            continue

        # Night mode + low-light enhancement
        brightness     = camera.get_brightness(frame)
        gui.night_mode = brightness < 80
        # When it's dark, enhance the frame BEFORE sending it to MediaPipe so
        # face/eye landmarks are detected reliably even without good lighting.
        process_frame  = camera.enhance_for_dark(frame) if gui.night_mode else frame

        # ── Calibration phase ─────────────────────────────────────────────────
        if not calibrated:
            landmarks = detector.process_frame(process_frame)
            if landmarks is not None:
                eye_coords = detector.get_eye_landmarks(landmarks, frame.shape)
                avg = (quick_ear(eye_coords["left"]) +
                       quick_ear(eye_coords["right"])) / 2.0
                done  = calibrator.update(avg)
                frame = calibrator.draw_overlay(frame)
                if done:
                    baseline_ear = calibrator.finish()
                    logic.set_threshold(baseline_ear)
                    gui.current_threshold = logic.ear_threshold  # sync graph line
                    calibrated = True
                    print("[System] Calibration done. Detection starting...")
            else:
                frame = calibrator.draw_overlay(frame)
                cv2.putText(frame, "No face — look at the camera",
                            (30, frame.shape[0] - 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, COLOR_ORANGE, 1)
            cv2.imshow(WINDOW_TITLE, frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
            continue

        # ── Detection paused ──────────────────────────────────────────────────
        if not gui.detection_active:
            logic.reset()
            alarm_playing = stop_alarm(sound_ready, alarm_playing)
            hardware.send_alert(False)
            empty = {"state": "NORMAL", "confidence": "NORMAL",
                     "ear": 0.0, "mar": 0.0, "yawn": False,
                     "blink_rate": 0.0, "pitch": 0.0, "roll": 0.0,
                     "head_alert": False, "escalation": 0}
            action = gui.render(frame, empty, 0, hardware.is_connected())
            if action == "quit":
                break
            continue

        # ── Step 1: detect face (use enhanced frame for better dark/glasses detection)
        landmarks = detector.process_frame(process_frame)
        if landmarks is None:
            alarm_playing = stop_alarm(sound_ready, alarm_playing)
            hardware.send_alert(False)
            if gui.show_no_face(frame):
                break
            continue

        # ── Step 2: extract coordinates ───────────────────────────────────────
        eye_coords   = detector.get_eye_landmarks(landmarks, frame.shape)
        mouth_coords = detector.get_mouth_landmarks(landmarks, frame.shape)
        pose_points  = detector.get_head_pose_points(landmarks, frame.shape)

        # ── Step 3: draw landmarks ────────────────────────────────────────────
        if SHOW_LANDMARKS:
            frame = detector.draw_landmarks(frame, eye_coords, mouth_coords)

        # ── Step 4: drowsiness logic ──────────────────────────────────────────
        result     = logic.update(eye_coords, mouth_coords, pose_points)
        state      = result["state"]
        escalation = result["escalation"]

        # ── Step 5: escalating alerts ─────────────────────────────────────────
        alert_fired = False
        if state == "DROWSY":
            if escalation >= 2:
                hardware.send_alert(True)   # triggers buzzer via Arduino
                if gui.alarm_enabled:
                    alarm_playing = play_alarm(sound_ready, alarm_playing)
                    alert_fired   = True
            if escalation >= 3:
                # Critical level — send one Telegram alert
                sim800l.send("🚨 DRAWNESS ALERT: Driver is critically drowsy. Please check immediately!")
            if escalation < 2:
                alarm_playing = stop_alarm(sound_ready, alarm_playing)
        else:
            hardware.send_alert(False)
            alarm_playing = stop_alarm(sound_ready, alarm_playing)
            sim800l.reset()   # allow Telegram alert to fire again next drowsy event

        # ── Step 6: log ───────────────────────────────────────────────────────
        logger.log(result, alert_triggered=alert_fired)

        # ── Step 7: render ────────────────────────────────────────────────────
        action = gui.render(frame, result, logic.ear_counter,
                            hardware.is_connected())
        if action == "quit":
            break
        elif action == "toggle_detection":
            print(f"[System] Detection {'ON' if gui.detection_active else 'OFF'}")
        elif action == "toggle_alarm":
            print(f"[System] Alarm {'ON' if gui.alarm_enabled else 'OFF'}")
            if not gui.alarm_enabled:
                alarm_playing = stop_alarm(sound_ready, alarm_playing)

    # ── Shutdown ──────────────────────────────────────────────────────────────
    except KeyboardInterrupt:
        print("\n[System] Interrupted by user (Ctrl+C).")

    finally:
        print("\n[System] Shutting down...")
        stop_alarm(sound_ready, alarm_playing)
        camera.stop()
        hardware.disconnect()
        sim800l.disconnect()
        logger.stop()
        gui.stop()

        print("[System] Generating session report...")
        generate_report(logger.records, baseline_ear,
                        logic.ear_threshold, session_start)
        print("[System] Done. Goodbye!")


if __name__ == "__main__":
    main()
