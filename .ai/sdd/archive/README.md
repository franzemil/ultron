# Archive — previous ultron design

These specs are the **historical record** of the milestone design that was active until
2026-11-27. On that date the owner reduced the product to a single three-step pipeline
(collect batch audio → train → export to the UltronVoice Arduino library).

They are kept for:

- FR/NFR/US/D/Q numbering (IDs are global and never renumbered);
- the rationale behind the pipeline pieces that survived (shared C MFCC, PyTorch model, int8
  export, UltronVoice library);
- rejected/withdrawn scope (relays, audio feedback, companion board, synthetic data,
  augmentation, benchmark, Edge Impulse, Orange Pi).

**Do not implement from these specs.** The active spec is
[`007-simple-pipeline`](../specs/007-simple-pipeline/), and the current product plan is
[`PLAN.md`](../PLAN.md).

Relative links between archived specs (`../002-can-think/`, …) still resolve inside this folder.
Links that pointed above `../../` (PLAN, steering docs) are intentionally left as historical text
and may not resolve.
