"""Human-like typing engine with Write It Max realism, 9 typo modes, breaks, and scheduling."""

from __future__ import annotations

from dataclasses import dataclass
import random
import re
import threading
import time
from typing import Callable

from src.win_input import paste_text, send_backspace, send_unicode_char

QWERTY_NEIGHBORS: dict[str, str] = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}

HOMOPHONES: dict[str, str] = {
    "their": "there",
    "there": "their",
    "they're": "their",
    "your": "you're",
    "you're": "your",
    "its": "it's",
    "it's": "its",
    "then": "than",
    "than": "then",
    "affect": "effect",
    "effect": "affect",
    "to": "too",
    "too": "to",
    "lose": "loose",
    "loose": "lose",
    "weather": "whether",
    "whether": "weather",
}

DECOY_OPENERS: list[str] = [
    "In other words, ",
    "To put it simply, ",
    "Additionally, it is ",
    "Looking closely at ",
    "On the other hand, ",
    "Overall, this means ",
]


@dataclass
class TypingConfig:
    wpm: float = 75.0
    error_rate: float = 0.7  # percentage 0.0 - 5.0
    realistic_patterns: bool = True
    realistic_mistakes: bool = True
    sentence_pauses: bool = True
    natural_breaks: bool = True
    write_it_max: bool = True
    paste_mode: bool = False
    ide_smart_indent: bool = False
    countdown_seconds: int = 3
    schedule_minutes: float = 0.0  # 0 = use WPM directly; > 0 = pace over target duration


@dataclass
class TypingProgress:
    typed_chars: int
    total_chars: int
    percent: float
    current_wpm: float
    status_text: str


def split_sentences(text: str) -> list[str]:
    """Split text into sentences while preserving exact characters and whitespace."""
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    # Re-attach the single space separator or preserve exact slicing
    sentences: list[str] = []
    idx = 0
    for part in parts:
        if not part:
            continue
        pos = text.find(part, idx)
        if pos > idx:
            # Attach leading whitespace to previous sentence or this one
            if sentences:
                sentences[-1] += text[idx:pos]
            else:
                part = text[idx:pos] + part
        sentences.append(part)
        idx = pos + len(part) if pos >= 0 else idx
    if idx < len(text):
        if sentences:
            sentences[-1] += text[idx:]
        else:
            sentences.append(text[idx:])
    return sentences


def sentence_complexity(sentence: str) -> tuple[str, float]:
    """Return ('low'|'medium'|'high', speed_multiplier) based on sentence density."""
    words = sentence.split()
    word_count = len(words)
    avg_len = sum(len(w) for w in words) / max(1, word_count)
    punct_count = sum(1 for c in sentence if c in ",;:()[]{}-—")
    score = word_count * 0.6 + avg_len * 1.4 + punct_count * 1.5

    if score < 16:
        return "high", random.uniform(1.04, 1.14)  # high confidence -> slightly faster
    if score < 28:
        return "medium", random.uniform(0.92, 1.04)
    return "low", random.uniform(0.76, 0.90)  # low confidence -> slower, more hesitant


def estimate_duration_seconds(text: str, config: TypingConfig) -> float:
    """Estimate total typing duration in seconds."""
    if not text:
        return 0.0
    if config.paste_mode:
        return 0.5
    if config.schedule_minutes > 0:
        return config.schedule_minutes * 60.0

    # Standard: 1 word = 5 characters
    effective_wpm = max(10.0, config.wpm)
    cps = (effective_wpm * 5.0) / 60.0
    base_seconds = len(text) / cps

    # Add overhead for mistakes, sentence pauses, breaks, and Max hesitation
    overhead = 1.0
    if config.realistic_mistakes and config.error_rate > 0:
        overhead += (config.error_rate / 100.0) * 3.5
    if config.sentence_pauses:
        sentence_count = max(1, len(split_sentences(text)))
        overhead += (sentence_count * 0.45) / max(1.0, base_seconds)
    if config.natural_breaks and len(text) > 400:
        overhead += 0.08
    if config.write_it_max:
        overhead += 0.10
    return base_seconds * overhead


