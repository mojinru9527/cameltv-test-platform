"""Compressed pixels are not text; known secrets and real metadata still block."""

import struct
import zlib

import pytest

from app.aiqe.services.evidence_redactor import scan_bytes
from app.services.sports_qa_png import SIGNATURE, scan_png
from app.services.execution_evidence_store import EvidenceStoreError


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def image(metadata=b""):
    pixels = b"random-pixels@fixture.example"
    header = struct.pack(">IIBBBBB", len(pixels), 1, 8, 0, 0, 0, 0)
    return (
        SIGNATURE
        + chunk(b"IHDR", header)
        + metadata
        + chunk(b"IDAT", zlib.compress(b"\0" + pixels, level=0))
        + chunk(b"IEND", b"")
    )


def test_compressed_pixel_regex_hit_is_not_a_text_secret():
    content = image()
    assert scan_bytes(content)  # Old blanket byte->UTF8 scan rejected this valid PNG.
    assert scan_png(content) == []


def test_actual_metadata_and_known_secrets_still_rejected():
    assert scan_png(image(chunk(b"tEXt", b"Comment\0private@fixture.example")))
    assert "known_secret" in scan_png(image(), known_secrets=["random-pixels"])
    secret = "fixture-private-cookie-0123456789" * 8
    compressed_metadata = chunk(b"zTXt", b"Comment\0\0" + zlib.compress(secret.encode()))
    assert "known_secret" in scan_png(image(compressed_metadata), known_secrets=iter([secret]))


def test_damaged_png_cannot_be_marked_sanitized():
    damaged = bytearray(image())
    damaged[-1] ^= 1
    with pytest.raises(EvidenceStoreError, match="checksum"):
        scan_png(bytes(damaged))
