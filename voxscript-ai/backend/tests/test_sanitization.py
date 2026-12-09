"""
Unit tests for input sanitization utilities.

Tests cover:
  - Control character removal
  - Zero-width character handling
  - Unicode preservation (Hindi, emojis, accents)
  - Whitespace normalization
  - Edge cases (empty strings, very long strings)
"""
from __future__ import annotations

import pytest

from app.core.sanitization import (
    sanitize_multiline,
    sanitize_search_query,
    sanitize_single_line,
)


# ══════════════════════════════════════════════════════════════════════════════
# Single-Line Sanitization Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestSanitizeSingleLine:
    """Test sanitize_single_line() for names, titles, etc."""

    def test_removes_null_bytes(self):
        """Null bytes are control characters that should be removed."""
        assert sanitize_single_line("Hello\x00World") == "Hello World"
        assert sanitize_single_line("\x00Start") == "Start"
        assert sanitize_single_line("End\x00") == "End"

    def test_removes_control_characters(self):
        """Remove C0 control characters (except tab, newline, CR)."""
        # Bell, backspace, form feed, etc.
        assert sanitize_single_line("Test\x07String") == "Test String"
        assert sanitize_single_line("Data\x01\x02\x03Value") == "Data Value"
        assert sanitize_single_line("\x0EStart\x0FEnd") == "Start End"

    def test_replaces_zero_width_space_with_normal_space(self):
        """Zero-width space (U+200B) should become normal space to avoid joining words."""
        assert sanitize_single_line("Hello\u200BWorld") == "Hello World"
        assert sanitize_single_line("Test\u200B\u200BString") == "Test String"

    def test_replaces_soft_hyphen_with_space(self):
        """Soft hyphen (U+00AD) should be removed/replaced."""
        assert sanitize_single_line("Super\u00ADcalifragilistic") == "Super califragilistic"

    def test_replaces_zero_width_no_break_space(self):
        """Zero-width no-break space (BOM, U+FEFF) should be removed."""
        assert sanitize_single_line("Test\uFEFFString") == "Test String"

    def test_removes_bidirectional_overrides(self):
        """Bidirectional override characters are security risks."""
        # U+202E is RLO (right-to-left override)
        assert sanitize_single_line("Normal\u202EReversed") == "NormalReversed"
        # Multiple bidirectional chars
        assert sanitize_single_line("\u202A\u202B\u202CTest") == "Test"

    def test_removes_line_and_paragraph_separators(self):
        """U+2028 and U+2029 should be replaced with space."""
        assert sanitize_single_line("Line\u2028Separator") == "Line Separator"
        assert sanitize_single_line("Para\u2029graph") == "Para graph"

    def test_converts_newlines_to_spaces(self):
        """Newlines should become spaces in single-line text."""
        assert sanitize_single_line("Line 1\nLine 2") == "Line 1 Line 2"
        assert sanitize_single_line("Multi\r\nLine\rText") == "Multi Line Text"

    def test_converts_tabs_to_spaces(self):
        """Tabs should become spaces in single-line text."""
        assert sanitize_single_line("Tab\tSeparated\tValues") == "Tab Separated Values"

    def test_normalizes_multiple_spaces(self):
        """Multiple consecutive spaces should become single space."""
        assert sanitize_single_line("Too    many     spaces") == "Too many spaces"
        assert sanitize_single_line("Single  space") == "Single space"

    def test_strips_leading_and_trailing_whitespace(self):
        """Leading and trailing whitespace should be removed."""
        assert sanitize_single_line("  Trimmed  ") == "Trimmed"
        assert sanitize_single_line("\t\nLeading") == "Leading"
        assert sanitize_single_line("Trailing\n\t  ") == "Trailing"

    def test_preserves_hindi_text(self):
        """Hindi (Devanagari) text must be preserved."""
        assert sanitize_single_line("नमस्ते दुनिया") == "नमस्ते दुनिया"
        assert sanitize_single_line("आज मौसम बहुत अच्छा है") == "आज मौसम बहुत अच्छा है"
        # Mixed Hindi and English
        assert sanitize_single_line("Hello नमस्ते World") == "Hello नमस्ते World"

    def test_preserves_zero_width_joiner_in_hindi(self):
        """Zero-width joiner (U+200D) is required for Hindi ligatures."""
        # क्‍या uses ZWJ for proper rendering
        text_with_zwj = "क्\u200Dया"
        result = sanitize_single_line(text_with_zwj)
        assert "\u200D" in result  # ZWJ preserved

    def test_preserves_emojis(self):
        """Emojis should be preserved."""
        assert sanitize_single_line("Hello 😊 World") == "Hello 😊 World"
        assert sanitize_single_line("Coffee ☕ Meeting 📅") == "Coffee ☕ Meeting 📅"
        assert sanitize_single_line("🎉🎊🎈") == "🎉🎊🎈"

    def test_preserves_accented_characters(self):
        """Accented characters must be preserved."""
        assert sanitize_single_line("Café résumé") == "Café résumé"
        assert sanitize_single_line("naïve Zürich") == "naïve Zürich"
        assert sanitize_single_line("São Paulo") == "São Paulo"

    def test_preserves_chinese_text(self):
        """Chinese characters must be preserved."""
        assert sanitize_single_line("你好世界") == "你好世界"
        assert sanitize_single_line("今天天气很好") == "今天天气很好"

    def test_preserves_arabic_text(self):
        """Arabic text and RTL markers must be preserved."""
        assert sanitize_single_line("مرحبا بك") == "مرحبا بك"
        assert sanitize_single_line("السلام عليكم") == "السلام عليكم"

    def test_preserves_punctuation(self):
        """Standard punctuation should be preserved."""
        assert sanitize_single_line("Hello, World!") == "Hello, World!"
        assert sanitize_single_line("Test: value; another-one") == "Test: value; another-one"
        assert sanitize_single_line("Quote 'this' and \"that\"") == "Quote 'this' and \"that\""

    def test_preserves_currency_symbols(self):
        """Currency symbols should be preserved."""
        assert sanitize_single_line("Price: $100 €50 ₹500") == "Price: $100 €50 ₹500"

    def test_handles_empty_string(self):
        """Empty strings should return empty."""
        assert sanitize_single_line("") == ""
        assert sanitize_single_line("   ") == ""

    def test_handles_whitespace_only(self):
        """Whitespace-only strings should become empty."""
        assert sanitize_single_line("   \t\n   ") == ""

    def test_handles_very_long_strings(self):
        """Long strings should be processed correctly."""
        long_text = "A" * 10000
        result = sanitize_single_line(long_text)
        assert result == long_text
        assert len(result) == 10000


