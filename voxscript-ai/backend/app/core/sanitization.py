"""
Input sanitization utilities for user-provided strings.

This module provides Unicode-aware sanitization that:
  - Removes inappropriate control characters and invisible characters
  - Preserves legitimate multilingual text (Hindi, Chinese, Arabic, etc.)
  - Preserves emojis, accented characters, and punctuation
  - Normalizes excessive whitespace without changing meaning
  - Handles zero-width characters appropriately for different scripts

The goal is data quality and preventing control character abuse,
NOT XSS prevention (React's auto-escaping already handles that).
"""
from __future__ import annotations

import re
import unicodedata


# Characters to remove from all text
_CONTROL_CHARS_PATTERN = re.compile(
    r'[\x00-\x08\x0B-\x0C\x0E-\x1F\x7F]'  # C0 control chars (except \t, \n, \r)
)

# Zero-width and format characters that should be replaced with space
# U+200B: Zero-width space (can join words inappropriately)
# U+FEFF: Zero-width no-break space (BOM, should not appear mid-text)
# U+00AD: Soft hyphen (optional line break point)
_ZERO_WIDTH_TO_SPACE = re.compile(r'[\u200B\uFEFF\u00AD]')

# Bidirectional text override characters (security risk)
# U+202A-U+202E: LRE, RLE, PDF, LRO, RLO
# These can be used to create visual spoofing attacks
_BIDI_OVERRIDE_PATTERN = re.compile(r'[\u202A-\u202E]')

# Line and paragraph separators (should use standard \n instead)
# U+2028: Line separator
# U+2029: Paragraph separator
_LINE_SEP_PATTERN = re.compile(r'[\u2028\u2029]')

# Zero-width joiner and non-joiner - PRESERVE these!
# U+200C: Zero-width non-joiner (ZWNJ) - required for Persian, Hindi, etc.
# U+200D: Zero-width joiner (ZWJ) - required for ligatures in Hindi, Arabic, emojis
# These are LEGITIMATE formatting characters needed for proper text rendering


def sanitize_single_line(text: str) -> str:
    """
    Sanitize single-line text (names, titles, etc.).
    
    Removes:
      - Control characters (null bytes, bell, etc.)
      - Zero-width spaces (replaced with normal space)
      - Bidirectional override characters (security risk)
      - Line/paragraph separators
      - Newlines and carriage returns
    
    Preserves:
      - All languages (English, Hindi, Chinese, Arabic, etc.)
      - Emojis (😊 ☕ 🎉)
      - Accented characters (é à ñ ü)
      - Punctuation (. , ! ? ' " - etc.)
      - Zero-width joiner/non-joiner (required for Hindi, Arabic, emoji)
      - Tab characters (converted to space)
    
    Normalizes:
      - Multiple consecutive spaces → single space
      - Tabs → spaces
      - Leading/trailing whitespace removed
    
    Args:
        text: Input string to sanitize
    
    Returns:
        Sanitized string safe for single-line display
    
    Examples:
        >>> sanitize_single_line("Hello\\x00World")
        'Hello World'
        >>> sanitize_single_line("नमस्ते  दुनिया")  # Hindi text preserved
        'नमस्ते दुनिया'
        >>> sanitize_single_line("Café ☕")  # Accents and emojis preserved
        'Café ☕'
        >>> sanitize_single_line("Test\\u200BWord")  # Zero-width space → space
        'Test Word'
    """
    if not text:
        return ""
    
    # Step 1: Remove control characters (except \t, \n, \r which we handle separately)
    text = _CONTROL_CHARS_PATTERN.sub(' ', text)
    
    # Step 2: Replace zero-width spaces with normal spaces (prevents word joining)
    text = _ZERO_WIDTH_TO_SPACE.sub(' ', text)
    
    # Step 3: Remove bidirectional override characters (security)
    text = _BIDI_OVERRIDE_PATTERN.sub('', text)
    
    # Step 4: Remove line/paragraph separators
    text = _LINE_SEP_PATTERN.sub(' ', text)
    
    # Step 5: Convert newlines and carriage returns to spaces (single-line)
    text = text.replace('\n', ' ').replace('\r', ' ')
    
    # Step 6: Convert tabs to spaces
    text = text.replace('\t', ' ')
    
    # Step 7: Normalize multiple consecutive spaces to single space
    text = re.sub(r' {2,}', ' ', text)
    
    # Step 8: Strip leading and trailing whitespace
    text = text.strip()
    
    return text


