import pytest

from app.modules.subtitle_timing import SubtitleCue, subtitles_from_alignment, validate_cues


def test_subtitles_use_alignment_and_split_at_word_boundaries() -> None:
    text = "Mẹ và bé\ncần nghỉ ngơi."
    characters = list(text)
    starts = [index * 0.1 for index in range(len(text))]
    ends = [start + 0.08 for start in starts]
    cues = subtitles_from_alignment(text, characters, starts, ends, 3000, max_characters=10)
    assert [cue.text for cue in cues] == ["Mẹ và bé", "cần nghỉ", "ngơi."]
    assert cues[0].start_ms == 0
    assert cues[0].end_ms == 780
    assert cues[1].start_ms == 900
    assert cues[-1].end_ms == 2280


def test_alignment_handles_multi_character_entries_and_overlapping_word_times() -> None:
    cues = subtitles_from_alignment(
        "Mẹ bé", ["Mẹ", " ", "bé"], [0.0, 0.4, 0.45], [0.5, 0.5, 0.8], 1000, 2
    )
    assert cues == [SubtitleCue(0, 450, "Mẹ"), SubtitleCue(450, 800, "bé")]


def test_alignment_must_match_text_and_be_valid() -> None:
    with pytest.raises(ValueError, match="complete narration"):
        subtitles_from_alignment("mẹ", ["m"], [0], [1], 1000)
    with pytest.raises(ValueError, match="timestamps"):
        subtitles_from_alignment("mẹ", ["m", "ẹ"], [0, 0.5], [0.8, 0.7], 1000)
    with pytest.raises(ValueError, match="timestamps"):
        subtitles_from_alignment("m", ["m"], [0], [float("nan")], 1000)


def test_manual_cues_cannot_overlap_or_exceed_audio() -> None:
    validate_cues([SubtitleCue(0, 500, "Chào mẹ"), SubtitleCue(500, 1000, "và bé")], 1000)
    with pytest.raises(ValueError, match="ordered"):
        validate_cues([SubtitleCue(0, 600, "a"), SubtitleCue(500, 900, "b")], 1000)
    with pytest.raises(ValueError, match="ordered"):
        validate_cues([SubtitleCue(0, 1001, "a")], 1000)
    with pytest.raises(ValueError, match="blank"):
        validate_cues([SubtitleCue(0, 100, " ")], 1000)
