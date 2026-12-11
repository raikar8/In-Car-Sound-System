"""Virtual channel bed and fold-down rules.

The spatial renderer always produces the fixed BED. Each bed channel plays on its own
group if that group has modules; otherwise it folds down into neighbouring groups.
Headrest channels (HR_<seat>_<L|R>) are only rendered for headrest groups that are
present: their content is derived from the rest of the bed, so folding them back
would duplicate it.

The bed and fold-down follow common multichannel layouts and downmix practice
[ITU-R-BS775], [ITU-R-BS2051], [DolbyAtmosAuto]. See docs/references.md.
"""

from __future__ import annotations

from .issues import Issue

BED: tuple[str, ...] = ("FL", "FR", "C", "LFE", "SL", "SR", "BL", "BR", "TFL", "TFR", "TBL", "TBR")

# For each channel, options in priority order. An option is used only if every target
# group in it is present. No recursion: targets are always real groups.
FoldOption = tuple[tuple[str, float], ...]
FOLD_RULES: dict[str, tuple[FoldOption, ...]] = {
    "FL": ((("C", -3.0),),),
    "FR": ((("C", -3.0),),),
    "C": ((("FL", -3.0), ("FR", -3.0)), (("FL", 0.0),), (("FR", 0.0),)),
    "LFE": ((("FL", -3.0), ("FR", -3.0)), (("C", 0.0),)),
    "SL": ((("BL", 0.0),), (("FL", -3.0),)),
    "SR": ((("BR", 0.0),), (("FR", -3.0),)),
    "BL": ((("SL", 0.0),), (("FL", -6.0),)),
    "BR": ((("SR", 0.0),), (("FR", -6.0),)),
    "TFL": ((("SL", -3.0),), (("BL", -3.0),), (("FL", -3.0),)),
    "TFR": ((("SR", -3.0),), (("BR", -3.0),), (("FR", -3.0),)),
    "TBL": ((("BL", -3.0),), (("SL", -3.0),), (("FL", -6.0),)),
    "TBR": ((("BR", -3.0),), (("SR", -3.0),), (("FR", -6.0),)),
}

Route = tuple[tuple[str, float], ...]


def is_headrest(channel: str) -> bool:
    return channel.startswith("HR_")


def virtual_channels(present_groups: set[str]) -> list[str]:
    headrests = sorted(g for g in present_groups if is_headrest(g))
    return list(BED) + headrests


def resolve_routing(present_groups: set[str]) -> tuple[dict[str, Route], list[str], list[Issue]]:
    """Map every virtual channel to the groups that play it.

    Returns (routing, dropped_channels, issues).
    """
    routing: dict[str, Route] = {}
    dropped: list[str] = []
    issues: list[Issue] = []

    for ch in virtual_channels(present_groups):
        if ch in present_groups:
            routing[ch] = ((ch, 0.0),)
            continue
        for option in FOLD_RULES.get(ch, ()):
            if all(target in present_groups for target, _ in option):
                routing[ch] = option
                targets = ", ".join(f"{t} {g:+.0f} dB" for t, g in option)
                issues.append(Issue("info", "fold-down", f"{ch} -> {targets}", ch))
                break
        else:
            dropped.append(ch)
            level = "error" if ch in ("FL", "FR", "C") else "warning"
            issues.append(Issue(level, "channel-dropped", f"no group can play {ch}", ch))
    return routing, dropped, issues
