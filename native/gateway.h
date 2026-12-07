#ifndef GATEWAYLAB_GATEWAY_H
#define GATEWAYLAB_GATEWAY_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum GwSignal { GW_NONE, GW_POWER, GW_MENU, GW_VOLUME, GW_CONFIRM };
enum GwValue { GW_UNRECOGNIZED, GW_OFF, GW_ACCESSORY, GW_ON, GW_PRESS, GW_HOLD, GW_RELEASE };
enum GwStatus {
    GW_INVALID_LENGTH, GW_INVALID_XOR, GW_UNKNOWN_PACKET, GW_FACTORY_BRANCH,
    GW_POWER_STATE, GW_DISABLED, GW_BUTTON_PHASE, GW_POWER_OFF, GW_REPEAT,
    GW_SENT, GW_UNMAPPED
};

typedef struct {
    uint16_t identifier;
    uint8_t length;
    uint8_t data[8];
} GwCanFrame;

typedef struct {
    uint16_t length;
    uint8_t packet[257];
    uint8_t signal;
    uint8_t value;
    uint8_t has_frame;
    GwCanFrame frame;
} GwRule;

typedef struct {
    uint64_t menu_until_ms;
    uint8_t powered;
} GwState;

typedef struct {
    uint8_t status;
    uint8_t signal;
    uint8_t value;
    uint8_t has_frame;
    GwCanFrame frame;
} GwDecision;

/* Initialize state to zero once per session. Calls use a monotonic clock in ms.
   Only the caller owns transport and any physical output. A frame is valid
   for sending only when has_frame is set. Enabled signals use 1u << GwSignal. */
void gw_receive(const GwRule *rules, uint16_t count, GwState *state,
                uint8_t enabled_signals, uint8_t stateful, uint16_t timeout_ms,
                uint8_t factory_selected, const uint8_t *packet,
                uint16_t length, uint64_t at_ms, GwDecision *decision);

#ifdef __cplusplus
}
#endif

#endif
