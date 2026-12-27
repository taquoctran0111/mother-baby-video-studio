import math
import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str


def validate_cues(cues: Sequence[SubtitleCue], duration_ms: int) -> None:
    if duration_ms <= 0:
        raise ValueError("Audio duration must be positive")
    previous_end = 0
    for cue in cues:
        if not cue.text.strip():
            raise ValueError("Subtitle text must not be blank")
        if cue.start_ms < previous_end or cue.end_ms <= cue.start_ms or cue.end_ms > duration_ms:
            raise ValueError("Subtitle timestamps must be ordered and within the audio duration")
        previous_end = cue.end_ms


def subtitles_from_alignment(
    text: str,
    characters: Sequence[str],
    starts: Sequence[float],
    ends: Sequence[float],
    duration_ms: int,
    max_characters: int = 42,
) -> list[SubtitleCue]:
    """Create scene-relative cues from actual TTS character alignment."""
    if not text.strip() or max_characters < 1 or duration_ms <= 0:
        raise ValueError("Narration, audio duration and subtitle length must be valid")
    if (
        not characters
        or len(characters) != len(starts)
        or len(characters) != len(ends)
        or any(not part for part in characters)
        or "".join(characters) != text
    ):
        raise ValueError("Alignment must contain the complete narration")

    positions: list[int] = []
    previous_start = 0.0
    previous_end = 0.0
    for index, (part, start, end) in enumerate(zip(characters, starts, ends, strict=True)):
        if (
            not math.isfinite(start)
            or not math.isfinite(end)
            or start < previous_start
            or end < previous_end
            or end < start
            or round(end * 1000) > duration_ms
        ):
            raise ValueError("Invalid character alignment timestamps")
        positions.extend([index] * len(part))
        previous_start, previous_end = start, end

    words = list(re.finditer(r"\S+", text))
    groups: list[tuple[int, int]] = []
    group_start = words[0].start()
    group_end = words[0].end()
    for word in words[1:]:
        if word.end() - group_start > max_characters:
            groups.append((group_start, group_end))
            group_start = word.start()
        group_end = word.end()
    groups.append((group_start, group_end))

    cues: list[SubtitleCue] = []
    for start, end in groups:
        start_ms = round(starts[positions[start]] * 1000)
        end_ms = round(ends[positions[end - 1]] * 1000)
        if cues and start_ms < cues[-1].end_ms:
            previous = cues[-1]
            cues[-1] = SubtitleCue(previous.start_ms, start_ms, previous.text)
        cues.append(SubtitleCue(start_ms, end_ms, " ".join(text[start:end].split())))
    validate_cues(cues, duration_ms)
    return cues
