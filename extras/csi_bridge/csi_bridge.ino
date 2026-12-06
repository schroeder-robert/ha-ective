// Arduino bridge for Ective CSI inverters.
//
// The CSI has no data port. This sketch
//  - decodes the pulse train on the status LED line (dataPin) into one byte,
//  - switches the inverter via powerPin / modePin,
//  - measures the load signal on loadPin (10 bit ADC).
//
// Serial protocol (9600 8N1):
//  host -> bridge: one byte, 0 = off, 1 = UPS, 2 = ECO
//  bridge -> host: 4 bytes  mode | status bits | load high | load low
//                  after every decoded pulse train and after each command.
//
// Status bits as used by the Home Assistant integration:
//  2 bypass, 3 inverter, 4 AC charge, 5 AC in, 6 fault, 7 solar charge

const byte ledPin = LED_BUILTIN;
const byte powerPin = 4;
const byte modePin = 3;
const byte dataPin = 2;
const byte loadPin = A0;

unsigned long duration;
int index = 0;
int status = 0;
int value = 0;
int voltage = 0;
uint8_t data = 0b00000000;

void setup() {
  Serial.begin(9600);

  while (!Serial) {
    ;
  }

  pinMode(ledPin, OUTPUT);
  pinMode(powerPin, OUTPUT);
  pinMode(modePin, OUTPUT);
  pinMode(dataPin, INPUT_PULLUP);
}

void loop() {
  if (Serial.available() > 0) {
    value = Serial.read();

    if (value == 0) {
      data = 0b00000000;
      digitalWrite(modePin, LOW);
      digitalWrite(powerPin, LOW);
      digitalWrite(ledPin, LOW);
    } else if (value == 1) {
      digitalWrite(modePin, HIGH);
      digitalWrite(powerPin, HIGH);
      digitalWrite(ledPin, HIGH);
    } else if (value == 2) {
      digitalWrite(modePin, LOW);
      digitalWrite(powerPin, HIGH);
      digitalWrite(ledPin, HIGH);
    }

    delay(100);
    send();
  }

  duration = pulseIn(dataPin, HIGH);

  if (duration > 70000) {
    send();
    data = 0b00000000;
    index = 0;
  } else {
    if (duration < 50000) {
      data = bitSet(data, ++index);
    } else {
      data = bitClear(data, ++index);
    }
  }
}

void send() {
  if (digitalRead(powerPin) == HIGH) {
    status = digitalRead(modePin) == HIGH ? 1 : 2;
  } else {
    status = 0;
  }

  voltage = status > 0 ? analogRead(loadPin) : 0;

  Serial.write(status);
  Serial.write(data);
  Serial.write((voltage >> 8) & 255);
  Serial.write(voltage & 255);
}
