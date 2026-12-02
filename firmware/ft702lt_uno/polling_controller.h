#ifndef FT702LT_POLLING_CONTROLLER_H
#define FT702LT_POLLING_CONTROLLER_H

#include <Arduino.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"
#include "rs485_transport.h"
#include "wind_sample.h"

namespace ft702lt {

enum class PollState : uint8_t {
  INITIALIZING = 0,
  IDLE,
  TRANSMITTING,
  WAITING_RESPONSE,
  VALIDATING_RESPONSE,
  PUBLISHING,
  PUBLISH_DIAGNOSTIC,
  RECOVERY_GUARD,
  DIAG_PROBE_BAUD
};

class PollingController {
 public:
  explicit PollingController(RS485Transport& transport);

  void begin();
  void tick();

  PollState state() const { return state_; }
  uint32_t effectivePollIntervalMs() const { return effectivePollIntervalMs_; }

 private:
  void computeEffectiveTiming();
  void prepareQueryBuffer();
  void emitBootAndConfig();
  void emitReady();
  void publishSample();
  void publishDiagnostic();
  void processUsbCommands();
  void handleUsbCommand(const char* cmd);
  void startBaudProbe();
  void tickBaudProbe(uint32_t now);
  void resetRxBuffer();

  RS485Transport& transport_;
  PollState state_;

  uint32_t stateEnteredMs_;
  uint32_t lastPollStartMs_;
  uint32_t effectivePollIntervalMs_;
  uint32_t effectiveTimeoutMs_;
  uint32_t effectiveRecoveryGuardMs_;

  char queryBuf_[MAX_QUERY_LEN];
  size_t queryLen_;

  char rxBuf_[MAX_RX_FRAME_LEN + 2];
  size_t rxLen_;
  bool rxFrameStarted_;
  bool rxOverflowed_;
  bool rxNoiseSeen_;

  char usbCmdBuf_[MAX_USB_CMD_LEN];
  size_t usbCmdLen_;

  WindSample currentSample_;

  // Non-blocking read-only baud rate diagnostic state
  uint8_t probeStep_;
  uint32_t probeStepStartMs_;
  uint32_t savedBaud_;
  bool probeGotValid_;
  bool probeGotAnyFrame_;
};

}  // namespace ft702lt

#endif  // FT702LT_POLLING_CONTROLLER_H
