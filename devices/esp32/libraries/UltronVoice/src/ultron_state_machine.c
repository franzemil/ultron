/*
 * state_machine — implementation (v1, spec 007).
 *
 * Pure C99. No Arduino, no allocation, no I/O: the caller owns the clock, the
 * scores and the event sink. See state_machine.h for the transition table.
 */

#include "ultron_state_machine.h"

#include <stdio.h>
#include <string.h>

/* ── helpers ─────────────────────────────────────────────────────────────── */

static int argmax_scores(const float *scores, int n) {
  int best = 0;
  for (int i = 1; i < n; i++) {
    if (scores[i] > scores[best]) best = i;
  }
  return best;
}

static const ultron_cmd_gate *gate_for_class(const ultron_sm_config *cfg, int class_index) {
  for (int i = 0; i < cfg->n_commands; i++) {
    if (cfg->commands[i].class_index == class_index) return &cfg->commands[i];
  }
  return NULL;
}

static void emit(ultron_sm *sm, ultron_event *evt) {
  if (sm->emit != NULL) sm->emit(evt, sm->emit_user);
}

static void emit_timeout(ultron_sm *sm, uint32_t now_ms) {
  ultron_event evt;
  memset(&evt, 0, sizeof(evt));
  evt.type = ULTRON_EVT_TIMEOUT;
  evt.t_ms = now_ms;
  emit(sm, &evt);
  sm->state = ULTRON_SM_WAKE_LISTEN;
  sm->wake_hits = 0;
}

/* ── public API ──────────────────────────────────────────────────────────── */

void ultron_sm_init(ultron_sm *sm, const ultron_sm_config *cfg, ultron_emit_fn emit_fn,
                    void *user) {
  memset(sm, 0, sizeof(*sm));
  sm->cfg = cfg;
  sm->emit = emit_fn;
  sm->emit_user = user;
  sm->state = ULTRON_SM_WAKE_LISTEN;
}

void ultron_sm_emit_error(ultron_sm *sm, const char *code) {
  ultron_event evt;
  memset(&evt, 0, sizeof(evt));
  evt.type = ULTRON_EVT_ERROR;
  evt.error_code = code;
  emit(sm, &evt);
}

const char *ultron_sm_state_name(ultron_state st) {
  switch (st) {
    case ULTRON_SM_WAKE_LISTEN: return "WAKE_LISTEN";
    case ULTRON_SM_LISTENING: return "LISTENING";
  }
  return "?";
}

/* Consecutive wake-gate windows required before a wake is accepted. Two hops
 * (500 ms apart) suppress single-window false positives while staying inside
 * the wake response budget. */
#define ULTRON_WAKE_HITS_REQUIRED 2

