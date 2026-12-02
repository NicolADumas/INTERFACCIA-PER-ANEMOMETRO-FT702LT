#include "polling_controller.h"
#include "ft702lt_protocol.h"
#include <string.h>

namespace ft702lt {

namespace {

inline bool elapsed(uint32_t now, uint32_t start, uint32_t duration) {
  // Unsigned subtraction handles 32-bit millis() wrap-around cleanly.
  return static_cast<uint32_t>(now - start) >= duration;
}

}  // namespace

PollingController::PollingController(RS485Transport& transport)
    : transport_(transport),
      state_(PollState::INITIALIZING),
      stateEnteredMs_(0UL),
      lastPollStartMs_(0UL),
      effectivePollIntervalMs_(POLL_INTERVAL_MS),
      effectiveTimeoutMs_(RESPONSE_TIMEOUT_MS),
      effectiveRecoveryGuardMs_(RECOVERY_GUARD_MS),
      queryLen_(0),
      rxLen_(0),
      rxFrameStarted_(false),
      rxOverflowed_(false),
      rxNoiseSeen_(false),
      usbCmdLen_(0),
      probeStep_(0),
      probeStepStartMs_(0UL),
      savedBaud_(RS485_BAUD),
      probeGotValid_(false),
      probeGotAnyFrame_(false) {
  queryBuf_[0] = '\0';
  rxBuf_[0] = '\0';
  usbCmdBuf_[0] = '\0';
  currentSample_.reset();
}

void PollingController::computeEffectiveTiming() {
  // Respect sensor DL + query processing (50 ms) + wire/turnaround margin.
  // Never poll faster than the sensor + RS485 bus can physically respond.
  uint32_t minCycleMs = SENSOR_DELAY_MS + SENSOR_QUERY_PROC_MS + WIRE_MARGIN_MS;
  effectivePollIntervalMs_ = (POLL_INTERVAL_MS >= minCycleMs) ? POLL_INTERVAL_MS : minCycleMs;

  uint32_t minTimeoutMs = SENSOR_DELAY_MS + SENSOR_QUERY_PROC_MS + 100UL;
  effectiveTimeoutMs_ = (RESPONSE_TIMEOUT_MS >= minTimeoutMs) ? RESPONSE_TIMEOUT_MS : minTimeoutMs;

  uint32_t minGuardMs = SENSOR_DELAY_MS + 50UL;
  effectiveRecoveryGuardMs_ = (RECOVERY_GUARD_MS >= minGuardMs) ? RECOVERY_GUARD_MS : minGuardMs;
}

void PollingController::prepareQueryBuffer() {
  queryLen_ = buildWvQuery(
      queryBuf_,
      sizeof(queryBuf_),
      LISTENER_ID,
      USE_REAL_CHECKSUM,
      false);
}

void PollingController::begin() {
  computeEffectiveTiming();
  prepareQueryBuffer();
  transport_.begin(RS485_BAUD);

  uint32_t now = millis();
  state_ = PollState::INITIALIZING;
  stateEnteredMs_ = now;
  lastPollStartMs_ = now;
  resetRxBuffer();

  emitBootAndConfig();
}

void PollingController::emitBootAndConfig() {
  Serial.print(F("#BOOT,protocol="));
  Serial.print(PROTOCOL_VERSION);
  Serial.print(F(",fw="));
  Serial.println(FIRMWARE_VERSION);

  Serial.print(F("#CONFIG,rs485_baud="));
  Serial.print(transport_.currentBaud());
  Serial.print(F(",poll_ms="));
  Serial.print(POLL_INTERVAL_MS);
  Serial.print(F(",effective_poll_ms="));
  Serial.print(effectivePollIntervalMs_);
  Serial.print(F(",dl_ms="));
  Serial.print(SENSOR_DELAY_MS);
  Serial.print(F(",timeout_ms="));
  Serial.print(effectiveTimeoutMs_);
  Serial.print(F(",listener="));
  Serial.print(LISTENER_ID);
  Serial.print(F(",talker="));
  Serial.print(TALKER_ID);
  Serial.print(F(",use_checksum="));
  Serial.println(USE_REAL_CHECKSUM ? 1 : 0);
}

void PollingController::emitReady() {
  Serial.println(F("#READY"));
}

void PollingController::resetRxBuffer() {
  rxLen_ = 0;
  rxFrameStarted_ = false;
  rxOverflowed_ = false;
  rxNoiseSeen_ = false;
  rxBuf_[0] = '\0';
}

void PollingController::publishSample() {
  // CSV format: arduino_ms,wind_speed_mps,wind_dir_deg,status,checksum_ok
  char speedBuf[12];
  formatSpeedTenths(currentSample_.speedTenths, speedBuf, sizeof(speedBuf));

  Serial.print(currentSample_.arduinoMs);
  Serial.print(',');
  Serial.print(speedBuf);
  Serial.print(',');
  Serial.print(currentSample_.directionDeg);
  Serial.print(',');
  Serial.print(currentSample_.sensorStatus);
  Serial.print(',');
  if (currentSample_.checksumState == ChecksumState::VALID) {
    Serial.println('1');
  } else if (currentSample_.checksumState == ChecksumState::INVALID) {
    Serial.println('0');
  } else {
    Serial.println();
  }
}

void PollingController::publishDiagnostic() {
  // CSV diagnostic format: arduino_ms,,,<DIAG_STATUS>,<checksum_ok_or_empty>
  Serial.print(currentSample_.arduinoMs);
  Serial.print(F(",,,"));
  Serial.print(parseErrorToString(currentSample_.parseError));
  Serial.print(',');
  if (currentSample_.checksumState == ChecksumState::VALID) {
    Serial.println('1');
  } else if (currentSample_.checksumState == ChecksumState::INVALID) {
    Serial.println('0');
  } else {
    Serial.println();
  }
}

void PollingController::processUsbCommands() {
  while (Serial.available() > 0) {
    int raw = Serial.read();
    if (raw < 0) {
      break;
    }
    char c = static_cast<char>(raw);
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      usbCmdBuf_[usbCmdLen_] = '\0';
      if (usbCmdLen_ > 0) {
        handleUsbCommand(usbCmdBuf_);
      }
      usbCmdLen_ = 0;
    } else if (usbCmdLen_ < (MAX_USB_CMD_LEN - 1)) {
      usbCmdBuf_[usbCmdLen_++] = c;
    } else {
      // Discard overly long USB command cleanly
      usbCmdLen_ = 0;
    }
  }
}

