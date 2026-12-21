"""Identify a file's container from its first bytes (magic numbers), not its name."""

from __future__ import annotations

from typing import Literal

Container = Literal["iso_bmff", "riff_wave", "mp3", "flac", "adts", "matroska"]

SNIFF_BYTES = 16


def sniff_container(head: bytes) -> Container | None:
    """Return the container family for the first bytes of a file, or None if unknown."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "iso_bmff"  # MP4, MOV, M4A
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "riff_wave"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"  # MKV / WebM (not accepted in the MVP)
    if head[:3] == b"ID3":
        return "mp3"
    if len(head) >= 2 and head[0] == 0xFF:
        second = head[1]
        if second & 0xF6 == 0xF0:
            return "adts"  # raw AAC: sync word, layer bits 00
        if second & 0xE0 == 0xE0 and second & 0x06 != 0:
            return "mp3"  # MPEG audio frame sync with a valid layer
    return None
