"""Text & Formatting Cleaner, AI Watermark Remover, Local AI Detector, and Humanizer."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
import urllib.error
import urllib.request

HIDDEN_CHARS = {
    "\u200b": "Zero-Width Space",
    "\u200c": "Zero-Width Non-Joiner",
    "\u200d": "Zero-Width Joiner",
    "\u200e": "Left-to-Right Mark",
    "\u200f": "Right-to-Left Mark",
    "\ufeff": "Byte Order Mark (BOM)",
    "\u00ad": "Soft Hyphen",
    "\u2060": "Word Joiner",
    "\u202a": "LRE",
    "\u202b": "RLE",
    "\u202c": "PDF",
    "\u202d": "LRO",
    "\u202e": "RLO",
}

AI_CLICHES = [
    "delve into",
    "it is important to note",
    "it's worth noting",
    "in conclusion",
    "furthermore",
    "moreover",
    "testament to",
    "rich tapestry",
    "navigating the complexities",
    "in today's fast-paced world",
    "ever-evolving landscape",
    "game-changer",
    "pivotal role",
    "underscore the importance",
    "foster a sense of",
]


@dataclass
class CleanOptions:
    remove_hidden: bool = True
    clean_whitespace: bool = True
    strip_markdown: bool = True
    em_dash_mode: str = "hyphens"  # "keep" | "hyphens" | "commas"
    straighten_quotes: bool = True


@dataclass
class CleanResult:
    cleaned_text: str
    changes: list[str]


def clean_text(text: str, opts: CleanOptions) -> CleanResult:
    """Clean invisible watermarks, markdown, em-dashes, and curly quotes."""
    out = text
    changes: list[str] = []

    if opts.remove_hidden:
        hidden_count = 0
        for ch in HIDDEN_CHARS:
            c = out.count(ch)
            if c:
                hidden_count += c
                out = out.replace(ch, "")
        nbsp_count = out.count("\u00a0") + out.count("\u202f")
        if nbsp_count:
            out = out.replace("\u00a0", " ").replace("\u202f", " ")
            hidden_count += nbsp_count
        if hidden_count:
            changes.append(f"Removed {hidden_count} hidden/non-breaking character(s)")

    if opts.strip_markdown:
        before = out
        # Headings
        out = re.sub(r"(?m)^#{1,6}\s+", "", out)
        # Bold / italic
        out = re.sub(r"\*\*(.+?)\*\*", r"\1", out)
        out = re.sub(r"__(.+?)__", r"\1", out)
        out = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", out)
        # Inline code
        out = re.sub(r"`([^`]+)`", r"\1", out)
        # Links [text](url) -> text (url)
        out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", out)
        # Blockquotes
        out = re.sub(r"(?m)^>\s?", "", out)
        if out != before:
            changes.append("Converted Markdown formatting to plain text")

    if opts.em_dash_mode == "hyphens":
        c = out.count("—") + out.count("–")
        if c:
            out = out.replace("—", "-").replace("–", "-")
            changes.append(f"Replaced {c} em/en dash(es) with hyphens")
    elif opts.em_dash_mode == "commas":
        c = out.count("—")
        if c:
            out = re.sub(r"\s*—\s*", ", ", out)
            changes.append(f"Replaced {c} em dash(es) with commas")

    if opts.straighten_quotes:
        qc = sum(out.count(q) for q in ("“", "”", "‘", "’"))
        if qc:
            out = out.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
            changes.append(f"Converted {qc} curly quote(s) to straight quotes")

    if opts.clean_whitespace:
        before = out
        out = re.sub(r"[ \t]+(?=\n|$)", "", out)
        out = re.sub(r"\n{3,}", "\n\n", out)
        if out != before:
            changes.append("Normalized trailing spaces and extra blank lines")

    if not changes:
        changes.append("No formatting or watermark issues found")

    return CleanResult(cleaned_text=out, changes=changes)


def align_text(text: str, mode: str) -> str:
    """Align text/code lines ('left', 'center', 'right', or 'code_4sp')."""
    if not text:
        return text
    lines = text.splitlines()
    if mode == "left":
        return "\n".join(line.lstrip() for line in lines)
    if mode == "code_4sp":
        # Convert tabs to 4 spaces and strip trailing whitespace per line
        return "\n".join(line.replace("\t", "    ").rstrip() for line in lines)
    max_len = max((len(line.strip()) for line in lines), default=0)
    if mode == "center":
        return "\n".join(line.strip().center(max_len) if line.strip() else "" for line in lines)
    if mode == "right":
        return "\n".join(line.strip().rjust(max_len) if line.strip() else "" for line in lines)
    return text


def detect_ai_patterns(text: str) -> tuple[int, str, list[str]]:
    """Heuristic AI-pattern & watermark analyzer. Returns (score 0-100, label, reasons)."""
    if not text.strip():
        return 0, "Empty", ["Enter text to analyze."]

    score = 15
    reasons: list[str] = []

    # 1. Hidden watermarks
    hidden_count = sum(text.count(ch) for ch in HIDDEN_CHARS)
    if hidden_count > 0:
        score += min(30, hidden_count * 5)
        reasons.append(f"Found {hidden_count} hidden Unicode watermark character(s)")

    # 2. Em-dash density
    words = text.split()
    word_count = max(1, len(words))
    em_dashes = text.count("—")
    if em_dashes >= 2 and (em_dashes / word_count) > 0.008:
        score += 18
        reasons.append(f"High em-dash frequency ({em_dashes} em-dashes)")

    # 3. AI cliché phrases
    lower = text.lower()
    hits = [p for p in AI_CLICHES if p in lower]
    if hits:
        score += min(35, len(hits) * 10)
        reasons.append(f"AI-common phrasing detected: {', '.join(hits[:4])}")

    # 4. Sentence length uniformity (low burstiness)
    sents = [s.strip() for s in re.split(r"[.!?]+", text) if len(s.strip().split()) >= 3]
    if len(sents) >= 4:
        lengths = [len(s.split()) for s in sents]
        mean = sum(lengths) / len(lengths)
        std = math.sqrt(sum((x - mean) ** 2 for x in lengths) / len(lengths))
        if std < 4.5:
            score += 20
            reasons.append(f"Low sentence-length variety (std dev {std:.1f} words)")
        elif std > 8.0:
            score -= 10
            reasons.append(f"Natural sentence-length variety (std dev {std:.1f} words)")

    score = max(0, min(100, score))
    label = "Low" if score < 35 else ("Mixed" if score < 68 else "High")
    if not reasons:
        reasons.append("Text shows natural variation and no obvious AI markers.")
    return score, label, reasons


def humanize_offline(text: str) -> str:
    """Offline rule-based humanizer: cleans watermarks, softens clichés, normalizes formatting."""
    res = clean_text(
        text,
        CleanOptions(
            remove_hidden=True,
            clean_whitespace=True,
            strip_markdown=True,
            em_dash_mode="commas",
            straighten_quotes=True,
        ),
    ).cleaned_text

    replacements = [
        (r"\bIn conclusion,\s*", "Overall, "),
        (r"\bFurthermore,\s*", "Also, "),
        (r"\bMoreover,\s*", "Plus, "),
        (r"\bIt is important to note that\s*", "Note that "),
        (r"\bIt's worth noting that\s*", "Keep in mind "),
        (r"\bdelve into\b", "explore"),
        (r"\btestament to\b", "sign of"),
        (r"\bpivotal role\b", "key role"),
        (r"\bfoster a sense of\b", "build"),
    ]
    for pattern, repl in replacements:
        res = re.sub(pattern, repl, res, flags=re.IGNORECASE)
    return res


def call_llm_assistant(
    prompt: str,
    text: str,
    api_key: str,
    provider: str = "openai",
    model: str = "",
) -> str:
    """Call OpenAI or Gemini REST API for Humanize / Apollo Rewrite tasks."""
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("API key is empty. Add your OpenAI or Gemini API key in Settings.")

    full_prompt = f"{prompt}\n\nText:\n{text}" if text.strip() else prompt

    if provider == "gemini":
        mdl = model.strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
        payload = {"contents": [{"parts": [{"text": full_prompt}]}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    # Default: OpenAI-compatible chat completions
    mdl = model.strip() or "gpt-4o-mini"
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": mdl,
        "messages": [
            {"role": "system", "content": "You are a helpful, natural writing assistant. Return only the requested text."},
            {"role": "user", "content": full_prompt},
        ],
        "temperature": 0.7,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()
