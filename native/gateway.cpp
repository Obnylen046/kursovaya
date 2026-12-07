#include "gateway.h"

#include <cstring>

namespace {

void emit(const GwRule &rule, uint8_t status, GwDecision &decision) {
    if (!rule.has_frame || rule.frame.identifier > 0x7FF || rule.frame.length > 8) {
        decision.status = GW_UNMAPPED;
        return;
    }
    decision.status = status;
    decision.has_frame = 1;
    decision.frame = rule.frame;
}

}  // namespace

void gw_receive(const GwRule *rules, uint16_t count, GwState *state,
                uint8_t enabled_signals, uint8_t stateful, uint16_t timeout_ms,
                uint8_t factory_selected, const uint8_t *packet,
                uint16_t length, uint64_t at_ms, GwDecision *decision) {
    *decision = {};
    if (length < 4 || length > 257 || packet[1] != length - 2) {
        decision->status = GW_INVALID_LENGTH;
        return;
    }
    uint8_t xor_sum = 0;
    for (uint16_t i = 0; i < length; ++i) xor_sum ^= packet[i];
    if (xor_sum != 0) {
        decision->status = GW_INVALID_XOR;
        return;
    }

    const GwRule *matched = nullptr;
    for (uint16_t i = 0; i < count; ++i) {
        const auto &rule = rules[i];
        if (rule.length == length && std::memcmp(rule.packet, packet, length) == 0) {
            matched = &rule;
            break;
        }
    }
    if (!matched || matched->signal < GW_POWER || matched->signal > GW_CONFIRM) {
        decision->status = GW_UNKNOWN_PACKET;
        return;
    }

    const auto &rule = *matched;
    decision->signal = rule.signal;
    decision->value = rule.value;
    if (rule.signal == GW_POWER) {
        state->powered = rule.value != GW_OFF;
        if (!state->powered) state->menu_until_ms = 0;
        emit(rule, GW_POWER_STATE, *decision);
        return;
    }
    if (factory_selected) {
        decision->status = GW_FACTORY_BRANCH;
        return;
    }
    if (!(enabled_signals & (1u << rule.signal))) {
        decision->status = GW_DISABLED;
        return;
    }
    if (rule.signal == GW_MENU && rule.value == GW_RELEASE) {
        state->menu_until_ms = 0;
    } else if (rule.signal == GW_MENU && rule.value == GW_HOLD && at_ms < state->menu_until_ms) {
        state->menu_until_ms = at_ms + timeout_ms;
    }
    if (rule.value != GW_PRESS) {
        decision->status = GW_BUTTON_PHASE;
        return;
    }
    if (stateful && !state->powered) {
        decision->status = GW_POWER_OFF;
        return;
    }
    if (stateful && rule.signal == GW_MENU) {
        if (at_ms < state->menu_until_ms) {
            decision->status = GW_REPEAT;
            return;
        }
        state->menu_until_ms = at_ms + timeout_ms;
    }
    emit(rule, GW_SENT, *decision);
}
