/*
 * ultron_cmdstate — the shared command state, in portable C99.
 *
 * Two writers feed it: the voice pipeline (EVT CMD from UltronVoice) and the
 * Bluetooth panel (an id written to the UART service). One state comes out.
 * Keeping it here, free of Arduino and BLE, means the arbitration rules —
 * exclusivity, cancel, pulses, auto-off — are testable on the host instead of
 * only observable in a car.
 *
 * Behaviours come from model/registry.json:
 *   steady            la lb lm        exclusive within the group
 *   blink_45s         gd gi           on for 45 s, then off
 *   blink_until_cancel p              stays until `cp`
 *   cancel            cp              clears p + gd + gi
 *   motor             lpb lpa         exclusive within the group (latched)
 *   pulse_2s/0.5s     a cc            momentary, never latches
 *
 * `off` is not a registry id: it is the panel's local "todo apagado".
 */

#ifndef ULTRON_CMDSTATE_H
#define ULTRON_CMDSTATE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
  ULTRON_CH_LA = 0,
  ULTRON_CH_LB,
  ULTRON_CH_LM,
  ULTRON_CH_GD,
  ULTRON_CH_GI,
  ULTRON_CH_P,
  ULTRON_CH_LPB,
  ULTRON_CH_LPA,
  ULTRON_CH_COUNT
} ultron_channel;

#define ULTRON_BLINK_MS 45000u
#define ULTRON_PULSE_A_MS 2000u
#define ULTRON_PULSE_CC_MS 500u

typedef struct {
  /* Deadline (ms, millis() clock) at which a channel turns itself off.
   * 0 = no pending deadline. */
  uint32_t off_at_ms[ULTRON_CH_COUNT];
  uint32_t pulse_a_until_ms;
  uint32_t pulse_cc_until_ms;
  /* Last applied id, for the notify line: "la", "lb", … or "off". */
  char active[4];
} ultron_cmdstate;

void ultron_cmdstate_init(ultron_cmdstate *s);

/* Apply one command id. Returns true when the channel tuple changed, which is
 * the caller's cue to notify. Unknown ids and empty strings return false. */
bool ultron_cmdstate_apply(ultron_cmdstate *s, const char *id, uint32_t now_ms);

/* Expire blink/pulse deadlines. Returns true when something changed. */
bool ultron_cmdstate_tick(ultron_cmdstate *s, uint32_t now_ms);

bool ultron_cmdstate_on(const ultron_cmdstate *s, ultron_channel ch);
bool ultron_cmdstate_pulsing(const ultron_cmdstate *s, bool is_a, uint32_t now_ms);

/* "la" | "lb" | "lm" | "gd" | "gi" | "p" | "lpb" | "lpa" | "off" */
const char *ultron_cmdstate_active(const ultron_cmdstate *s);

#ifdef __cplusplus
}
#endif

#endif /* ULTRON_CMDSTATE_H */
