/*
 * FT702LT Wind Acquisition Firmware for Arduino Uno R3 (ATmega328P)
 *
 * Architecture:
 *   FT702LT (RS485) <-> MAX485 <-> AltSoftSerial (D8 RX, D9 TX, D4 DE/RE)
 *   Arduino Uno R3 <-> USB Hardware UART (115200 8N1) <-> Python DAQ
 *
 * Notes:
 *   - AltSoftSerial uses Timer1 (disables PWM on D10). Do not add Timer1 libraries.
 *   - RS485 DE and /RE are tied together on D4 (LOW = RX, HIGH = TX).
 *   - Never connect 24V sensor supply to Arduino or MAX485.
 *   - Read-only polling only; never modifies sensor EEPROM configuration.
 */

#include <Arduino.h>
#include "config.h"
#include "rs485_transport.h"
#include "polling_controller.h"

namespace {
ft702lt::RS485Transport g_rs485(ft702lt::RS485_DIRECTION_PIN);
ft702lt::PollingController g_controller(g_rs485);
}  // namespace

void setup() {
  Serial.begin(ft702lt::USB_BAUD);
  g_controller.begin();
}

void loop() {
  g_controller.tick();
}