class AutoTyperEngine:
    """Thread-safe human-like typing engine."""

    def __init__(
        self,
        on_progress: Callable[[TypingProgress], None] | None = None,
        on_state_change: Callable[[str], None] | None = None,
        on_countdown: Callable[[int], None] | None = None,
    ) -> None:
        self._on_progress = on_progress
        self._on_state_change = on_state_change
        self._on_countdown = on_countdown

        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = not paused
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._state = "idle"  # idle | countdown | running | paused | finished
        self._text = ""
        self._cursor = 0
        self._config = TypingConfig()

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def _set_state(self, state: str) -> None:
        with self._lock:
            self._state = state
        if self._on_state_change:
            self._on_state_change(state)

    def update_remaining_text(self, new_full_text: str) -> None:
        """Allow editing queued/untyped text while running or paused."""
        with self._lock:
            self._text = new_full_text
            if self._cursor > len(self._text):
                self._cursor = len(self._text)

    def update_config(self, config: TypingConfig) -> None:
        """Update typing settings (such as WPM 20-500) live while running or paused."""
        with self._lock:
            self._config = config

    def start(self, text: str, config: TypingConfig) -> None:
        if self.state in ("running", "paused", "countdown"):
            return
        with self._lock:
            self._text = text
            self._cursor = 0
            self._config = config
        self._stop_event.clear()
        self._pause_event.set()
        self._thread = threading.Thread(target=self._run, daemon=True, name="AutoTyperWorker")
        self._thread.start()

    def pause(self) -> None:
        if self.state == "running":
            self._pause_event.clear()
            self._set_state("paused")

    def resume(self) -> None:
        if self.state == "paused":
            self._pause_event.set()
            self._set_state("running")

    def toggle_pause(self) -> None:
        if self.state == "running":
            self.pause()
        elif self.state == "paused":
            self.resume()

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.set()
        self._set_state("idle")

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep in small slices so Pause/Stop respond immediately. Returns False if stopped."""
        end = time.perf_counter() + max(0.0, seconds)
        while time.perf_counter() < end:
            if self._stop_event.is_set():
                return False
            self._pause_event.wait(timeout=0.05)
            if self._stop_event.is_set():
                return False
            time.sleep(min(0.02, max(0.0, end - time.perf_counter())))
        return not self._stop_event.is_set()

    def _wait_if_paused(self) -> bool:
        while not self._pause_event.is_set():
            if self._stop_event.is_set():
                return False
            self._pause_event.wait(timeout=0.05)
        return not self._stop_event.is_set()

    def _emit_progress(self, typed: int, total: int, wpm: float, status: str) -> None:
        if self._on_progress:
            pct = (typed / max(1, total)) * 100.0
            self._on_progress(
                TypingProgress(
                    typed_chars=typed,
                    total_chars=total,
                    percent=min(100.0, pct),
                    current_wpm=wpm,
                    status_text=status,
                )
            )

    def _type_char_delay(self, ch: str, prev_ch: str, word_len: int, base_cps: float) -> float:
        base_delay = 1.0 / max(1.0, base_cps)
        if not self._config.realistic_patterns:
            return base_delay * random.uniform(0.9, 1.1)

        # Short words slightly faster, long words slightly slower
        if word_len <= 3:
            factor = random.uniform(0.78, 0.96)
        elif word_len >= 8:
            factor = random.uniform(1.05, 1.24)
        else:
            factor = random.uniform(0.88, 1.12)

        # Doubled letters quicker
        if ch == prev_ch and ch.isalpha():
            factor *= 0.65

        # Punctuation & space slight micro-hesitation
        if ch in ",;:":
            factor *= random.uniform(1.2, 1.6)
        elif ch == " ":
            factor *= random.uniform(0.9, 1.25)

        return base_delay * factor

    def _maybe_make_typo(self, word: str, ch_idx_in_word: int, base_delay: float) -> tuple[bool, str | None]:
        """Inject one of Write It's realistic typo patterns. Returns (handled_word_rest, delayed_mistake)."""
        if not self._config.realistic_mistakes or self._config.error_rate <= 0:
            return False, None
        if random.random() * 100.0 >= self._config.error_rate:
            return False, None

        ch = word[ch_idx_in_word]
        if not ch.isalpha():
            return False, None

        # Delayed correction (~1/3 of mistakes caught a few words later)
        # Implemented for adjacent-key slip on a character
        typo_kind = random.randint(1, 8)

        # 1. Adjacent-key slip
        if typo_kind in (1, 2) and ch.lower() in QWERTY_NEIGHBORS:
            wrong = random.choice(QWERTY_NEIGHBORS[ch.lower()])
            if ch.isupper():
                wrong = wrong.upper()
            send_unicode_char(wrong)
            if not self._sleep_interruptible(base_delay * random.uniform(1.4, 2.5)):
                return False, None
            send_backspace(1)
            self._sleep_interruptible(base_delay * random.uniform(0.8, 1.3))
            return False, None

        # 2. Doubled key
        if typo_kind == 3:
            send_unicode_char(ch)
            self._sleep_interruptible(base_delay * 0.7)
            send_unicode_char(ch)
            if not self._sleep_interruptible(base_delay * random.uniform(1.5, 2.8)):
                return False, None
            send_backspace(1)
            return True, None  # already typed ch once

        # 3. Missed Shift on capital letter
        if typo_kind == 4 and ch.isupper():
            send_unicode_char(ch.lower())
            if not self._sleep_interruptible(base_delay * random.uniform(1.5, 2.5)):
                return False, None
            send_backspace(1)
            self._sleep_interruptible(base_delay * 1.1)
            return False, None

        # 4. Swapped letters (when at least 1 char remains)
        if typo_kind == 5 and ch_idx_in_word + 1 < len(word) and word[ch_idx_in_word + 1].isalpha():
            nxt = word[ch_idx_in_word + 1]
            send_unicode_char(nxt)
            self._sleep_interruptible(base_delay)
            send_unicode_char(ch)
            if not self._sleep_interruptible(base_delay * random.uniform(1.8, 3.0)):
                return False, None
            send_backspace(2)
            self._sleep_interruptible(base_delay)
            return False, None

        # 5. Early space
        if typo_kind == 6:
            send_unicode_char(" ")
            if not self._sleep_interruptible(base_delay * random.uniform(1.4, 2.4)):
                return False, None
            send_backspace(1)
            return False, None

        # 6. Dropped letter (only if followed by another char; types next char, realizes, backspaces)
        if typo_kind == 7 and ch_idx_in_word + 1 < len(word):
            send_unicode_char(word[ch_idx_in_word + 1])
            if not self._sleep_interruptible(base_delay * random.uniform(1.6, 2.6)):
                return False, None
            send_backspace(1)
            return False, None

        # 7. Homophone slip at start of matching word
        if typo_kind == 8 and ch_idx_in_word == 0 and word.lower() in HOMOPHONES:
            wrong_word = HOMOPHONES[word.lower()]
            for wc in wrong_word:
                send_unicode_char(wc)
                if not self._sleep_interruptible(base_delay * 0.9):
                    return False, None
            # Pause as if noticing at end of word, then backspace and let normal typing type the right word
            if not self._sleep_interruptible(base_delay * random.uniform(2.5, 4.5)):
                return False, None
            send_backspace(len(wrong_word))
            self._sleep_interruptible(base_delay)
            return False, None

        return False, None

    def _run(self) -> None:
        # Countdown
        countdown = max(0, int(self._config.countdown_seconds))
        if countdown > 0:
            self._set_state("countdown")
            for sec in range(countdown, 0, -1):
                if self._stop_event.is_set():
                    self._set_state("idle")
                    return
                if self._on_countdown:
                    self._on_countdown(sec)
                if not self._sleep_interruptible(1.0):
                    self._set_state("idle")
                    return

        self._set_state("running")

        with self._lock:
            total_len = len(self._text)
            cfg = self._config

        if cfg.paste_mode:
            with self._lock:
                remaining = self._text[self._cursor:]
            paste_text(remaining)
            self._emit_progress(total_len, total_len, cfg.wpm, "Pasted")
            self._set_state("finished")
            return

        # Calculate base WPM (if scheduled duration is set, derive WPM from target duration)
        base_wpm = cfg.wpm
        if cfg.schedule_minutes > 0 and total_len > 0:
            target_sec = cfg.schedule_minutes * 60.0
            # Reserve ~15% for pauses/breaks
            typing_sec = max(5.0, target_sec * 0.85)
            derived_wpm = (total_len / 5.0) / (typing_sec / 60.0)
            base_wpm = max(12.0, min(2000.0, derived_wpm))

        sentences = split_sentences(self._text)
        total_sentences = max(1, len(sentences))
        chars_since_break = 0
        next_break_threshold = random.randint(350, 700)
        delayed_correction_queue: list[tuple[str, str]] = []  # (wrong_word, right_word)

        sent_idx = 0
        while sent_idx < len(sentences):
            if not self._wait_if_paused():
                self._set_state("idle")
                return

            with self._lock:
                # Re-sync if user edited remaining text or WPM while running/paused
                current_text = self._text
                total_len = len(current_text)
                cfg = self._config
                if cfg.schedule_minutes <= 0:
                    base_wpm = max(20.0, min(2000.0, cfg.wpm))

            sentence = sentences[sent_idx]
            conf_label, conf_mult = ("normal", 1.0)
            if cfg.write_it_max:
                conf_label, conf_mult = sentence_complexity(sentence)
                # Hesitation on complexity before starting sentence
                hesitation = 0.35 if conf_label == "high" else (0.75 if conf_label == "medium" else 1.35)
                self._emit_progress(
                    self._cursor,
                    total_len,
                    base_wpm * conf_mult,
                    f"Sentence {sent_idx + 1}/{total_sentences} · {conf_label} confidence · thinking...",
                )
                if not self._sleep_interruptible(hesitation * random.uniform(0.7, 1.3)):
                    self._set_state("idle")
                    return

                # Occasional simulated sentence rewrite ("decoy" pass)
                if len(sentence) > 35 and random.random() < 0.14:
                    decoy = random.choice(DECOY_OPENERS)
                    decoy_cps = (base_wpm * conf_mult * 5.0) / 60.0
                    for dc in decoy:
                        if not self._wait_if_paused():
                            self._set_state("idle")
                            return
                        send_unicode_char(dc)
                        if not self._sleep_interruptible(1.0 / max(1.0, decoy_cps)):
                            self._set_state("idle")
                            return
                    if not self._sleep_interruptible(random.uniform(0.5, 1.1)):
                        self._set_state("idle")
                        return
                    for _ in range(len(decoy)):
                        send_backspace(1)
                        if not self._sleep_interruptible(0.03):
                            self._set_state("idle")
                            return

            eff_wpm = base_wpm * conf_mult
            eff_cps = (eff_wpm * 5.0) / 60.0
            status = (
                f"Sentence {sent_idx + 1}/{total_sentences} · {conf_label} confidence · {int(eff_wpm)} WPM"
                if cfg.write_it_max
                else f"Typing at {int(eff_wpm)} WPM"
            )

            # Tokenize sentence into words & whitespace to support word-level patterns & typos
            tokens = re.findall(r"\S+|\s+", sentence)
            prev_ch = ""
            skip_leading_spaces = False

            for tok_idx, tok in enumerate(tokens):
                if not self._wait_if_paused():
                    self._set_state("idle")
                    return

                with self._lock:
                    cfg = self._config
                    if cfg.schedule_minutes <= 0:
                        base_wpm = max(20.0, min(2000.0, cfg.wpm))
                        eff_wpm = base_wpm * conf_mult
                        eff_cps = (eff_wpm * 5.0) / 60.0
                dwell = 0.0 if eff_wpm >= 600 else min(0.035, 0.25 / max(1.0, eff_cps))

                if tok.isspace():
                    for ch in tok:
                        if ch == "\n":
                            delayed_correction_queue.clear()
                            send_unicode_char("\n")
                            if cfg.ide_smart_indent:
                                skip_leading_spaces = True
                            if cfg.sentence_pauses:
                                self._sleep_interruptible(random.uniform(0.25, 0.55))
                        else:
                            if skip_leading_spaces and ch in (" ", "\t"):
                                pass
                            else:
                                send_unicode_char(ch)
                        with self._lock:
                            self._cursor += 1
                        if not self._sleep_interruptible(self._type_char_delay(ch, prev_ch, 1, eff_cps)):
                            self._set_state("idle")
                            return
                        prev_ch = ch
                    continue

                skip_leading_spaces = False
                word_len = len(tok)

                # Delayed correction simulation (~1/3 of mistakes caught 1-2 words later)
                if (
                    cfg.realistic_mistakes
                    and cfg.error_rate > 0
                    and len(tok) >= 4
                    and tok.isalpha()
                    and not delayed_correction_queue
                    and tok_idx + 2 < len(tokens)
                    and tokens[tok_idx + 1] == " "
                    and random.random() * 100.0 < (cfg.error_rate * 0.33)
                ):
                    # Drop or swap a middle char, keep going for 1 word, then fix
                    idx = random.randint(1, len(tok) - 2)
                    wrong_tok = tok[:idx] + tok[idx + 1:]
                    delayed_correction_queue.append((wrong_tok, tok))
                    for wc in wrong_tok:
                        send_unicode_char(wc)
                        self._sleep_interruptible(1.0 / max(1.0, eff_cps))
                    with self._lock:
                        self._cursor += len(tok)
                    chars_since_break += len(tok)
                    continue

                # If we have a delayed correction pending, type this word, then realize & fix!
                if delayed_correction_queue:
                    wrong_prev, right_prev = delayed_correction_queue.pop(0)
                    for ch in tok:
                        send_unicode_char(ch)
                        self._sleep_interruptible(1.0 / max(1.0, eff_cps))
                    # Realize mistake in previous word: backspace current word + space + wrong_prev
                    if not self._sleep_interruptible(random.uniform(0.35, 0.75)):
                        self._set_state("idle")
                        return
                    back_count = len(tok) + 1 + len(wrong_prev)
                    for _ in range(back_count):
                        send_backspace(1)
                        if not self._sleep_interruptible(0.035):
                            self._set_state("idle")
                            return
                    # Retype right_prev + space + tok
                    for ch in f"{right_prev} {tok}":
                        send_unicode_char(ch)
                        if not self._sleep_interruptible(1.0 / max(1.0, eff_cps)):
                            self._set_state("idle")
                            return
                    with self._lock:
                        self._cursor += len(tok)
                    self._emit_progress(self._cursor, total_len, eff_wpm, status)
                    continue

                # Normal word typing with inline self-correcting typos
                for i, ch in enumerate(tok):
                    if not self._wait_if_paused():
                        self._set_state("idle")
                        return

                    delay = self._type_char_delay(ch, prev_ch, word_len, eff_cps)
                    already_typed, _ = self._maybe_make_typo(tok, i, delay)
                    if not already_typed:
                        send_unicode_char(ch, dwell=dwell)

                    with self._lock:
                        self._cursor += 1
                        cur = self._cursor
                    chars_since_break += 1

                    if cur % 5 == 0 or cur == total_len:
                        self._emit_progress(cur, total_len, eff_wpm, status)

                    if not self._sleep_interruptible(delay):
                        self._set_state("idle")
                        return
                    prev_ch = ch

                    # Natural breaks on long runs
                    if cfg.natural_breaks and chars_since_break >= next_break_threshold:
                        chars_since_break = 0
                        next_break_threshold = random.randint(350, 750)
                        break_sec = random.uniform(2.5, 6.5)
                        self._emit_progress(cur, total_len, eff_wpm, f"Natural break ({break_sec:.1f}s)...")
                        if not self._sleep_interruptible(break_sec):
                            self._set_state("idle")
                            return

            if cfg.sentence_pauses and sent_idx < len(sentences) - 1:
                if not self._sleep_interruptible(random.uniform(0.25, 0.75)):
                    self._set_state("idle")
                    return

            sent_idx += 1

        self._emit_progress(total_len, total_len, base_wpm, "Completed")
        self._set_state("finished")
