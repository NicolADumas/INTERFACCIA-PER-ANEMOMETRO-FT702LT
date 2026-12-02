// Host-side C++ unit tests for firmware/ft702lt_uno/ft702lt_protocol.cpp
// Compile with: g++ -std=c++11 -Ifirmware/ft702lt_uno tests/test_firmware_protocol.cpp firmware/ft702lt_uno/ft702lt_protocol.cpp -o test_fw_proto

#include <cassert>
#include <cstdio>
#include <cstring>
#include "ft702lt_protocol.h"

using namespace ft702lt;

int main() {
  // 1. Documented reference frame: $WI,WVP=020.0,045,0*73
  {
    const char* ref = "$WI,WVP=020.0,045,0*73\r\n";
    WindSample s;
    bool ok = parseWvpResponse(ref, strlen(ref), "WI", s);
    assert(ok);
    assert(s.hasMeasurement);
    assert(s.checksumState == ChecksumState::VALID);
    assert(s.parseError == ParseError::NONE);
    assert(s.speedTenths == 200U);
    assert(s.directionDeg == 45U);
    assert(s.isSensorStatusOk());

    char fmt[12];
    formatSpeedTenths(s.speedTenths, fmt, sizeof(fmt));
    assert(strcmp(fmt, "20.0") == 0);
  }

  // 2. WV? query building (real checksum vs wildcard, reject wildcard listener)
  {
    char q[24];
    size_t len = buildWvQuery(q, sizeof(q), "01", true, false);
    assert(len == 12);
    assert(strcmp(q, "$01,WV?*13\r\n") == 0);

    len = buildWvQuery(q, sizeof(q), "01", false, false);
    assert(len == 12);
    assert(strcmp(q, "$01,WV?*//\r\n") == 0);

    len = buildWvQuery(q, sizeof(q), "//", true, false);
    assert(len == 0);
  }

  // 3. Wrong checksum & non-hex checksum rejected
  {
    WindSample s;
    const char* bad = "$WI,WVP=020.0,045,0*74";
    assert(!parseWvpResponse(bad, strlen(bad), "WI", s));
    assert(s.parseError == ParseError::CHECKSUM_ERROR);
    assert(s.checksumState == ChecksumState::INVALID);

    const char* nonhex = "$WI,WVP=020.0,045,0*ZZ";
    assert(!parseWvpResponse(nonhex, strlen(nonhex), "WI", s));
    assert(s.parseError == ParseError::CHECKSUM_ERROR);
  }

  // 4. Talker ID mismatch
  {
    const char* payload = "XX,WVP=010.0,090,0";
    uint8_t cs = computeXorChecksum(payload, strlen(payload));
    char frame[40];
    snprintf(frame, sizeof(frame), "$%s*%02X", payload, cs);
    WindSample s;
    assert(!parseWvpResponse(frame, strlen(frame), "WI", s));
    assert(s.parseError == ParseError::TALKER_ID_ERROR);
    assert(s.checksumState == ChecksumState::VALID);
  }

  // 5. Out-of-range speed (> 50.0 m/s) and direction (>= 360)
  {
    const char* p1 = "WI,WVP=050.1,090,0";
    char f1[40];
    snprintf(f1, sizeof(f1), "$%s*%02X", p1, computeXorChecksum(p1, strlen(p1)));
    WindSample s;
    assert(!parseWvpResponse(f1, strlen(f1), "WI", s));
    assert(s.parseError == ParseError::RANGE_ERROR);

    const char* p2 = "WI,WVP=010.0,360,0";
    char f2[40];
    snprintf(f2, sizeof(f2), "$%s*%02X", p2, computeXorChecksum(p2, strlen(p2)));
    assert(!parseWvpResponse(f2, strlen(f2), "WI", s));
    assert(s.parseError == ParseError::RANGE_ERROR);
  }

  // 6. Non-zero sensor status preserved cleanly
  {
    const char* p = "WI,WVP=004.8,052,1";
    char f[40];
    snprintf(f, sizeof(f), "$%s*%02X", p, computeXorChecksum(p, strlen(p)));
    WindSample s;
    assert(parseWvpResponse(f, strlen(f), "WI", s));
    assert(s.hasMeasurement);
    assert(!s.isSensorStatusOk());
    assert(strcmp(s.sensorStatus, "1") == 0);
  }

  std::printf("ALL C++ FIRMWARE PROTOCOL TESTS PASSED\n");
  return 0;
}