# ══════════════════════════════════════════════════════════════════════════════
# Multi-Line Sanitization Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestSanitizeMultiline:
    """Test sanitize_multiline() for transcription content."""

    def test_preserves_newlines(self):
        """Newlines should be preserved in multi-line text."""
        assert sanitize_multiline("Line 1\nLine 2\nLine 3") == "Line 1\nLine 2\nLine 3"

    def test_preserves_tabs(self):
        """Tabs should be preserved for indentation."""
        assert sanitize_multiline("Indented:\n\tLine 1\n\tLine 2") == "Indented:\n\tLine 1\n\tLine 2"

    def test_removes_control_characters_but_keeps_newlines(self):
        """Control chars removed, but \n and \t preserved."""
        # Note: trailing whitespace on each line is removed by design
        assert sanitize_multiline("Line 1\x00\nLine 2\x01") == "Line 1\nLine 2"

    def test_normalizes_excessive_newlines(self):
        """More than 2 consecutive newlines should become exactly 2."""
        assert sanitize_multiline("Para 1\n\n\n\nPara 2") == "Para 1\n\nPara 2"
        assert sanitize_multiline("Text\n\n\n\n\n\nMore") == "Text\n\nMore"

    def test_preserves_double_newline_for_paragraphs(self):
        """Double newlines (paragraph breaks) should be preserved."""
        assert sanitize_multiline("Para 1\n\nPara 2") == "Para 1\n\nPara 2"

    def test_removes_trailing_whitespace_per_line(self):
        """Each line should have trailing whitespace removed."""
        assert sanitize_multiline("Line 1   \nLine 2  ") == "Line 1\nLine 2"

    def test_normalizes_spaces_per_line(self):
        """Multiple spaces on same line should be normalized."""
        assert sanitize_multiline("Too    many\nspaces    here") == "Too many\nspaces here"

    def test_strips_overall_leading_trailing_whitespace(self):
        """Overall text should be trimmed."""
        assert sanitize_multiline("\n\n  Text  \n\n") == "Text"

    def test_preserves_hindi_multiline(self):
        """Hindi text with newlines should be preserved."""
        hindi_text = "नमस्ते\nआज मौसम अच्छा है"
        assert sanitize_multiline(hindi_text) == hindi_text

    def test_preserves_emojis_multiline(self):
        """Emojis with newlines should work."""
        emoji_text = "Hello 😊\nWorld ☕"
        assert sanitize_multiline(emoji_text) == emoji_text

    def test_handles_empty_multiline(self):
        """Empty multi-line input should return empty."""
        assert sanitize_multiline("") == ""
        assert sanitize_multiline("\n\n\n") == ""

    def test_mixed_language_multiline(self):
        """Mixed English/Hindi multi-line text should work."""
        mixed = "Hello everyone\nआज हम discuss करेंगे\nProject updates"
        result = sanitize_multiline(mixed)
        assert result == mixed


