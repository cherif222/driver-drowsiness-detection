// =============================================================================
//  DRAWNESS — Arduino Mega 2560 Alert Controller
//  Buzzer (Pin 8) + SIM7020E NB-IoT SMS (Serial1)
// =============================================================================
//
//  Commands from Raspberry Pi 4B over USB (115200 baud):
//    "DROWSY"  ->  start beeping buzzer + send one SMS alert
//    "NORMAL"  ->  stop buzzer + reset SMS flag for next alert
//
//  WIRING:
//    Active Buzzer (+)  ->  Pin 8
//    Active Buzzer (-)  ->  GND
//    SIM7020E TX        ->  Pin 19 (RX1)  [through Voltage Level Shifter]
//    SIM7020E RX        ->  Pin 18 (TX1)  [through Voltage Level Shifter]
//    SIM7020E VCC       ->  3.3 V
//    SIM7020E GND       ->  GND
//    Raspberry Pi USB   ->  Arduino USB port  (/dev/ttyUSB0 on RPi)
// =============================================================================

// --- Configuration ---
#define BUZZER_PIN    8
#define ALERT_PHONE   "+905069733030"
#define NB_IOT_APN    "internet"

// Buzzer beep pattern
#define BEEP_ON_MS    300
#define BEEP_OFF_MS   200

// --- State variables ---
bool          alertActive    = false;
bool          smsSent        = false;

bool          buzzerPinHigh  = false;
unsigned long buzzerToggleAt = 0;

// =============================================================================
//  SETUP
// =============================================================================

void setup() {
  Serial.begin(115200);
  Serial1.begin(9600);

  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);

  Serial.println("");
  Serial.println("=========================================");
  Serial.println("  DRAWNESS  -  Arduino Mega 2560 ready  ");
  Serial.println("=========================================");

  delay(2000);

  sim_init();

  Serial.println("[System] Listening for DROWSY / NORMAL commands...");
}

// =============================================================================
//  LOOP
// =============================================================================

void loop() {
  buzzer_update();

  if (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();

    if (cmd == "DROWSY") {
      activate_alert();
    } else if (cmd == "NORMAL") {
      stop_alert();
    }
  }
}

// =============================================================================
//  BUZZER - non-blocking beep pattern
// =============================================================================

void buzzer_update() {
  if (!alertActive) return;

  unsigned long now = millis();

  if (buzzerPinHigh) {
    if (now - buzzerToggleAt >= BEEP_ON_MS) {
      buzzerPinHigh = false;
      digitalWrite(BUZZER_PIN, LOW);
      buzzerToggleAt = now;
    }
  } else {
    if (now - buzzerToggleAt >= BEEP_OFF_MS) {
      buzzerPinHigh = true;
      digitalWrite(BUZZER_PIN, HIGH);
      buzzerToggleAt = now;
    }
  }
}

void activate_alert() {
  if (!alertActive) {
    alertActive    = true;
    buzzerPinHigh  = true;
    buzzerToggleAt = millis();
    digitalWrite(BUZZER_PIN, HIGH);
    Serial.println("[Buzzer] ON - beeping.");
  }

  if (!smsSent) {
    smsSent = true;
    send_sms();
  }
}

void stop_alert() {
  alertActive   = false;
  smsSent       = false;
  buzzerPinHigh = false;
  digitalWrite(BUZZER_PIN, LOW);
  Serial.println("[Buzzer] OFF - alert cleared.");
}

// =============================================================================
//  SIM7020E - initialisation
// =============================================================================

void sim_init() {
  Serial.println("[SIM] Initialising SIM7020E...");

  bool alive = false;
  for (int i = 0; i < 10; i++) {
    Serial1.println("AT");
    if (sim_wait("OK", 1000) != "") {
      alive = true;
      break;
    }
  }

  if (!alive) {
    Serial.println("[SIM] ERROR: No response from SIM7020E.");
    Serial.println("[SIM]  -> Check wiring, VCC (3.3V), and Level Shifter.");
    return;
  }
  Serial.println("[SIM] Module OK.");

  sim_cmd("ATE0");
  sim_cmd("AT+CFUN=1");
  delay(500);

  String apn = "AT+CGDCONT=1,\"IP\",\"" NB_IOT_APN "\"";
  sim_cmd(apn.c_str());

  Serial.println("[SIM] Waiting for NB-IoT network registration...");
  bool registered = false;
  for (int i = 0; i < 30; i++) {
    String r = sim_wait_cmd("AT+CEREG?", 2000);
    if (r.indexOf(",1") >= 0 || r.indexOf(",5") >= 0) {
      registered = true;
      break;
    }
    Serial.print(".");
    delay(500);
  }

  if (registered) {
    Serial.println("");
    Serial.println("[SIM] Network registered.");
  } else {
    Serial.println("");
    Serial.println("[SIM] WARNING: Not registered on NB-IoT network.");
  }

  String csq = sim_wait_cmd("AT+CSQ", 2000);
  Serial.print("[SIM] Signal: ");
  Serial.println(csq);

  sim_cmd("AT+CMGF=1");
  sim_cmd("AT+CSCS=\"GSM\"");

  Serial.println("[SIM] Ready.");
}

// =============================================================================
//  SIM7020E - send SMS
// =============================================================================

void send_sms() {
  Serial.println("[SIM] Sending SMS alert...");

  Serial1.print("AT+CMGS=\"");
  Serial1.print(ALERT_PHONE);
  Serial1.println("\"");

  String prompt = sim_wait(">", 5000);
  if (prompt.indexOf(">") < 0) {
    Serial.println("[SIM] ERROR: No > prompt. SMS aborted.");
    Serial1.write(0x1B);
    return;
  }

  Serial1.print("DRAWNESS ALERT: Driver drowsiness detected! Please check the driver immediately.");
  delay(100);
  Serial1.write(0x1A);

  String result = sim_wait("+CMGS:", 15000);
  if (result.indexOf("+CMGS:") >= 0) {
    Serial.println("[SIM] SMS sent successfully.");
  } else {
    Serial.println("[SIM] SMS confirmation not received.");
  }
}

// =============================================================================
//  SIM7020E - helper functions
// =============================================================================

void sim_cmd(const char* cmd) {
  Serial1.println(cmd);
  sim_wait("OK", 1500);
}

String sim_wait_cmd(const char* cmd, unsigned long timeoutMs) {
  Serial1.println(cmd);
  return sim_wait("OK", timeoutMs);
}

String sim_wait(const char* target, unsigned long timeoutMs) {
  String response   = "";
  unsigned long end = millis() + timeoutMs;

  while (millis() < end) {
    while (Serial1.available()) {
      char c = Serial1.read();
      Serial.write(c);
      response += c;
      if (response.indexOf(target) >= 0) {
        return response;
      }
    }
  }
  return response;
}
