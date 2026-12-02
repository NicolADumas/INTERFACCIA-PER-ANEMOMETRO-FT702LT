#ifndef FT702LT_RS485_TRANSPORT_H
#define FT702LT_RS485_TRANSPORT_H

#include <Arduino.h>
#include <AltSoftSerial.h>
#include <stddef.h>
#include <stdint.h>

namespace ft702lt {

class RS485Transport {
 public:
  explicit RS485Transport(uint8_t directionPin);

  // Initialize direction pin in receive mode (LOW) and start AltSoftSerial.
  void begin(uint32_t baudRate);

  // Reconfigure AltSoftSerial baud rate (e.g. during read-only baud diagnostic).
  void setBaud(uint32_t baudRate);

  uint32_t currentBaud() const { return currentBaud_; }

  // Half-duplex transmit: DE HIGH -> write -> flush -> turnaround -> DE LOW.
  void transmit(const char* data, size_t len);

  // Discard any unread/stale bytes currently queued in the RX ring buffer.
  void drainRx();

  // Non-blocking byte availability check.
  bool available();

  // Read one byte (-1 if none available).
  int readByte();

 private:
  void setTransmitMode();
  void setReceiveMode();

  AltSoftSerial serial_;
  uint8_t directionPin_;
  uint32_t currentBaud_;
};

}  // namespace ft702lt

#endif  // FT702LT_RS485_TRANSPORT_H