void PollingController::handleUsbCommand(const char* cmd) {
  if (strcmp(cmd, "#PING") == 0) {
    Serial.print(F("#PONG,ms="));
    Serial.println(millis());
  } else if (strcmp(cmd, "#INFO") == 0) {
    emitBootAndConfig();
  } else if (strcmp(cmd, "#PROBE_BAUD") == 0) {
    // Only allow diagnostic baud probe when idle so normal polling is never overlapped.
    if (state_ == PollState::IDLE) {
      startBaudProbe();
    } else {
      Serial.println(F("#DIAG,probe_baud=BUSY"));
    }
  }
}

void PollingController::startBaudProbe() {
  savedBaud_ = transport_.currentBaud();
  probeStep_ = 0;
  probeGotValid_ = false;
  probeGotAnyFrame_ = false;
  state_ = PollState::DIAG_PROBE_BAUD;
  stateEnteredMs_ = millis();
  Serial.println(F("#DIAG,probe_baud=START"));
}

void PollingController::tickBaudProbe(uint32_t now) {
  // Read-only baud rate check: tries RS485_BAUD (19200) and RS485_ALT_BAUD (9600)
  // using WV? query without modifying any sensor configuration.
  static const uint32_t PROBE_BAUDS[2] = {RS485_BAUD, RS485_ALT_BAUD};

  uint8_t idx = probeStep_ / 2;
  uint8_t phase = probeStep_ % 2;

  if (idx >= 2) {
    transport_.setBaud(savedBaud_);
    Serial.println(F("#DIAG,probe_baud=DONE"));
    state_ = PollState::IDLE;
    lastPollStartMs_ = now;
    return;
  }

  if (phase == 0) {
    // Configure baud and send single WV? probe
    transport_.setBaud(PROBE_BAUDS[idx]);
    resetRxBuffer();
    probeGotValid_ = false;
    probeGotAnyFrame_ = false;
    if (queryLen_ > 0) {
      transport_.transmit(queryBuf_, queryLen_);
    }
    probeStepStartMs_ = now;
    ++probeStep_;
    return;
  }

  // Phase 1: wait for response up to effectiveTimeoutMs_
  while (transport_.available()) {
    int b = transport_.readByte();
    if (b < 0) {
      break;
    }
    char c = static_cast<char>(b);
    if (!rxFrameStarted_) {
      if (c == '$') {
        rxFrameStarted_ = true;
        rxBuf_[0] = c;
        rxLen_ = 1;
      }
    } else if (c == '\n') {
      rxBuf_[rxLen_] = '\0';
      probeGotAnyFrame_ = true;
      WindSample tmp;
      if (parseWvpResponse(rxBuf_, rxLen_, TALKER_ID, tmp)) {
        probeGotValid_ = true;
      }
      break;
    } else if (c != '\r' && rxLen_ < MAX_RX_FRAME_LEN) {
      rxBuf_[rxLen_++] = c;
    }
  }

  if (probeGotAnyFrame_ || elapsed(now, probeStepStartMs_, effectiveTimeoutMs_)) {
    Serial.print(F("#DIAG,baud="));
    Serial.print(PROBE_BAUDS[idx]);
    Serial.print(F(",frame="));
    Serial.print(probeGotAnyFrame_ ? 1 : 0);
    Serial.print(F(",valid="));
    Serial.println(probeGotValid_ ? 1 : 0);
    ++probeStep_;
  }
}

