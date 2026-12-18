"""Assainissement déterministe des prompts destinés aux modèles de diffusion (T2I/I2V/T2V).

Les métadonnées internes d'orchestration (`[Active Agent Directives: ...]`,
`[Camera Motion: ...]`, `[Brand Identity: ...]`, `[Character Identity Continuity Anchors: ...]`,
`[Visual Anchors for ...: ...]`, `[... Identity: ...]`, `<Picture 1>`,
marqueurs `Scene & Setting Overview:` / `Scene Continuity:` / `Audio:` et codes `#HEX`)
sont utiles au routeur et à l'UI, mais si elles sont transmises brutes aux encodeurs texte
(T5 / CLIP / Qwen-VL de NoctQ V4, Wan 2.2 ou MiniMax H3), ces derniers peuvent les
dessiner littéralement dans l'image ou dégrader le sujet principal.
"""

from __future__ import annotations

import re

ANTI_TEXT_NEGATIVE_TOKENS = (
    "text, typography, words, letters, captions, subtitles, title card, "
    "watermark, logo, UI overlay, bracketed metadata"
)

_HEX_COLOR_RE = re.compile(r"#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b")
_AGENT_DIRECTIVES_OPEN_RE = re.compile(r"\[Active Agent Directives:\s*", re.IGNORECASE)
_CAMERA_MOTION_OPEN_RE = re.compile(r"\[Camera Motion:\s*", re.IGNORECASE)
_BRAND_IDENTITY_OPEN_RE = re.compile(r"\[Brand Identity:\s*", re.IGNORECASE)
_CHAR_ANCHORS_OPEN_RE = re.compile(
    r"\[Character Identity Continuity Anchors:\s*",
    re.IGNORECASE,
)
_VISUAL_ANCHORS_OPEN_RE = re.compile(r"\[Visual Anchors for [^:\[\]]+:[ \t]*", re.IGNORECASE)
_CHAR_IDENTITY_OPEN_RE = re.compile(r"\[[^\[\]:]{1,60}[ \t]+Identity:[ \t]*", re.IGNORECASE)
_INNER_ANCHORS_OPEN_RE = re.compile(r"\[Anchors:[ \t]*", re.IGNORECASE)
_ANGLE_PRESET_OPEN_RE = re.compile(r"^\[([^:\[\]]{2,48})\][ \t]*")

_PICTURE_INTRO_RE = re.compile(
    r"(?im)^(?:The scene opens directly on[ \t]*<Picture[ \t]*\d+>\.?[ \t]*|"
    r"Strictly preserve the exact same character identities[^\n]*)$"
)
_ACTION_PREFIX_RE = re.compile(
    r"(?i)(?:Scene & Setting Overview:\s*|"
    r"Scene Continuity:\s*|"
    r"Current shot action(?:\s+continuing smoothly from\s*<Picture\s*\d+>)?\s*:\s*)"
)
_BRAND_PALETTE_RE = re.compile(r"(?i)\bPalette:[^.\n]+(?:\.|$)")
_BRAND_TYPO_RE = re.compile(r"(?i)\bTypography:[^.\n]+(?:\.|$)")
_BRAND_SECTION_LABEL_RE = re.compile(r"(?i)\b(?:Style|Guidelines):\s*")
_AUDIO_LINE_RE = re.compile(r"(?im)^Audio:\s*[^\n]*(?:\n|$)")
_BULLET_LINE_RE = re.compile(r"(?m)^\s*[-*]\s+")
_TITLE_DESC_RE = re.compile(r"^[^:\n]{1,80}:\s*(.+)$")


