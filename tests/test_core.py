"""Unit tests for text cleaner, AI detector, typing engine helpers, and Win32 structs."""

from __future__ import annotations

import ctypes

from src.text_tools import CleanOptions, align_text, clean_text, detect_ai_patterns, humanize_offline
from src.typer_engine import TypingConfig, estimate_duration_seconds, sentence_complexity, split_sentences
from src.win_input import INPUT


def test_win32_input_struct_size() -> None:
    # On 64-bit Windows sizeof(INPUT) is 40 bytes; on 32-bit it is 28 bytes
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_clean_text_removes_hidden_and_formats() -> None:
    raw = "## Hello\u200b **World** — “test”\u00a0"
    res = clean_text(
        raw,
        CleanOptions(
            remove_hidden=True,
            strip_markdown=True,
            em_dash_mode="hyphens",
            straighten_quotes=True,
        ),
    )
    assert "\u200b" not in res.cleaned_text
    assert "\u00a0" not in res.cleaned_text
    assert res.cleaned_text == 'Hello World - "test"'
    assert len(res.changes) >= 3


def test_detect_ai_patterns_flags_cliches_and_watermarks() -> None:
    sample = (
        "In conclusion,\u200b it is important to note that we must delve into this rich tapestry. "
        "Furthermore, this serves as a testament to the ever-evolving landscape."
    )
    score, label, reasons = detect_ai_patterns(sample)
    assert score >= 50
    assert label in ("Mixed", "High")
    assert len(reasons) >= 2


def test_humanize_offline() -> None:
    out = humanize_offline("In conclusion,\u200b we should delve into this.")
    assert "\u200b" not in out
    assert "Overall," in out
    assert "explore" in out


def test_split_sentences_and_complexity() -> None:
    text = "Short one. This is a noticeably longer, more complex sentence; with clauses, punctuation, and detail!"
    sents = split_sentences(text)
    assert len(sents) == 2
    c1, m1 = sentence_complexity(sents[0])
    c2, m2 = sentence_complexity(sents[1])
    assert c1 == "high"
    assert m1 > m2


def test_estimate_duration_seconds() -> None:
    cfg = TypingConfig(wpm=60.0)
    est = estimate_duration_seconds("a" * 300, cfg)  # 60 words at 60 wpm ~ 60s + overhead
    assert est >= 60.0
    sched_cfg = TypingConfig(schedule_minutes=5.0)
    assert estimate_duration_seconds("hello", sched_cfg) == 300.0


def test_engine_mistakes_patterns_pauses_and_breaks(monkeypatch) -> None:
    """Verify mistakes %, realistic patterns, sentence pauses, and natural breaks all execute."""
    import src.typer_engine as te

    typed_buffer: list[str] = []
    backspaces = 0
    sleeps: list[float] = []
    statuses: list[str] = []

    def fake_send_char(ch: str, dwell: float | None = None) -> None:
        typed_buffer.append(ch)

    def fake_backspace(count: int = 1) -> None:
        nonlocal backspaces
        for _ in range(count):
            backspaces += 1
            if typed_buffer:
                typed_buffer.pop()

    monkeypatch.setattr(te, "send_unicode_char", fake_send_char)
    monkeypatch.setattr(te, "send_backspace", fake_backspace)

    engine = te.AutoTyperEngine(on_progress=lambda p: statuses.append(p.status_text))
    monkeypatch.setattr(engine, "_sleep_interruptible", lambda sec: (sleeps.append(sec), True)[1])

    # Check realistic_patterns delay differences
    d_double = engine._type_char_delay("o", "o", 4, 10.0)
    d_long = engine._type_char_delay("x", "a", 10, 10.0)
    assert d_double < d_long

    # Run full engine on 850+ chars with 5% error rate, sentence pauses, and natural breaks
    sample = ("Hello world! This is a test sentence with several words. " * 16).strip()
    cfg = TypingConfig(
        wpm=120.0,
        error_rate=5.0,
        realistic_patterns=True,
        realistic_mistakes=True,
        sentence_pauses=True,
        natural_breaks=True,
        write_it_max=False,
        countdown_seconds=0,
    )
    engine._text = sample
    engine._config = cfg
    engine._run()

    assert "".join(typed_buffer) == sample
    assert backspaces > 0, "Expected self-correcting typos to emit backspaces"
    assert any("Natural break" in s for s in statuses), "Expected natural break on 850+ char run"
    assert any(0.24 <= s <= 0.76 for s in sleeps), "Expected sentence pauses"


def test_align_text_modes() -> None:
    sample = "\tdef foo():\n  \t  return 1  "
    assert align_text(sample, "code_4sp") == "    def foo():\n        return 1"
    assert align_text("  hi\n    there", "left") == "hi\nthere"
    assert align_text("hi\nthere", "right") == "   hi\nthere"
    assert align_text("hi\nthere", "center") == "  hi \nthere"
