/*
 * ble_client — the XIAO side of the link to the relay board.
 *
 * The voice board is a BLE *central*: it scans for the SuperMini, connects, and
 * writes the same ids the phone writes. It never advertises anymore, so there
 * is exactly one peripheral in the car and one owner of the command state.
 *
 * All of it runs in its own task. A blocking scan on the inference loop would
 * cost the wake word: `voice.poll()` must keep running every few milliseconds,
 * while a scan can take seconds. `send()` is therefore just a queue push.
 */

#ifndef ULTRON_BLE_CLIENT_H
#define ULTRON_BLE_CLIENT_H

#include <Arduino.h>

namespace ultron {
namespace blec {

/* Start the background task. Returns false if the radio will not come up. */
bool begin(const char *target_name);

bool connected();

/* Queue a command id ("la", "off", …). Sent as soon as the link is up; while
 * disconnected only the most recent one is kept, which is what a human expects
 * from a stale press. */
void send(const char *id);

}  // namespace blec
}  // namespace ultron

#endif /* ULTRON_BLE_CLIENT_H */