def _clean_whitespace(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    collapsed = re.sub(r"(?: ?,){2,}", ",", collapsed)
    return collapsed.lstrip(" ,;.").rstrip(" ,;")


def _extract_balanced_blocks(
    text: str,
    open_re: re.Pattern[str],
) -> tuple[str, list[str]]:
    """Extrait tous les blocs `[Tag: ...]` même s'ils contiennent des `[...]` imbriqués."""
    captured: list[str] = []
    parts: list[str] = []
    cursor = 0
    while cursor < len(text):
        match = open_re.search(text, cursor)
        if not match:
            parts.append(text[cursor:])
            break
        parts.append(text[cursor : match.start()])
        depth = 1
        idx = match.end()
        while idx < len(text) and depth > 0:
            ch = text[idx]
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            idx += 1
        inner = text[match.end() : idx - 1] if depth == 0 else text[match.end() : idx]
        captured.append(inner)
        parts.append(" ")
        cursor = idx
    return "".join(parts), captured


def _unwrap_inner_anchors(text: str) -> str:
    """Remplace `[Anchors: ...]` imbriqués par leur description brute sans crochets."""
    without_tags, inner_anchors = _extract_balanced_blocks(text, _INNER_ANCHORS_OPEN_RE)
    if not inner_anchors:
        return without_tags
    cleaned_anchors = [_clean_whitespace(item) for item in inner_anchors if item.strip()]
    base = _clean_whitespace(without_tags)
    return ", ".join(p for p in (base, *cleaned_anchors) if p)


def _parse_agent_directives(raw_block: str) -> list[str]:
    items: list[str] = []
    for line in raw_block.splitlines():
        had_bullet = bool(_BULLET_LINE_RE.match(line))
        stripped = _BULLET_LINE_RE.sub("", line).strip()
        if not stripped:
            continue
        desc = stripped
        if had_bullet:
            match = _TITLE_DESC_RE.match(stripped)
            if match:
                desc = match.group(1).strip()
        cleaned = _clean_whitespace(_HEX_COLOR_RE.sub("", desc))
        if cleaned:
            items.append(cleaned)
    return items


def _parse_character_anchors(raw_block: str) -> list[str]:
    anchors: list[str] = []
    for line in raw_block.splitlines():
        stripped = _BULLET_LINE_RE.sub("", line).strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if lower.startswith("strictly maintain") or lower.startswith("strictly preserve"):
            continue
        unwrapped = _unwrap_inner_anchors(stripped)
        match = _TITLE_DESC_RE.match(unwrapped)
        formatted = (
            f"{unwrapped.split(':', 1)[0].strip()}, {match.group(1).strip()}"
            if match
            else unwrapped
        )
        cleaned = _clean_whitespace(re.sub(r"<Picture\s*\d+>", "", formatted))
        if cleaned:
            anchors.append(cleaned)
    return anchors


def _parse_brand_identity(raw_block: str) -> str:
    without_hex = _HEX_COLOR_RE.sub("", raw_block)
    without_empty_labels = re.sub(
        r"(?i)\b(?:colors?|palette|hex)\s*:\s*(?=[,;.]|$)", "", without_hex
    )
    return _clean_whitespace(without_empty_labels)


def _strip_deterministic_brand_scaffolding(text: str) -> str:
    cleaned = _BRAND_PALETTE_RE.sub(" ", text)
    cleaned = _BRAND_TYPO_RE.sub(" ", cleaned)
    return _BRAND_SECTION_LABEL_RE.sub("", cleaned)


def sanitize_diffusion_prompt(raw: str) -> str:
    """Convertit un prompt compilé multi-couches en prompt visuel plat sur une seule ligne.

    Préserve en tête le sujet/action demandé par l'utilisateur, puis place les
    mouvements caméra, descriptions d'instructions actives, identité de marque et
    ancres personnages sans crochets, puces ni retours à la ligne.
    """
    if not raw or not raw.strip():
        return ""

    directives: list[str] = []
    cameras: list[str] = []
    brands: list[str] = []
    anchors: list[str] = []

    body = _ANGLE_PRESET_OPEN_RE.sub(r"\1, ", raw)
    body, raw_directives = _extract_balanced_blocks(body, _AGENT_DIRECTIVES_OPEN_RE)
    for block in raw_directives:
        directives.extend(_parse_agent_directives(block))

    body, raw_cameras = _extract_balanced_blocks(body, _CAMERA_MOTION_OPEN_RE)
    for block in raw_cameras:
        val = _clean_whitespace(block)
        if val:
            cameras.append(val)

    body, raw_brands = _extract_balanced_blocks(body, _BRAND_IDENTITY_OPEN_RE)
    for block in raw_brands:
        val = _parse_brand_identity(block)
        if val:
            brands.append(val)

    body, raw_char_anchors = _extract_balanced_blocks(body, _CHAR_ANCHORS_OPEN_RE)
    for block in raw_char_anchors:
        anchors.extend(_parse_character_anchors(block))

    body, raw_visual_anchors = _extract_balanced_blocks(body, _VISUAL_ANCHORS_OPEN_RE)
    for block in raw_visual_anchors:
        anchors.extend(_parse_character_anchors(block))

    body, raw_identities = _extract_balanced_blocks(body, _CHAR_IDENTITY_OPEN_RE)
    for block in raw_identities:
        anchors.extend(_parse_character_anchors(block))

    body = _AUDIO_LINE_RE.sub("", body)
    body = _PICTURE_INTRO_RE.sub("", body)
    body = _ACTION_PREFIX_RE.sub("", body)
    body = re.sub(r"<Picture\s*\d+>", "", body)
    body = _strip_deterministic_brand_scaffolding(body)
    body = _BULLET_LINE_RE.sub("", body)
    body = _HEX_COLOR_RE.sub("", body)

    segments: list[str] = []
    main_scene = _clean_whitespace(body)
    if main_scene:
        segments.append(main_scene)
    for extra in (*cameras, *directives, *brands, *anchors):
        if extra and extra not in segments:
            segments.append(extra)

    return _clean_whitespace(", ".join(segments))
