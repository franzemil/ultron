/* features_core — implementation. See features_core.h. */

#include "ultron_features_core.h"

#include <math.h>

/* The shared C MFCC library (spec 001) is vendored beside this file as mfcc.c /
 * mfcc.h — byte-identical to dsp/mfcc.c, enforced by scripts/sync_ultronvoice.py and
 * tests/test_esp32_config.py. A library must be self-contained (arduino-cli cannot
 * reach outside a library's src/), and arduino-cli compiles mfcc.c as its own unit
 * inside the library, so the symbols link normally from here. */

double ultron_window_mean(const int16_t *samples, size_t n) {
  if (samples == NULL || n == 0) return 0.0;
  double sum = 0.0;
  for (size_t i = 0; i < n; i++) {
    sum += (double)samples[i];
  }
  return sum / (double)n;
}

void ultron_dc_correct(const int16_t *in, size_t n, double mean, int16_t *out) {
  if (in == NULL || out == NULL) return;
  for (size_t i = 0; i < n; i++) {
    /* nearbyint() honours the default FE_TONEAREST mode = round half to even,
     * which is what numpy.rint does in the host pipeline. */
    double v = nearbyint((double)in[i] - mean);
    if (v > 32767.0) v = 32767.0;
    if (v < -32768.0) v = -32768.0;
    out[i] = (int16_t)v;
  }
}

#if ULTRON_FEATURE_KIND == 2
/* Delta profile scratch: 100 x 13 base MFCC frames (5.2 KB, static). */
static float s_base[ULTRON_WINDOW_FRAMES * ULTRON_MFCC_BASE_COEFFS];
#endif

int ultron_frame_features(const mfcc_ctx_t *ctx, const int16_t *frame, float *out) {
  if (ctx == NULL || frame == NULL || out == NULL) return -1;
#if ULTRON_FEATURE_KIND == 1
  return mfcc_compute_logmel(ctx, frame, out);
#else
  return mfcc_compute_n(ctx, frame, out, ULTRON_MFCC_BASE_COEFFS);
#endif
}

int ultron_window_to_mfcc(const mfcc_ctx_t *ctx, const int16_t *window, size_t window_len,
                          float *out) {
  if (ctx == NULL || window == NULL || out == NULL) return -1;
  if (window_len < ULTRON_WINDOW_SAMPLES) return -2;

  const double mean = ultron_window_mean(window, ULTRON_WINDOW_SAMPLES);
  int16_t frame[ULTRON_FRAME_SAMPLES]; /* 640 B — stack, re-used for all frames */

  for (size_t f = 0; f < ULTRON_WINDOW_FRAMES; f++) {
    ultron_dc_correct(window + f * ULTRON_FRAME_SAMPLES, ULTRON_FRAME_SAMPLES, mean, frame);
#if ULTRON_FEATURE_KIND == 1
    if (mfcc_compute_logmel(ctx, frame, out + f * ULTRON_NUM_COEFFS) != 0) return -3;
#elif ULTRON_FEATURE_KIND == 2
    if (mfcc_compute_n(ctx, frame, s_base + f * ULTRON_MFCC_BASE_COEFFS,
                       ULTRON_MFCC_BASE_COEFFS) != 0) return -3;
#else
    if (mfcc_compute_n(ctx, frame, out + f * ULTRON_NUM_COEFFS,
                       ULTRON_MFCC_BASE_COEFFS) != 0) return -3;
#endif
  }

#if ULTRON_FEATURE_KIND == 2
  /* Delta + delta-delta (N=2), edges clamped. Must match features.py. */
  const int base = ULTRON_MFCC_BASE_COEFFS;
  const float denom = 10.0f; /* 2 * (1^2 + 2^2) */
  static float s_delta[ULTRON_WINDOW_FRAMES * ULTRON_MFCC_BASE_COEFFS];
  for (int t = 0; t < ULTRON_WINDOW_FRAMES; t++) {
    for (int k = 0; k < base; k++) {
      float acc = 0.0f;
      for (int d = 1; d <= 2; d++) {
        const int prev = t - d < 0 ? 0 : t - d;
        const int next = t + d >= ULTRON_WINDOW_FRAMES ? ULTRON_WINDOW_FRAMES - 1 : t + d;
        acc += (float)d * (s_base[next * base + k] - s_base[prev * base + k]);
      }
      s_delta[t * base + k] = acc / denom;
    }
  }
  for (int t = 0; t < ULTRON_WINDOW_FRAMES; t++) {
    for (int k = 0; k < base; k++) {
      float acc = 0.0f;
      for (int d = 1; d <= 2; d++) {
        const int prev = t - d < 0 ? 0 : t - d;
        const int next = t + d >= ULTRON_WINDOW_FRAMES ? ULTRON_WINDOW_FRAMES - 1 : t + d;
        acc += (float)d * (s_delta[next * base + k] - s_delta[prev * base + k]);
      }
      const int o = t * ULTRON_NUM_COEFFS;
      out[o + k] = s_base[t * base + k];
      out[o + base + k] = s_delta[t * base + k];
      out[o + 2 * base + k] = acc / denom;
    }
  }
#endif
  return 0;
}

void ultron_quantize_int8(const float *src, size_t n, float scale, int zero_point, int8_t *dst) {
  if (src == NULL || dst == NULL) return;
  if (!(scale > 0.0f)) { /* a broken scale must not silently emit garbage */
    for (size_t i = 0; i < n; i++) dst[i] = 0;
    return;
  }
  for (size_t i = 0; i < n; i++) {
    double q = nearbyint((double)src[i] / (double)scale) + (double)zero_point;
    if (q > 127.0) q = 127.0;
    if (q < -128.0) q = -128.0;
    dst[i] = (int8_t)q;
  }
}

void ultron_transpose_int8_nwc_to_ncw(const int8_t *nwc, int8_t *ncw, int frames, int coeffs) {
  if (nwc == NULL || ncw == NULL || frames <= 0 || coeffs <= 0) return;
  for (int f = 0; f < frames; f++) {
    for (int c = 0; c < coeffs; c++) {
      /* src index f*coeffs + c (frame-major) → dst index c*frames + f */
      ncw[c * frames + f] = nwc[f * coeffs + c];
    }
  }
}
