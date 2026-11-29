/*
 * ble_uart — Nordic UART Service transport for the Herbie panel.
 *
 * Lives in the sketch folder, not the library: the library stays portable C/C++
 * with no radio dependency (spec 007's "library emits events only" rule). This
 * is application plumbing: one characteristic in, one out, and a queue.
 *
 *   phone → RX  6E400002-…   "la\n" / "off\n"
 *   board → TX  6E400003-…   "la"   (notify, no terminator)
 *
 * NimBLE callbacks run on the BLE task, so they never touch sketch state: they
 * push the id onto a FreeRTOS queue that loop() drains.
 */

#ifndef ULTRON_BLE_UART_H
#define ULTRON_BLE_UART_H

#include <Arduino.h>

namespace ultron {
namespace ble {

/* Start advertising as `name` on the NUS UUIDs. False if the radio will not
 * come up — the caller must fail loud (no silent deaf-and-mute board). */
bool begin(const char *name);

bool connected();

/* Drain one pending command id. Returns false when the queue is empty. */
bool poll(char *out, size_t out_len);

/* Push the active id to the phone. No-op when nobody is subscribed. */
void notify(const char *id);

}  // namespace ble
}  // namespace ultron

#endif /* ULTRON_BLE_UART_H */
