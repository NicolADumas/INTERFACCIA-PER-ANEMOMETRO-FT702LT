#ifndef FT702LT_PROTOCOL_H
#define FT702LT_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include "wind_sample.h"

namespace ft702lt {

// Compute 8-bit XOR checksum over [data, data + len).
uint8_t computeXorChecksum(const char* data, size_t len);

// Convert a single ASCII hex character ('0'-'9', 'A'-'F', 'a'-'f') to 0..15.
// Returns true on success.
bool hexCharToNibble(char c, uint8_t& outNibble);

// Parse a 2-character ASCII hex byte. Returns true on success.
bool parseHexByte(const char* hex2, uint8_t& outByte);

// Format a byte as two uppercase ASCII hex characters (not null-terminated).
void byteToHexUpper(uint8_t value, char outHex2[2]);

// Build an FT702LT WV? query command into outBuf (null-terminated).
// Rejects wildcard listener ID "//" unless explicitly allowed.
// Returns length written (excluding null terminator), or 0 on error.
size_t buildWvQuery(
    char* outBuf,
    size_t outSize,
    const char* listenerId,
    bool useRealChecksum,
    bool allowWildcardListener = false);

// Parse and strictly validate an FT702LT Polar response frame such as:
//   $WI,WVP=020.0,045,0*73
// Leading/trailing CR/LF may be stripped beforehand or present at the end.
// Populates `out` with parsed values or exact ParseError and ChecksumState.
// Returns true if frame syntax, checksum, talker ID, format, and ranges are valid
// (even if sensorStatus != "0", which is preserved in out.sensorStatus).
bool parseWvpResponse(
    const char* frame,
    size_t len,
    const char* expectedTalkerId,
    WindSample& out);

// Format speed in tenths (e.g., 200 -> "20.0") without relying on AVR float printf.
size_t formatSpeedTenths(uint16_t speedTenths, char* outBuf, size_t outSize);

// Return canonical diagnostic string for a ParseError.
const char* parseErrorToString(ParseError err);

}  // namespace ft702lt

#endif  // FT702LT_PROTOCOL_H
