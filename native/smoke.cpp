#include "gateway.h"

#include <cassert>

int main() {
    constexpr GwRule rules[] = {
        {6, {0x80, 0x04, 0xBF, 0x11, 0x01, 0x2B}, GW_POWER, GW_ACCESSORY, 1, {0x6A1, 1, {1}}},
        {6, {0xF0, 0x04, 0xFF, 0x48, 0x34, 0x77}, GW_MENU, GW_PRESS, 1, {0x6A3, 1, {1}}},
        {6, {0xF0, 0x04, 0xFF, 0x48, 0xB4, 0xF7}, GW_MENU, GW_RELEASE, 0, {}},
    };
    constexpr uint8_t damaged[] = {0xF0, 0x04, 0xFF, 0x48, 0x34, 0};
    GwState state{};
    GwDecision result{};
    auto receive = [&](const uint8_t *packet, uint64_t time, bool factory = false) {
        gw_receive(rules, 3, &state, 1u << GW_MENU, true, 200, factory, packet, 6, time, &result);
    };
    receive(rules[1].packet, 0);
    assert(result.status == GW_POWER_OFF && !result.has_frame);
    receive(rules[0].packet, 10);
    assert(result.status == GW_POWER_STATE && result.has_frame);
    receive(rules[1].packet, 20);
    assert(result.status == GW_SENT && result.has_frame);
    assert(result.frame.identifier == 0x6A3 && result.frame.length == 1 && result.frame.data[0] == 1);
    receive(rules[1].packet, 30);
    assert(result.status == GW_REPEAT && !result.has_frame);
    receive(rules[2].packet, 40);
    assert(result.status == GW_BUTTON_PHASE && !result.has_frame);
    receive(damaged, 50);
    assert(result.status == GW_INVALID_XOR && !result.has_frame);
    receive(rules[1].packet, 60, true);
    assert(result.status == GW_FACTORY_BRANCH && !result.has_frame);
    receive(rules[1].packet, 70);
    assert(result.status == GW_SENT && result.has_frame);
}