def sanitize_multiline(text: str) -> str:
    """
    Sanitize multi-line text (transcription content, descriptions).
    
    Removes:
      - Control characters (except newlines and tabs)
      - Zero-width spaces (replaced with normal space)
      - Bidirectional override characters
      - Line/paragraph separators (replaced with \n)
    
    Preserves:
      - All languages (English, Hindi, Chinese, Arabic, etc.)
      - Emojis and accented characters
      - Newlines (\n) for multi-line structure
      - Tabs (\t) for indentation
      - Zero-width joiner/non-joiner (required for scripts)
    
    Normalizes:
      - Multiple consecutive spaces → single space (per line)
      - More than 2 consecutive newlines → 2 newlines maximum
      - Trailing whitespace on each line removed
      - Leading/trailing whitespace from entire text removed
    
    Args:
        text: Input string to sanitize (may contain newlines)
    
    Returns:
        Sanitized multi-line string
    
    Examples:
        >>> sanitize_multiline("Line 1\\nLine 2")
        'Line 1\\nLine 2'
        >>> sanitize_multiline("Text\\x00with\\x01control")
        'Text with control'
        >>> sanitize_multiline("Too\\n\\n\\n\\nmany\\nlines")
        'Too\\n\\nmany\\nlines'
    """
    if not text:
        return ""
    
    # Step 1: Remove control characters (keep \n and \t)
    text = _CONTROL_CHARS_PATTERN.sub(' ', text)
    
    # Step 2: Replace zero-width spaces with normal spaces
    text = _ZERO_WIDTH_TO_SPACE.sub(' ', text)
    
    # Step 3: Remove bidirectional override characters
    text = _BIDI_OVERRIDE_PATTERN.sub('', text)
    
    # Step 4: Replace line/paragraph separators with standard newline
    text = _LINE_SEP_PATTERN.sub('\n', text)
    
    # Step 5: Normalize spaces (but preserve structure)
    # Process each line separately to avoid removing intentional line breaks
    lines = text.split('\n')
    normalized_lines = []
    
    for line in lines:
        # Normalize multiple spaces to single space
        line = re.sub(r' {2,}', ' ', line)
        # Strip trailing whitespace from each line
        line = line.rstrip()
        normalized_lines.append(line)
    
    text = '\n'.join(normalized_lines)
    
    # Step 6: Limit consecutive newlines (more than 2 → exactly 2)
    # This prevents excessive spacing while preserving paragraph breaks
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    # Step 7: Strip leading and trailing whitespace from entire text
    text = text.strip()
    
    return text


def sanitize_search_query(text: str) -> str:
    """
    Sanitize search query strings.
    
    More aggressive than general sanitization since search queries
    should be simple and shouldn't contain special formatting.
    
    Removes:
      - All control characters
      - All zero-width characters (including joiners)
      - Bidirectional override characters
      - Newlines and tabs
    
    Preserves:
      - Letters and numbers (all languages)
      - Basic punctuation (. , - ' !)
      - Spaces (normalized)
      - Emojis and accented characters
    
    Normalizes:
      - Multiple spaces → single space
      - Leading/trailing whitespace removed
    
    Args:
        text: Search query string
    
    Returns:
        Sanitized search query
    
    Examples:
        >>> sanitize_search_query("hello\\x00world")
        'hello world'
        >>> sanitize_search_query("meeting notes")
        'meeting notes'
        >>> sanitize_search_query("café ☕")
        'café ☕'
    """
    if not text:
        return ""
    
    # Step 1: Remove all control characters
    text = _CONTROL_CHARS_PATTERN.sub(' ', text)
    
    # Step 2: Replace zero-width spaces with normal spaces
    text = _ZERO_WIDTH_TO_SPACE.sub(' ', text)
    
    # Step 3: Remove bidirectional overrides
    text = _BIDI_OVERRIDE_PATTERN.sub('', text)
    
    # Step 4: Remove line/paragraph separators
    text = _LINE_SEP_PATTERN.sub(' ', text)
    
    # Step 5: Remove newlines, tabs, carriage returns
    text = text.replace('\n', ' ').replace('\r', ' ').replace('\t', ' ')
    
    # Step 6: For search, also remove ZWJ and ZWNJ (more aggressive)
    # These are rarely needed in search queries and can complicate matching
    text = text.replace('\u200C', '').replace('\u200D', '')
    
    # Step 7: Normalize multiple spaces
    text = re.sub(r' {2,}', ' ', text)
    
    # Step 8: Strip leading/trailing whitespace
    text = text.strip()
    
    return text