ultron_state ultron_sm_update(ultron_sm *sm, const float *scores, uint32_t window_start_ms,
                              uint32_t now_ms) {
  (void)window_start_ms; /* kept for the contract; v1 decisions are score-only */
  const ultron_sm_config *cfg = sm->cfg;
  if (cfg == NULL || scores == NULL) return sm->state;

  sm->windows_seen++;

  const int winner = argmax_scores(scores, cfg->n_classes);
  float runner_up = 0.0f;
  for (int i = 0; i < cfg->n_classes; i++) {
    if (i != winner && scores[i] > runner_up) runner_up = scores[i];
  }

  const bool wake_gate =
      winner == cfg->wake_class && scores[cfg->wake_class] >= cfg->wake_threshold &&
      (scores[cfg->wake_class] - runner_up) >= cfg->wake_margin;

  if (sm->state == ULTRON_SM_WAKE_LISTEN) {
    if (!wake_gate) {
      sm->wake_hits = 0;
      return sm->state;
    }
    if (++sm->wake_hits < ULTRON_WAKE_HITS_REQUIRED) {
      return sm->state; /* need a second consecutive window */
    }
    sm->wake_hits = 0;
    {
      ultron_event evt;
      memset(&evt, 0, sizeof(evt));
      evt.type = ULTRON_EVT_WAKE;
      evt.class_index = cfg->wake_class;
      evt.conf = scores[cfg->wake_class];
      evt.t_ms = now_ms;
      emit(sm, &evt);

      sm->state = ULTRON_SM_LISTENING;
      sm->window_start_ms = now_ms;
      sm->window_refreshed = false;
    }
    return sm->state;
  }

  /* ── LISTENING ─────────────────────────────────────────────────────────── */
  if (wake_gate) {
    if (!sm->window_refreshed) {
      sm->window_start_ms = now_ms;
      sm->window_refreshed = true;
    }
  } else {
    const ultron_cmd_gate *gate = gate_for_class(cfg, winner);
    if (gate != NULL) {
      if (scores[winner] >= gate->threshold &&
          (scores[winner] - runner_up) >= gate->margin) {
        ultron_event evt;
        memset(&evt, 0, sizeof(evt));
        evt.type = ULTRON_EVT_CMD;
        evt.class_index = winner;
        evt.cmd_id = gate->id;
        evt.conf = scores[winner];
        evt.t_ms = now_ms;
        emit(sm, &evt);
        sm->state = ULTRON_SM_WAKE_LISTEN;
        sm->wake_hits = 0;
        return sm->state;
      }
    }
  }

  /* Window elapsed → TIMEOUT, back to wake-listening. */
  if ((uint32_t)(now_ms - sm->window_start_ms) >= cfg->window_ms) {
    emit_timeout(sm, now_ms);
  }

  return sm->state;
}

/* ── contract formatting ─────────────────────────────────────────────────── */

size_t ultron_sm_format_event(const ultron_event *evt, char *buf, size_t n) {
  if (evt == NULL || buf == NULL || n == 0) return 0;
  int written = -1;
  switch (evt->type) {
    case ULTRON_EVT_WAKE:
      written = snprintf(buf, n, "EVT WAKE conf=%.2f t_ms=%lu", (double)evt->conf,
                         (unsigned long)evt->t_ms);
      break;
    case ULTRON_EVT_CMD:
      written = snprintf(buf, n, "EVT CMD id=%s conf=%.2f t_ms=%lu",
                         evt->cmd_id != NULL ? evt->cmd_id : "?", (double)evt->conf,
                         (unsigned long)evt->t_ms);
      break;
    case ULTRON_EVT_TIMEOUT:
      written = snprintf(buf, n, "EVT TIMEOUT t_ms=%lu", (unsigned long)evt->t_ms);
      break;
    case ULTRON_EVT_ERROR:
      written = snprintf(buf, n, "EVT ERROR code=%s",
                         evt->error_code != NULL ? evt->error_code : "UNKNOWN");
      break;
  }
  if (written < 0) {
    buf[0] = '\0';
    return 0;
  }
  if ((size_t)written >= n) {
    buf[n - 1] = '\0';
    return 0;
  }
  return (size_t)written;
}

size_t ultron_sm_format_pred(const ultron_sm *sm, const float *scores, const char *state_name,
                             uint32_t t_ms, char *buf, size_t n) {
  if (sm == NULL || sm->cfg == NULL || scores == NULL || buf == NULL || n == 0) return 0;
  const ultron_sm_config *cfg = sm->cfg;
  const int winner = argmax_scores(scores, cfg->n_classes);
  const char *name = (winner < cfg->n_classes && cfg->class_names != NULL)
                         ? cfg->class_names[winner]
                         : "?";
  int written = snprintf(buf, n, "DBG pred=%s conf=%.4f state=%s t_ms=%lu", name,
                         (double)scores[winner], state_name != NULL ? state_name : "?",
                         (unsigned long)t_ms);
  if (written < 0) {
    buf[0] = '\0';
    return 0;
  }
  if ((size_t)written >= n) {
    buf[n - 1] = '\0';
    return 0;
  }
  return (size_t)written;
}
