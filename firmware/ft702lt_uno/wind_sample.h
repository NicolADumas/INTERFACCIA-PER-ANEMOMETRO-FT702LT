#ifndef FT702LT_WIND_SAMPLE_H
#define FT702LT_WIND_SAMPLE_H

#include <stdint.h>
#include "config.h"

namespace ft702lt {

enum class ParseError : uint8_t {
  NONE = 0,
  TIMEOUT,
  CHECKSUM_ERROR,
  FRAME_ERROR,
  RANGE_ERROR,
  TALKER_ID_ERROR,
  FORMAT_ERROR,
  BUFFER_OVERFLOW
};

enum class ChecksumState : uint8_t {
  UNKNOWN = 0,
  INVALID = 1,
  VALID = 2
};

struct WindSample {
  uint32_t arduinoMs;
  uint16_t speedTenths;             // Wind speed in 0.1 m/s units (0..500 -> 0.0..50.0)
  uint16_t directionDeg;            // Wind direction in integer degrees (0..359)
  char sensorStatus[MAX_STATUS_LEN]; // Original sensor status field (valid = "0")
  ChecksumState checksumState;
  ParseError parseError;
  bool hasMeasurement;              // True when speed/dir/status were parsed cleanly

  void reset() {
    arduinoMs = 0UL;
    speedTenths = 0U;
    directionDeg = 0U;
    sensorStatus[0] = '\0';
    checksumState = ChecksumState::UNKNOWN;
    parseError = ParseError::NONE;
    hasMeasurement = false;
  }

  bool isSensorStatusOk() const {
    return sensorStatus[0] == '0' && sensorStatus[1] == '\0';
  }
};

}  // namespace ft702lt

#endif  // FT702LT_WIND_SAMPLE_H
