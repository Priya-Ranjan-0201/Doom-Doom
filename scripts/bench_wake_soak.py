"""Measure wake-word positive trigger rate & false triggers across a negative media corpus."""

from __future__ import annotations

from doom.audio.wake import match_wake_or_stop

POSITIVE_WAKE: list[str] = [
    "DOOM DOOM",
    "Open DOOM DOOM",
    "Hey DOOM DOOM open YouTube",
    "doom doom kholo",
    "डूम डूम",
    "हे डूम डूम",
    "ओपन डूम डूम",
]

POSITIVE_STOP: list[str] = [
    "DOOM DOOM stop",
    "DOOM DOOM ruko",
    "stop doom doom",
    "डूम डूम रुको",
    "डूम डूम बंद करो",
]

NEGATIVE_CORPUS: list[str] = [
    "doom is a classic video game from 1993",
    "the doomsday clock moved closer",
    "clean up the room before dinner",
    "flowers bloom in the morning",
    "this project feels doomed",
    "turn on the zoom meeting now",
    "aaj mausam bahut accha hai",
    "please pass me the broom",
    "did you hear the loud boom outside",
    "open YouTube and watch a movie",
    "check my email inbox",
    "how much battery is left",
    "remember to buy milk and bread",
    "play some calm music on Spotify",
    "that movie trailer sounded dramatic",
    "what is the weather in Delhi today",
    "scroll down to the bottom of the page",
    "close this browser tab please",
    "type hello world in notepad",
    "the gloom in the sky looks like rain",
]


def main() -> int:
    wake_hits = sum(1 for t in POSITIVE_WAKE if match_wake_or_stop(t) == "wake")
    stop_hits = sum(1 for t in POSITIVE_STOP if match_wake_or_stop(t) == "stop")
    false_triggers = [t for t in NEGATIVE_CORPUS if match_wake_or_stop(t) is not None]
    print(f"positive wake: {wake_hits}/{len(POSITIVE_WAKE)} ({100*wake_hits/len(POSITIVE_WAKE):.1f}%)")
    print(f"positive stop: {stop_hits}/{len(POSITIVE_STOP)} ({100*stop_hits/len(POSITIVE_STOP):.1f}%)")
    print(f"false triggers: {len(false_triggers)}/{len(NEGATIVE_CORPUS)} ({100*len(false_triggers)/len(NEGATIVE_CORPUS):.1f}%)")
    for ft in false_triggers:
        print("  FALSE:", repr(ft))
    return 0 if (wake_hits == len(POSITIVE_WAKE) and stop_hits == len(POSITIVE_STOP) and not false_triggers) else 1


if __name__ == "__main__":
    raise SystemExit(main())
