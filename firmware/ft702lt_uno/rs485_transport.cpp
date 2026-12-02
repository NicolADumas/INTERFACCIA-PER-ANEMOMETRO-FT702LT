#include "rs485_transport.h"
#include "config.h"

namespace ft702lt {

RS485Transport::RS485Transport(uint8_t directionPin)
    : serial_(), directionPin_(directionPin), currentBaud_(0UL) {}

void RS485Transport::begin(uint32_t baudRate) {
  // Force receive mode immediately before enabling output to avoid bus contention.
  digitalWrite(directionPin_, LOW);
  pinMode(directionPin_, OUTPUT);
  setReceiveMode();

  currentBaud_ = baudRate;
  serial_.begin(baudRate);
  drainRx();
}

void RS485Transport::setBaud(uint32_t baudRate) {
  setReceiveMode();
  serial_.end();
  currentBaud_ = baudRate;
  serial_.begin(baudRate);
  drainRx();
}

void RS485Transport::setTransmitMode() {
  digitalWrite(directionPin_, HIGH);
}

void RS485Transport::setReceiveMode() {
  digitalWrite(directionPin_, LOW);
}

void RS485Transport::transmit(const char* data, size_t len) {
  if (data == nullptr || len == 0) {
    return;
  }

  // Clear stale RX bytes before sending a new query.
  drainRx();

  setTransmitMode();
  delayMicroseconds(RS485_PRE_TX_US);

  for (size_t i = 0; i < len; ++i) {
    serial_.write(static_cast<uint8_t>(data[i]));
  }

  // Wait until AltSoftSerial finishes shifting the final stop bit onto the bus.
  serial_.flush();
  delayMicroseconds(RS485_POST_TX_US);

  setReceiveMode();
}

void RS485Transport::drainRx() {
  while (serial_.available() > 0) {
    (void)serial_.read();
  }
}

bool RS485Transport::available() {
  return serial_.available() > 0;
}

int RS485Transport::readByte() {
  return serial_.read();
}

}  // namespace ft702lt
