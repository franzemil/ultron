/*
 * state_machine — the ultron two-stage interaction machine (v1, spec 007).
 *
 * Pure C99, no Arduino dependency: the same translation unit is compiled into
 * the XIAO firmware and the host test harness, so the transition table proven
 * on the host is literally the firmware's table.
 *
 * States and transitions:
 *
 *   WAKE_LISTEN -- wake >= wake_threshold + margin --> LISTENING (emit WAKE)
 *   WAKE_LISTEN -- below threshold ------------------> WAKE_LISTEN (silent)
 *   LISTENING   -- command gate met -----------------> WAKE_LISTEN (emit CMD)
 *   LISTENING   -- wake wins its window -------------> LISTENING (refresh once)
 *   LISTENING   -- window elapsed -------------------> WAKE_LISTEN (emit TIMEOUT)
 *
 * There is no audio playback in v1, so there is no CONFIRMING state and no
 * playback-overlap discard: a wake opens the command window immediately.
 *
 * Event text formatting lives here so the contract lines the host test asserts
 * are byte-identical to the ones the device prints.
 */

#ifndef ULTRON_STATE_MACHINE_H
#define ULTRON_STATE_MACHINE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Sized for the registry cap (13 classes) with slack; the trained subset is 4. */
#define ULTRON_MAX_CLASSES 24
#define ULTRON_MAX_COMMANDS 12

typedef struct {
  int class_index;      /* index in the frozen class order */
  const char *id;       /* registry id, e.g. "lb" (EVT CMD id=…) */
  float threshold;      /* model/thresholds.json → commands.<id>.threshold */
  float margin;         /* model/thresholds.json → commands.<id>.margin */
} ultron_cmd_gate;

typedef struct {
  int n_classes;
  const char *const *class_names; /* frozen class order (wake noise lb la …) */
  int wake_class;
  float wake_threshold;
  float wake_margin;
  int n_commands;
  const ultron_cmd_gate *commands;
  uint32_t window_ms; /* command window in ms */
} ultron_sm_config;

typedef enum {
  ULTRON_EVT_WAKE = 0,
  ULTRON_EVT_CMD,
  ULTRON_EVT_TIMEOUT,
  ULTRON_EVT_ERROR
} ultron_event_type;

typedef struct {
  ultron_event_type type;
  int class_index;        /* CMD: winning class */
  const char *cmd_id;     /* CMD: registry id */
  float conf;             /* WAKE / CMD: winning score */
  uint32_t t_ms;          /* ms since boot (ignored for ERROR) */
  const char *error_code; /* ERROR: e.g. MIC_INIT_FAILED */
} ultron_event;

typedef void (*ultron_emit_fn)(const ultron_event *evt, void *user);

typedef enum {
  ULTRON_SM_WAKE_LISTEN = 0,
  ULTRON_SM_LISTENING
} ultron_state;

typedef struct {
  const ultron_sm_config *cfg;
  ultron_state state;
  uint32_t window_start_ms; /* command window timer origin */
  bool window_refreshed;    /* at most one refresh per window */
  uint8_t wake_hits;        /* consecutive windows that passed the wake gate */
  ultron_emit_fn emit;
  void *emit_user;
  uint32_t windows_seen;    /* DBG counter: classified windows processed */
} ultron_sm;

void ultron_sm_init(ultron_sm *sm, const ultron_sm_config *cfg, ultron_emit_fn emit,
                    void *user);

/* Advance the machine with one classified window.
 *   scores          : n_classes probabilities (softmax output of the model)
 *   window_start_ms : capture time of the first frame in the window
 *   now_ms          : time the scores became available
 * Returns the state after the update. */
ultron_state ultron_sm_update(ultron_sm *sm, const float *scores, uint32_t window_start_ms,
                              uint32_t now_ms);

/* Emit helper for non-state-machine errors (boot failures) — same formatting. */
void ultron_sm_emit_error(ultron_sm *sm, const char *code);

/* Format one event as its serial line. Returns characters written (excluding
 * the NUL), or 0 if the buffer is too small. Lines never carry a newline. */
size_t ultron_sm_format_event(const ultron_event *evt, char *buf, size_t n);

/* Format the prediction line body (no trailing newline):
 *   "DBG pred=<class> conf=<f> state=<state> t_ms=<ms>" */
size_t ultron_sm_format_pred(const ultron_sm *sm, const float *scores, const char *state_name,
                             uint32_t t_ms, char *buf, size_t n);

const char *ultron_sm_state_name(ultron_state st);

#ifdef __cplusplus
}
#endif

#endif /* ULTRON_STATE_MACHINE_H */
