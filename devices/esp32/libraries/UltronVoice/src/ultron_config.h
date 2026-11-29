/*
 * config.h — GENERATED FILE, DO NOT EDIT.
 *
 * Source of truth: model/thresholds.json (spec 002 Q-006) + model/registry.json
 * (spec 001 T3), rendered by `uv run ultron esp32 config` for spec 003 T12.
 * Re-render after any threshold/registry change:
 *
 *     uv run ultron esp32 config
 *
 * CI guard: tests/test_esp32_config.py re-renders and fails on drift.
 *
 * config sha256 : a56a244652540a4b75e7ae460811c9cd2eb759e8914dddac1502ba49e09da2e5
 * library version: 0.2.2  (library.properties, bumped by gen_esp32_library.py)
 * class order   : wake noise lm lb la gd gi
 * order source  : build/labels.json (export artifact)
 * window        : 5.0 s
 */

#ifndef ULTRON_CONFIG_H
#define ULTRON_CONFIG_H

#define ULTRON_CONFIG_SHA256 "a56a244652540a4b75e7ae460811c9cd2eb759e8914dddac1502ba49e09da2e5"
#define ULTRON_LIBRARY_VERSION "0.2.2"
#define ULTRON_CLASS_ORDER_SOURCE "build/labels.json (export artifact)"

/* Frozen class order — the model's output index mapping (spec 002 TD-012). */
#define ULTRON_NUM_CLASSES 7
static const char *const ULTRON_CLASS_NAMES[ULTRON_NUM_CLASSES] = {"wake", "noise", "lm", "lb", "la", "gd", "gi"};

/* Wake stage (FR-001: wake >= threshold + margin). */
#define ULTRON_WAKE_CLASS 0
#define ULTRON_NOISE_CLASS 1
#define ULTRON_WAKE_THRESHOLD 0.95f
#define ULTRON_WAKE_MARGIN 0.2f

/* Command window (FR-002 / FR-004): 5 s, milliseconds on device. */
#define ULTRON_WINDOW_MS 5000u

/* Trained command subset (spec 002 TD-012) — 5 command(s). */
#define ULTRON_NUM_COMMANDS 5
static const struct {
  const char *id;      /* registry id — EVT CMD id=<id>          */
  const char *sigla;   /* Actuation Behavior Contract sigla      */
  int class_index;     /* index in the frozen class order        */
  float threshold;     /* model/thresholds.json commands.<id>    */
  float margin;        /* model/thresholds.json commands.<id>    */
  const char *behavior; /* registry enum (T15 consumes)         */
  const char *channels; /* registry channel list (T15 consumes) */
} ULTRON_COMMANDS[ULTRON_NUM_COMMANDS] = {
    {
        "gd",
        "GD",
        5,
        0.95f,
        0.2f,
        "blink_45s",
        "gd",
    },
    {
        "gi",
        "GI",
        6,
        0.95f,
        0.2f,
        "blink_45s",
        "gi",
    },
    {
        "la",
        "LA",
        4,
        0.95f,
        0.2f,
        "steady",
        "la,lb,lm",
    },
    {
        "lb",
        "LB",
        3,
        0.95f,
        0.2f,
        "steady",
        "lb",
    },
    {
        "lm",
        "LM",
        2,
        0.95f,
        0.2f,
        "steady",
        "lm",
    },
};

#endif /* ULTRON_CONFIG_H */
