#ifndef FT702LT_CONFIG_H
#define FT702LT_CONFIG_H

#include <stdint.h>
#include <stddef.h>

namespace ft702lt {

// Firmware & USB-PC protocol metadata
static const uint8_t PROTOCOL_VERSION = 1;
static const char FIRMWARE_VERSION[] = "1.0.0";

// Serial interface speeds
static const uint32_t USB_BAUD = 115200UL;
static const uint32_t RS485_BAUD = 19200UL;
static const uint32_t RS485_ALT_BAUD = 9600UL;

// FT702LT addressing (2-character IDs, never use wildcard "//" in normal polling)
static const char LISTENER_ID[] = "01";
static const char TALKER_ID[] = "WI";

// Checksum mode for outgoing WV? queries (true = real XOR checksum, false = wildcard "//")
static const bool USE_REAL_CHECKSUM = true;

// Timing configuration (milliseconds)
// Nominal polling period: 200 ms (5 Hz max)
static const uint32_t POLL_INTERVAL_MS = 200UL;
// Configured FT702LT command delay interval (DL). Update to match actual sensor DL.
static const uint32_t SENSOR_DELAY_MS = 50UL;
// Documented FT702LT query processing time budget (up to 50 ms)
static const uint32_t SENSOR_QUERY_PROC_MS = 50UL;
// Initial response timeout (design baseline; must exceed DL + query proc + wire time)
static const uint32_t RESPONSE_TIMEOUT_MS = 300UL;
// Guard window after timeout/frame error to absorb late responses before next query
static const uint32_t RECOVERY_GUARD_MS = 100UL;
// Startup settle time before emitting #READY (non-blocking)
static const uint32_t STARTUP_SETTLE_MS = 50UL;
// Minimum wire + turnaround margin for computing safe effective polling interval
static const uint32_t WIRE_MARGIN_MS = 40UL;

// Hardware pin mapping (Arduino Uno R3)
// AltSoftSerial uses D8 (RX -> MAX485 RO) and D9 (TX -> MAX485 DI) on Timer1.
// Do NOT use Timer1 libraries (Servo, TimerOne) or PWM on D10.
static const uint8_t RS485_DIRECTION_PIN = 4;

// Short hardware stabilization margin around DE/RE switching (microseconds)
static const uint16_t RS485_PRE_TX_US = 20U;
static const uint16_t RS485_POST_TX_US = 50U;

// Static buffer sizes (strictly bounded for ATmega328P 2 KB SRAM)
static const size_t MAX_QUERY_LEN = 24;
static const size_t MAX_RX_FRAME_LEN = 64;
static const size_t MAX_USB_CMD_LEN = 32;
static const size_t MAX_STATUS_LEN = 8;

// Measurement validation limits (FT702LT Polar specification)
static const uint16_t WIND_SPEED_MAX_TENTHS = 500U;  // 50.0 m/s
static const uint16_t WIND_DIR_MAX_DEG = 359U;       // 0..359 deg

}  // namespace ft702lt

#endif  // FT702LT_CONFIG_H
