#include "ft702lt_protocol.h"
#include <string.h>

namespace ft702lt {

namespace {

bool isAsciiDigit(char c) {
  return c >= '0' && c <= '9';
}

bool isValidIdChar(char c) {
  return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}

// Strict parser for speed in tenths of m/s (accepts formats like "020.0", "4.2", "0", "50.0").
// Rejects signs, whitespace, NaN/Inf, multiple dots, or >1 decimal digit ambiguity.
// Rounds or rejects? FT702LT resolution is 0.1 m/s; accept 0, 1, or 2 decimal digits
// (truncating/rounding to nearest 0.1 if 2 digits) while rejecting non-digits and overflow.
bool parseSpeedTenthsStrict(const char* str, size_t len, uint16_t& outTenths, bool& outRangeError) {
  outRangeError = false;
  if (len == 0 || len > 10) {
    return false;
  }

  // Reject negative sign explicitly as range error if followed by valid numeric chars
  if (str[0] == '-') {
    outRangeError = true;
    return false;
  }
  if (str[0] == '+') {
    return false;
  }

  uint32_t intPart = 0;
  uint8_t fracTenths = 0;
  uint8_t fracDigits = 0;
  bool seenDot = false;
  bool seenIntDigit = false;

  for (size_t i = 0; i < len; ++i) {
    char c = str[i];
    if (c == '.') {
      if (seenDot) {
        return false;
      }
      seenDot = true;
    } else if (isAsciiDigit(c)) {
      uint8_t d = static_cast<uint8_t>(c - '0');
      if (!seenDot) {
        seenIntDigit = true;
        if (intPart > 10000UL) {
          outRangeError = true;
          return false;
        }
        intPart = intPart * 10UL + d;
      } else {
        if (fracDigits == 0) {
          fracTenths = d;
        } else if (fracDigits == 1) {
          if (d >= 5) {
            // Round to nearest tenth
            if (fracTenths == 9) {
              fracTenths = 0;
              intPart += 1UL;
            } else {
              fracTenths += 1;
            }
          }
        } else {
          // Reject excessive precision
          return false;
        }
        ++fracDigits;
      }
    } else {
      return false;
    }
  }

  if (!seenIntDigit) {
    return false;
  }
  if (seenDot && fracDigits == 0) {
    return false;
  }

  uint32_t totalTenths = intPart * 10UL + fracTenths;
  if (totalTenths > WIND_SPEED_MAX_TENTHS) {
    outRangeError = true;
    return false;
  }

  outTenths = static_cast<uint16_t>(totalTenths);
  return true;
}

bool parseDirectionStrict(const char* str, size_t len, uint16_t& outDeg, bool& outRangeError) {
  outRangeError = false;
  if (len == 0 || len > 5) {
    return false;
  }
  if (str[0] == '-') {
    outRangeError = true;
    return false;
  }

  uint32_t value = 0;
  for (size_t i = 0; i < len; ++i) {
    if (!isAsciiDigit(str[i])) {
      return false;
    }
    value = value * 10UL + static_cast<uint8_t>(str[i] - '0');
    if (value > 10000UL) {
      outRangeError = true;
      return false;
    }
  }

  if (value > WIND_DIR_MAX_DEG) {
    outRangeError = true;
    return false;
  }

  outDeg = static_cast<uint16_t>(value);
  return true;
}

}  // namespace

uint8_t computeXorChecksum(const char* data, size_t len) {
  uint8_t acc = 0U;
  for (size_t i = 0; i < len; ++i) {
    acc ^= static_cast<uint8_t>(data[i]);
  }
  return acc;
}

bool hexCharToNibble(char c, uint8_t& outNibble) {
  if (c >= '0' && c <= '9') {
    outNibble = static_cast<uint8_t>(c - '0');
    return true;
  }
  if (c >= 'A' && c <= 'F') {
    outNibble = static_cast<uint8_t>(10 + (c - 'A'));
    return true;
  }
  if (c >= 'a' && c <= 'f') {
    outNibble = static_cast<uint8_t>(10 + (c - 'a'));
    return true;
  }
  return false;
}

bool parseHexByte(const char* hex2, uint8_t& outByte) {
  uint8_t hi = 0U;
  uint8_t lo = 0U;
  if (!hexCharToNibble(hex2[0], hi) || !hexCharToNibble(hex2[1], lo)) {
    return false;
  }
  outByte = static_cast<uint8_t>((hi << 4) | lo);
  return true;
}

void byteToHexUpper(uint8_t value, char outHex2[2]) {
  static const char HEX_CHARS[] = "0123456789ABCDEF";
  outHex2[0] = HEX_CHARS[(value >> 4) & 0x0FU];
  outHex2[1] = HEX_CHARS[value & 0x0FU];
}

size_t buildWvQuery(
    char* outBuf,
    size_t outSize,
    const char* listenerId,
    bool useRealChecksum,
    bool allowWildcardListener) {
  // Format: $<ID>,WV?*<CS>\r\n -> 13 chars + NUL = 14 bytes minimum
  if (outBuf == nullptr || listenerId == nullptr || outSize < 14) {
    return 0;
  }

  if (strlen(listenerId) != 2) {
    return 0;
  }

  bool isWildcard = (listenerId[0] == '/' && listenerId[1] == '/');
  if (isWildcard && !allowWildcardListener) {
    return 0;
  }
  if (!isWildcard && (!isValidIdChar(listenerId[0]) || !isValidIdChar(listenerId[1]))) {
    return 0;
  }

  // Payload between '$' and '*' is "<ID>,WV?" (6 bytes)
  outBuf[0] = '$';
  outBuf[1] = listenerId[0];
  outBuf[2] = listenerId[1];
  outBuf[3] = ',';
  outBuf[4] = 'W';
  outBuf[5] = 'V';
  outBuf[6] = '?';
  outBuf[7] = '*';

  if (useRealChecksum) {
    uint8_t cs = computeXorChecksum(outBuf + 1, 6);
    byteToHexUpper(cs, outBuf + 8);
  } else {
    outBuf[8] = '/';
    outBuf[9] = '/';
  }

  outBuf[10] = '\r';
  outBuf[11] = '\n';
  outBuf[12] = '\0';
  return 12;
}

bool parseWvpResponse(
    const char* frame,
    size_t len,
    const char* expectedTalkerId,
    WindSample& out) {
  out.reset();

  if (frame == nullptr || expectedTalkerId == nullptr || len == 0) {
    out.parseError = ParseError::FRAME_ERROR;
    return false;
  }

  // Trim optional trailing CR/LF
  while (len > 0 && (frame[len - 1] == '\n' || frame[len - 1] == '\r')) {
    --len;
  }

  if (len < 10 || len > MAX_RX_FRAME_LEN) {
    out.parseError = ParseError::FRAME_ERROR;
    return false;
  }

  // Check printable ASCII only
  for (size_t i = 0; i < len; ++i) {
    uint8_t b = static_cast<uint8_t>(frame[i]);
    if (b < 0x20U || b > 0x7EU) {
      out.parseError = ParseError::FRAME_ERROR;
      return false;
    }
  }

  // Must start with '$'
  if (frame[0] != '$') {
    out.parseError = ParseError::FRAME_ERROR;
    return false;
  }

  // Locate single '*' delimiter
  size_t starPos = 0;
  size_t starCount = 0;
  for (size_t i = 1; i < len; ++i) {
    if (frame[i] == '*') {
      starPos = i;
      ++starCount;
    }
  }

  if (starCount != 1 || starPos < 5) {
    out.parseError = ParseError::FRAME_ERROR;
    return false;
  }

  // Exactly 2 checksum characters after '*'
  if (len - starPos - 1 != 2) {
    out.checksumState = ChecksumState::INVALID;
    out.parseError = ParseError::CHECKSUM_ERROR;
    return false;
  }

  uint8_t rxChecksum = 0U;
  if (!parseHexByte(frame + starPos + 1, rxChecksum)) {
    out.checksumState = ChecksumState::INVALID;
    out.parseError = ParseError::CHECKSUM_ERROR;
    return false;
  }

  uint8_t calcChecksum = computeXorChecksum(frame + 1, starPos - 1);
  if (rxChecksum != calcChecksum) {
    out.checksumState = ChecksumState::INVALID;
    out.parseError = ParseError::CHECKSUM_ERROR;
    return false;
  }
  out.checksumState = ChecksumState::VALID;

  // Payload is frame[1 .. starPos-1], expected: "<TALKER>,WVP=<speed>,<dir>,<status>"
  const char* payload = frame + 1;
  size_t payloadLen = starPos - 1;

  // Locate first comma separating Talker ID from body
  const char* firstComma = static_cast<const char*>(memchr(payload, ',', payloadLen));
  if (firstComma == nullptr) {
    out.parseError = ParseError::FORMAT_ERROR;
    return false;
  }

  size_t talkerLen = static_cast<size_t>(firstComma - payload);
  size_t expectedTalkerLen = strlen(expectedTalkerId);

  // Detect NMEA sentences like $WIMWV,... (no comma right after 2-char talker ID)
  if (talkerLen != 2) {
    out.parseError = ParseError::FORMAT_ERROR;
    return false;
  }

  if (talkerLen != expectedTalkerLen || memcmp(payload, expectedTalkerId, talkerLen) != 0) {
    out.parseError = ParseError::TALKER_ID_ERROR;
    return false;
  }

  const char* body = firstComma + 1;
  size_t bodyLen = payloadLen - talkerLen - 1;

  // Must begin with "WVP="
  if (bodyLen < 4 || memcmp(body, "WVP=", 4) != 0) {
    out.parseError = ParseError::FORMAT_ERROR;
    return false;
  }

  const char* fields = body + 4;
  size_t fieldsLen = bodyLen - 4;

  // Split exactly 3 comma-separated fields: speed, dir, status
  size_t commaPositions[2];
  size_t commaCount = 0;
  for (size_t i = 0; i < fieldsLen; ++i) {
    if (fields[i] == ',') {
      if (commaCount < 2) {
        commaPositions[commaCount] = i;
      }
      ++commaCount;
    }
  }

  if (commaCount != 2) {
    out.parseError = ParseError::FORMAT_ERROR;
    return false;
  }

  const char* speedStr = fields;
  size_t speedLen = commaPositions[0];

  const char* dirStr = fields + commaPositions[0] + 1;
  size_t dirLen = commaPositions[1] - commaPositions[0] - 1;

  const char* statusStr = fields + commaPositions[1] + 1;
  size_t statusLen = fieldsLen - commaPositions[1] - 1;

  if (speedLen == 0 || dirLen == 0 || statusLen == 0 || statusLen >= MAX_STATUS_LEN) {
    out.parseError = ParseError::FORMAT_ERROR;
    return false;
  }

  // Validate status characters (alphanumeric printable token)
  for (size_t i = 0; i < statusLen; ++i) {
    if (!isValidIdChar(statusStr[i])) {
      out.parseError = ParseError::FORMAT_ERROR;
      return false;
    }
  }

  uint16_t speedTenths = 0;
  bool speedRangeErr = false;
  if (!parseSpeedTenthsStrict(speedStr, speedLen, speedTenths, speedRangeErr)) {
    out.parseError = speedRangeErr ? ParseError::RANGE_ERROR : ParseError::FORMAT_ERROR;
    return false;
  }

  uint16_t dirDeg = 0;
  bool dirRangeErr = false;
  if (!parseDirectionStrict(dirStr, dirLen, dirDeg, dirRangeErr)) {
    out.parseError = dirRangeErr ? ParseError::RANGE_ERROR : ParseError::FORMAT_ERROR;
    return false;
  }

  out.speedTenths = speedTenths;
  out.directionDeg = dirDeg;
  memcpy(out.sensorStatus, statusStr, statusLen);
  out.sensorStatus[statusLen] = '\0';
  out.hasMeasurement = true;
  out.parseError = ParseError::NONE;
  return true;
}

size_t formatSpeedTenths(uint16_t speedTenths, char* outBuf, size_t outSize) {
  if (outBuf == nullptr || outSize < 6) {
    return 0;
  }
  uint16_t whole = speedTenths / 10U;
  uint8_t frac = static_cast<uint8_t>(speedTenths % 10U);

  char tmp[6];
  size_t digits = 0;
  if (whole == 0) {
    tmp[digits++] = '0';
  } else {
    while (whole > 0 && digits < sizeof(tmp)) {
      tmp[digits++] = static_cast<char>('0' + (whole % 10U));
      whole /= 10U;
    }
  }

  size_t idx = 0;
  for (size_t i = 0; i < digits; ++i) {
    outBuf[idx++] = tmp[digits - 1 - i];
  }
  outBuf[idx++] = '.';
  outBuf[idx++] = static_cast<char>('0' + frac);
  outBuf[idx] = '\0';
  return idx;
}

const char* parseErrorToString(ParseError err) {
  switch (err) {
    case ParseError::NONE:
      return "OK";
    case ParseError::TIMEOUT:
      return "TIMEOUT";
    case ParseError::CHECKSUM_ERROR:
      return "CHECKSUM_ERROR";
    case ParseError::FRAME_ERROR:
      return "FRAME_ERROR";
    case ParseError::RANGE_ERROR:
      return "RANGE_ERROR";
    case ParseError::TALKER_ID_ERROR:
      return "TALKER_ID_ERROR";
    case ParseError::FORMAT_ERROR:
      return "FORMAT_ERROR";
    case ParseError::BUFFER_OVERFLOW:
      return "FRAME_ERROR";
    default:
      return "FRAME_ERROR";
  }
}

}  // namespace ft702lt
