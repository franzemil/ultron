"""Selectable feature/model profiles for `ultron train --profile`."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    name: str
    feature: str      # mfcc | logmel | mfcc_delta
    coeffs: int       # model input coefficients
    base_coeffs: int  # MFCC coeffs before deltas (same as coeffs for mfcc/logmel)
    arch: str         # base | wide


PROFILES: dict[str, Profile] = {
    "mfcc13": Profile("mfcc13", "mfcc", 13, 13, "base"),
    "mfcc26": Profile("mfcc26", "mfcc", 26, 26, "base"),
    "logmel40": Profile("logmel40", "logmel", 40, 40, "base"),
    "mfcc_delta39": Profile("mfcc_delta39", "mfcc_delta", 39, 13, "base"),
    "conv3264": Profile("conv3264", "mfcc", 13, 13, "wide"),
}

DEFAULT_PROFILE = "mfcc13"


def get_profile(name: str) -> Profile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise ValueError(
            f"unknown profile '{name}'; choose one of {', '.join(PROFILES)}"
        ) from exc


def profile_from_checkpoint(ckpt: dict) -> Profile:
    name = ckpt.get("profile") or DEFAULT_PROFILE
    return get_profile(name)