void PollingController::tick() {
  uint32_t now = millis();
  processUsbCommands();

  switch (state_) {
    case PollState::INITIALIZING: {
      transport_.drainRx();
      if (elapsed(now, stateEnteredMs_, STARTUP_SETTLE_MS)) {
        emitReady();
        // Trigger first poll promptly after becoming ready.
        lastPollStartMs_ = now - effectivePollIntervalMs_;
        state_ = PollState::IDLE;
        stateEnteredMs_ = now;
      }
      break;
    }

    case PollState::IDLE: {
      // Discard unexpected unsolicited bytes (e.g., if sensor is in continuous mode).
      transport_.drainRx();
      if (elapsed(now, lastPollStartMs_, effectivePollIntervalMs_)) {
        state_ = PollState::TRANSMITTING;
        stateEnteredMs_ = now;
      }
      break;
    }

    case PollState::TRANSMITTING: {
      // Record start of this cycle; never burst to catch up missed intervals.
      lastPollStartMs_ = now;
      currentSample_.reset();
      resetRxBuffer();

      if (queryLen_ == 0) {
        currentSample_.arduinoMs = now;
        currentSample_.parseError = ParseError::FORMAT_ERROR;
        currentSample_.checksumState = ChecksumState::UNKNOWN;
        state_ = PollState::PUBLISH_DIAGNOSTIC;
        stateEnteredMs_ = now;
        break;
      }

      transport_.transmit(queryBuf_, queryLen_);
      stateEnteredMs_ = millis();
      state_ = PollState::WAITING_RESPONSE;
      break;
    }

    case PollState::WAITING_RESPONSE: {
      while (transport_.available()) {
        int raw = transport_.readByte();
        if (raw < 0) {
          break;
        }
        char c = static_cast<char>(raw);

        if (!rxFrameStarted_) {
          if (c == '$') {
            rxFrameStarted_ = true;
            rxLen_ = 0;
            rxBuf_[rxLen_++] = c;
          } else if (c == '\n') {
            if (rxNoiseSeen_) {
              currentSample_.arduinoMs = millis();
              currentSample_.parseError = ParseError::FRAME_ERROR;
              currentSample_.checksumState = ChecksumState::UNKNOWN;
              state_ = PollState::PUBLISH_DIAGNOSTIC;
              stateEnteredMs_ = currentSample_.arduinoMs;
              return;
            }
          } else if (c != '\r') {
            rxNoiseSeen_ = true;
          }
          continue;
        }

        // Inside a frame
        if (c == '$') {
          // Unexpected nested start marker -> framing corruption, resync
          currentSample_.arduinoMs = millis();
          currentSample_.parseError = ParseError::FRAME_ERROR;
          currentSample_.checksumState = ChecksumState::UNKNOWN;
          state_ = PollState::PUBLISH_DIAGNOSTIC;
          stateEnteredMs_ = currentSample_.arduinoMs;
          return;
        }

        if (c == '\n') {
          rxBuf_[rxLen_] = '\0';
          currentSample_.arduinoMs = millis();
          if (rxOverflowed_) {
            currentSample_.parseError = ParseError::BUFFER_OVERFLOW;
            currentSample_.checksumState = ChecksumState::UNKNOWN;
            state_ = PollState::PUBLISH_DIAGNOSTIC;
            stateEnteredMs_ = currentSample_.arduinoMs;
          } else {
            state_ = PollState::VALIDATING_RESPONSE;
            stateEnteredMs_ = currentSample_.arduinoMs;
          }
          return;
        }

        if (c == '\r') {
          continue;
        }

        if (rxLen_ < MAX_RX_FRAME_LEN) {
          rxBuf_[rxLen_++] = c;
        } else {
          rxOverflowed_ = true;
        }
      }

      if (elapsed(now, stateEnteredMs_, effectiveTimeoutMs_)) {
        currentSample_.arduinoMs = now;
        currentSample_.parseError = rxFrameStarted_ ? ParseError::FRAME_ERROR : ParseError::TIMEOUT;
        currentSample_.checksumState = ChecksumState::UNKNOWN;
        state_ = PollState::PUBLISH_DIAGNOSTIC;
        stateEnteredMs_ = now;
      }
      break;
    }

    case PollState::VALIDATING_RESPONSE: {
      uint32_t completionMs = currentSample_.arduinoMs;
      bool ok = parseWvpResponse(rxBuf_, rxLen_, TALKER_ID, currentSample_);
      currentSample_.arduinoMs = completionMs;
      if (ok && currentSample_.hasMeasurement) {
        state_ = PollState::PUBLISHING;
      } else {
        state_ = PollState::PUBLISH_DIAGNOSTIC;
      }
      stateEnteredMs_ = now;
      break;
    }

    case PollState::PUBLISHING: {
      publishSample();
      state_ = PollState::IDLE;
      stateEnteredMs_ = now;
      break;
    }

    case PollState::PUBLISH_DIAGNOSTIC: {
      publishDiagnostic();
      state_ = PollState::RECOVERY_GUARD;
      stateEnteredMs_ = now;
      break;
    }

    case PollState::RECOVERY_GUARD: {
      // Absorb and discard any late bytes so they are never attributed to the next query.
      transport_.drainRx();
      if (elapsed(now, stateEnteredMs_, effectiveRecoveryGuardMs_)) {
        // Resync poll schedule from end of recovery guard without bursting.
        lastPollStartMs_ = now;
        state_ = PollState::IDLE;
        stateEnteredMs_ = now;
      }
      break;
    }

    case PollState::DIAG_PROBE_BAUD: {
      tickBaudProbe(now);
      break;
    }
  }
}

}  // namespace ft702lt
