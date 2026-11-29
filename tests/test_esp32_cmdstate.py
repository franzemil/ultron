"""Host tests for the shared command state (ultron_cmdstate.c).

Same trick as tests/test_esp32_features.py: compile the exact C that runs on the
device with the host compiler, then exercise it. The arbitration rules
(exclusivity, cancel, blink expiry, pulses) are the part most likely to be wrong
and the hardest to notice in a car, so they are pinned here.
"""
from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "devices/esp32/ultron_voice"

HARNESS = textwrap.dedent(
    r"""
    #include <assert.h>
    #include <stdio.h>
    #include <string.h>
    #include "ultron_cmdstate.h"

    static ultron_cmdstate s;

    static void expect_active(const char *want) {
      if (strcmp(ultron_cmdstate_active(&s), want) != 0) {
        printf("active=%s want=%s\n", ultron_cmdstate_active(&s), want);
        assert(0);
      }
    }

    int main(void) {
      ultron_cmdstate_init(&s);
      expect_active("off");
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LA));

      /* steady + exclusivity inside lights */
      assert(ultron_cmdstate_apply(&s, "la", 0));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LA));
      expect_active("la");
      assert(ultron_cmdstate_apply(&s, "lb", 0));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LB));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LA));
      expect_active("lb");
      assert(ultron_cmdstate_apply(&s, "lm", 0));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LM));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LB));

      /* tapping the active one clears it */
      assert(ultron_cmdstate_apply(&s, "lm", 0));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LM));
      expect_active("off");

      /* motor is a different group: lights and wipers coexist */
      assert(ultron_cmdstate_apply(&s, "la", 0));
      assert(ultron_cmdstate_apply(&s, "lpa", 0));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LA));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LPA));
      assert(ultron_cmdstate_apply(&s, "lpb", 0));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LPA));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LPB));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LA));

      /* blink auto-off at 45 s, not before */
      assert(ultron_cmdstate_apply(&s, "gd", 1000));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_GD));
      assert(!ultron_cmdstate_tick(&s, 1000 + ULTRON_BLINK_MS - 1));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_GD));
      assert(ultron_cmdstate_tick(&s, 1000 + ULTRON_BLINK_MS));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_GD));

      /* parqueo lasts until cancel */
      assert(ultron_cmdstate_apply(&s, "gi", 2000));
      assert(ultron_cmdstate_apply(&s, "p", 2000));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_GI));
      assert(ultron_cmdstate_on(&s, ULTRON_CH_P));
      assert(ultron_cmdstate_apply(&s, "cp", 2000));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_GI));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_P));
      /* cancel does not touch the lights */
      assert(ultron_cmdstate_on(&s, ULTRON_CH_LA));

      /* pulses never latch */
      assert(ultron_cmdstate_apply(&s, "a", 5000));
      assert(ultron_cmdstate_pulsing(&s, true, 5000));
      assert(ultron_cmdstate_pulsing(&s, true, 5000 + ULTRON_PULSE_A_MS - 1));
      assert(!ultron_cmdstate_pulsing(&s, true, 5000 + ULTRON_PULSE_A_MS));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LA) == 0); /* unchanged */

      /* off clears everything */
      assert(ultron_cmdstate_apply(&s, "off", 6000));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LA));
      assert(!ultron_cmdstate_on(&s, ULTRON_CH_LPB));
      expect_active("off");

      /* unknown ids are ignored, not fatal */
      assert(!ultron_cmdstate_apply(&s, "zz", 7000));
      assert(!ultron_cmdstate_apply(&s, "", 7000));

      printf("ok\n");
      return 0;
    }
    """
)


@pytest.mark.skipif(shutil.which("cc") is None, reason="no host C compiler")
def test_cmdstate_arbitration(tmp_path: Path) -> None:
    (tmp_path / "t.c").write_text(HARNESS)
    exe = tmp_path / "t"
    subprocess.run(
        ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
         "-I", str(SRC), str(tmp_path / "t.c"), str(SRC / "ultron_cmdstate.c"),
         "-o", str(exe)],
        check=True,
    )
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert "ok" in out.stdout