# ══════════════════════════════════════════════════════════════════════════════
# Search Query Sanitization Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestSanitizeSearchQuery:
    """Test sanitize_search_query() for search inputs."""

    def test_removes_control_characters(self):
        """Control characters should be removed from search."""
        assert sanitize_search_query("hello\x00world") == "hello world"

    def test_removes_newlines(self):
        """Newlines should be removed from search queries."""
        assert sanitize_search_query("term1\nterm2") == "term1 term2"

    def test_removes_tabs(self):
        """Tabs should be removed from search."""
        assert sanitize_search_query("term\tquery") == "term query"

    def test_removes_zero_width_joiners_from_search(self):
        """ZWJ/ZWNJ are removed in search (more aggressive)."""
        # In search, we're more aggressive since these complicate matching
        query_with_zwj = "test\u200Dquery"
        result = sanitize_search_query(query_with_zwj)
        assert "\u200D" not in result

    def test_preserves_basic_text(self):
        """Basic search terms should work."""
        assert sanitize_search_query("meeting notes") == "meeting notes"
        assert sanitize_search_query("project-update") == "project-update"

    def test_preserves_emojis_in_search(self):
        """Emojis can be in search queries."""
        assert sanitize_search_query("coffee ☕") == "coffee ☕"

    def test_preserves_accents_in_search(self):
        """Accented characters preserved in search."""
        assert sanitize_search_query("café") == "café"

    def test_preserves_hindi_in_search(self):
        """Hindi text should work in search."""
        assert sanitize_search_query("नमस्ते") == "नमस्ते"

    def test_normalizes_spaces_in_search(self):
        """Multiple spaces should be normalized."""
        assert sanitize_search_query("too    many     spaces") == "too many spaces"

    def test_handles_empty_search(self):
        """Empty search should return empty."""
        assert sanitize_search_query("") == ""
        assert sanitize_search_query("   ") == ""


# ══════════════════════════════════════════════════════════════════════════════
# Edge Cases and Security Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestEdgeCasesAndSecurity:
    """Test edge cases and potential security issues."""

    def test_prevents_homograph_attack_via_bidi(self):
        """Bidirectional overrides can create visual spoofing."""
        # Example: "admin" with RLO could appear as something else
        malicious = "ad\u202Emin"
        result = sanitize_single_line(malicious)
        assert "\u202E" not in result

    def test_handles_mixed_control_and_legitimate(self):
        """Mix of control chars and legitimate text."""
        text = "Hello\x00 नमस्ते\x01 World 😊\x02"
        result = sanitize_single_line(text)
        assert "Hello नमस्ते World 😊" in result
        assert "\x00" not in result
        assert "\x01" not in result
        assert "\x02" not in result

    def test_preserves_mathematical_symbols(self):
        """Mathematical and scientific symbols should work."""
        assert sanitize_single_line("E=mc² ∑ ∫ ∂") == "E=mc² ∑ ∫ ∂"

    def test_preserves_various_quotes(self):
        """Different quote styles should be preserved."""
        assert sanitize_single_line("'single' \"double\" «guillemet»") == "'single' \"double\" «guillemet»"

    def test_handles_only_control_characters(self):
        """String of only control chars should become empty."""
        assert sanitize_single_line("\x00\x01\x02\x03") == ""

    def test_does_not_double_space_on_control_char_removal(self):
        """Removing control chars shouldn't create excessive spaces."""
        text = "Word\x00Another\x01Third"
        result = sanitize_single_line(text)
        # Should normalize to single spaces
        assert "  " not in result
