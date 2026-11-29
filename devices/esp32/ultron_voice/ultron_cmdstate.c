/* ultron_cmdstate — implementation. See ultron_cmdstate.h. */

#include "ultron_cmdstate.h"

#include <string.h>

typedef enum {
  KIND_STEADY,   /* latches, exclusive inside its group */
  KIND_BLINK,    /* latches, auto-off after ULTRON_BLINK_MS     */
  KIND_UNTIL,    /* latches, cleared only by cancel             */
  KIND_MOTOR,    /* latches, exclusive inside its group         */
  KIND_PULSE,    /* momentary, never latches                    */
  KIND_CANCEL,   /* clears p + gd + gi                          */
  KIND_OFF       /* clears everything                           */
} cmd_kind;

typedef struct {
  const char *id;
  cmd_kind kind;
  int channel; /* -1 for pulse/cancel/off */
  int group;   /* 0 = none, 1 = lights, 2 = motor */
} cmd_def;

/* Order matters only for ULTRON_CH_* mapping; keep in sync with the enum. */
static const cmd_def kCommands[] = {
    {"la", KIND_STEADY, ULTRON_CH_LA, 1},
    {"lb", KIND_STEADY, ULTRON_CH_LB, 1},
    {"lm", KIND_STEADY, ULTRON_CH_LM, 1},
    {"gd", KIND_BLINK, ULTRON_CH_GD, 0},
    {"gi", KIND_BLINK, ULTRON_CH_GI, 0},
    {"p", KIND_UNTIL, ULTRON_CH_P, 0},
    {"lpb", KIND_MOTOR, ULTRON_CH_LPB, 2},
    {"lpa", KIND_MOTOR, ULTRON_CH_LPA, 2},
    {"cp", KIND_CANCEL, -1, 0},
    {"a", KIND_PULSE, -1, 0},
    {"cc", KIND_PULSE, -1, 0},
    {"off", KIND_OFF, -1, 0},
};

static const cmd_def *find(const char *id) {
  if (id == NULL) return NULL;
  for (size_t i = 0; i < sizeof(kCommands) / sizeof(kCommands[0]); i++) {
    if (strcmp(kCommands[i].id, id) == 0) return &kCommands[i];
  }
  return NULL;
}

static bool any_on(const ultron_cmdstate *s) {
  for (int i = 0; i < ULTRON_CH_COUNT; i++) {
    if (s->off_at_ms[i] != 0) return true;
  }
  /* A channel that latches forever uses off_at_ms == UINT32_MAX as "on". */
  return false;
}

void ultron_cmdstate_init(ultron_cmdstate *s) {
  if (s == NULL) return;
  memset(s, 0, sizeof(*s));
  memcpy(s->active, "off", 4);
}

bool ultron_cmdstate_on(const ultron_cmdstate *s, ultron_channel ch) {
  if (s == NULL || ch < 0 || ch >= ULTRON_CH_COUNT) return false;
  return s->off_at_ms[ch] != 0;
}

static void channel_set(ultron_cmdstate *s, int ch, uint32_t off_at) {
  if (ch < 0 || ch >= ULTRON_CH_COUNT) return;
  s->off_at_ms[ch] = off_at;
}

/* "on" is encoded as a non-zero deadline; UINT32_MAX means no deadline. */
static uint32_t deadline_for(cmd_kind kind, uint32_t now_ms) {
  if (kind == KIND_BLINK) return now_ms + ULTRON_BLINK_MS;
  return UINT32_MAX;
}

static void clear_all(ultron_cmdstate *s) {
  memset(s->off_at_ms, 0, sizeof(s->off_at_ms));
  s->pulse_a_until_ms = 0;
  s->pulse_cc_until_ms = 0;
  memcpy(s->active, "off", 4);
}

bool ultron_cmdstate_apply(ultron_cmdstate *s, const char *id, uint32_t now_ms) {
  if (s == NULL) return false;
  const cmd_def *def = find(id);
  if (def == NULL) return false;

  if (def->kind == KIND_OFF) {
    const bool changed = any_on(s);
    clear_all(s);
    return changed;
  }

  if (def->kind == KIND_CANCEL) {
    const bool changed = ultron_cmdstate_on(s, ULTRON_CH_P) ||
                         ultron_cmdstate_on(s, ULTRON_CH_GD) ||
                         ultron_cmdstate_on(s, ULTRON_CH_GI);
    channel_set(s, ULTRON_CH_P, 0);
    channel_set(s, ULTRON_CH_GD, 0);
    channel_set(s, ULTRON_CH_GI, 0);
    memcpy(s->active, "off", 4);
    return changed;
  }

  if (def->kind == KIND_PULSE) {
    if (strcmp(def->id, "a") == 0) {
      s->pulse_a_until_ms = now_ms + ULTRON_PULSE_A_MS;
    } else {
      s->pulse_cc_until_ms = now_ms + ULTRON_PULSE_CC_MS;
    }
    /* A pulse never changes the latch state, but the panel still wants to see
     * which button was pressed: report it without latching it. */
    memcpy(s->active, def->id, strlen(def->id) + 1);
    return true;
  }

  /* Latching command: tapping the active one turns it off. */
  if (ultron_cmdstate_on(s, (ultron_channel)def->channel)) {
    channel_set(s, def->channel, 0);
    if (strcmp(s->active, def->id) == 0) memcpy(s->active, "off", 4);
    return true;
  }

  /* Group exclusivity: lights clear lights, motor clears motor. */
  if (def->group != 0) {
    for (size_t i = 0; i < sizeof(kCommands) / sizeof(kCommands[0]); i++) {
      if (kCommands[i].group == def->group && kCommands[i].channel >= 0 &&
          kCommands[i].channel != def->channel) {
        channel_set(s, kCommands[i].channel, 0);
      }
    }
  }

  channel_set(s, def->channel, deadline_for(def->kind, now_ms));
  memcpy(s->active, def->id, strlen(def->id) + 1);
  return true;
}

bool ultron_cmdstate_tick(ultron_cmdstate *s, uint32_t now_ms) {
  if (s == NULL) return false;
  bool changed = false;
  for (int i = 0; i < ULTRON_CH_COUNT; i++) {
    const uint32_t off_at = s->off_at_ms[i];
    /* (int32_t) subtraction keeps the comparison safe across the 49-day wrap. */
    if (off_at != 0 && off_at != UINT32_MAX && (int32_t)(now_ms - off_at) >= 0) {
      s->off_at_ms[i] = 0;
      changed = true;
    }
  }
  if (s->pulse_a_until_ms != 0 && (int32_t)(now_ms - s->pulse_a_until_ms) >= 0) {
    s->pulse_a_until_ms = 0;
  }
  if (s->pulse_cc_until_ms != 0 && (int32_t)(now_ms - s->pulse_cc_until_ms) >= 0) {
    s->pulse_cc_until_ms = 0;
  }
  if (changed && !any_on(s)) memcpy(s->active, "off", 4);
  return changed;
}

bool ultron_cmdstate_pulsing(const ultron_cmdstate *s, bool is_a, uint32_t now_ms) {
  if (s == NULL) return false;
  const uint32_t until = is_a ? s->pulse_a_until_ms : s->pulse_cc_until_ms;
  return until != 0 && (int32_t)(now_ms - until) < 0;
}

const char *ultron_cmdstate_active(const ultron_cmdstate *s) {
  if (s == NULL) return "off";
  return s->active;
}
