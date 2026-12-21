"""Unit tests for signing, sniffing, probing, crop planning, compositing and tracking."""

from __future__ import annotations

import numpy as np
import pytest

from app.core.signing import InvalidSignatureError, sign, verify
from app.media.composite import composite, feather_mask
from app.media.crop import CropBox, plan_crop_boxes
from app.media.faces import Detection, FaceTracker, visible_segments
from app.media.probe import parse_probe
from app.media.sniff import sniff_container

SECRET = "x" * 40


# --- signing ---------------------------------------------------------------------


def test_sign_and_verify_round_trip() -> None:
    token = sign(SECRET, "user-media", {"m": "abc"}, 60, now=1000)
    assert verify(SECRET, "user-media", token, now=1030) == {"m": "abc"}


@pytest.mark.parametrize(
    ("secret", "purpose", "now"),
    [
        ("y" * 40, "user-media", 1030),  # wrong secret
        (SECRET, "worker-upload", 1030),  # token used for another purpose
        (SECRET, "user-media", 1061),  # expired
    ],
)
def test_verify_rejects(secret: str, purpose: str, now: float) -> None:
    token = sign(SECRET, "user-media", {"m": "abc"}, 60, now=1000)
    with pytest.raises(InvalidSignatureError):
        verify(secret, purpose, token, now=now)  # type: ignore[arg-type]


@pytest.mark.parametrize("token", ["", "abc", "abc.", ".sig", "a.b.c"])
def test_verify_rejects_malformed(token: str) -> None:
    with pytest.raises(InvalidSignatureError):
        verify(SECRET, "user-media", token)


def test_tampered_payload_is_rejected() -> None:
    body, sig = sign(SECRET, "user-media", {"m": "abc"}, 60).split(".")
    tampered = body[:-2] + ("A" if body[-2] != "A" else "B") + body[-1]
    with pytest.raises(InvalidSignatureError):
        verify(SECRET, "user-media", f"{tampered}.{sig}")


# --- sniffing ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00", "iso_bmff"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "riff_wave"),
        (b"fLaC\x00\x00\x00\x22", "flac"),
        (b"ID3\x04\x00\x00\x00\x00", "mp3"),
        (b"\xff\xfb\x90\x64", "mp3"),
        (b"\xff\xf1\x50\x80", "adts"),
        (b"\x1a\x45\xdf\xa3\x01", "matroska"),
        (b"<html><body>", None),
        (b"MZ\x90\x00", None),  # a Windows executable renamed to .mp4
        (b"", None),
    ],
)
def test_sniff_container(head: bytes, expected: str | None) -> None:
    assert sniff_container(head) == expected


# --- probe parsing -----------------------------------------------------------------


def test_parse_probe_applies_rotation() -> None:
    raw = {
        "format": {"format_name": "mov,mp4,m4a", "duration": "12.5"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
                "avg_frame_rate": "30000/1001",
                "side_data_list": [{"rotation": -90}],
            },
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000", "channels": 2},
        ],
    }
    probe = parse_probe(raw)
    assert probe.duration_seconds == 12.5
    assert probe.video is not None and probe.audio is not None
    assert (probe.video.display_width, probe.video.display_height) == (1080, 1920)
    assert probe.video.rotation == 270
    assert probe.video.fps == pytest.approx(29.97, abs=0.01)
    assert probe.audio.sample_rate == 48000


def test_parse_probe_ignores_cover_art() -> None:
    raw = {
        "format": {"format_name": "mp3", "duration": "3.0"},
        "streams": [
            {"codec_type": "audio", "codec_name": "mp3", "sample_rate": "44100", "channels": 2},
            {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}},
        ],
    }
    assert parse_probe(raw).video is None


# --- crop planning -----------------------------------------------------------------

FACE = [0.4, 0.3, 0.2, 0.3, 0.9]  # x, y, w, h, score (normalised)


def test_crop_boxes_follow_face_and_stay_inside_frame() -> None:
    detections = [[0.0, *FACE], [1.0, 0.7, 0.3, 0.2, 0.3, 0.9]]  # face moves right
    boxes = plan_crop_boxes(
        detections, frame_width=640, frame_height=360, fps=10, frame_count=11,
        source_duration=1.0, looped=False, smoothing_frames=1,
    )  # fmt: skip
    assert len(boxes) == 11
    assert boxes[-1].x > boxes[0].x
    assert len({b.size for b in boxes}) == 1  # constant crop size
    for b in boxes:
        assert 0 <= b.x <= 640 - b.size and 0 <= b.y <= 360 - b.size
        assert b.size % 2 == 0 and b.visible


def test_long_gap_marks_frames_invisible() -> None:
    detections = [[0.0, *FACE], [5.0, *FACE]]  # unseen between 0.6 s and 4.4 s
    boxes = plan_crop_boxes(
        detections, frame_width=640, frame_height=360, fps=10, frame_count=51,
        source_duration=5.0, looped=False,
    )  # fmt: skip
    assert boxes[0].visible and boxes[50].visible
    assert not boxes[25].visible


def test_looped_video_reuses_source_detections() -> None:
    detections = [[0.0, *FACE], [0.9, *FACE]]
    boxes = plan_crop_boxes(
        detections, frame_width=640, frame_height=360, fps=10, frame_count=30,
        source_duration=1.0, looped=True,
    )  # fmt: skip
    assert all(b.visible for b in boxes)


def test_crop_box_never_exceeds_frame() -> None:
    detections = [[0.0, 0.0, 0.0, 1.0, 1.0, 0.9]]  # face fills the frame
    (box,) = plan_crop_boxes(
        detections, frame_width=320, frame_height=240, fps=10, frame_count=1,
        source_duration=1.0, looped=False,
    )  # fmt: skip
    assert box.size <= 240


# --- compositing -------------------------------------------------------------------


def test_feather_mask_is_one_in_centre_and_fades_out() -> None:
    mask = feather_mask(100)
    assert mask.shape == (100, 100, 1)
    assert mask[50, 50, 0] == pytest.approx(1.0)
    assert mask[0, 0, 0] < 0.1


def test_composite_identity_and_invisible() -> None:
    rng = np.random.default_rng(1)
    base = rng.integers(0, 255, (120, 160, 3), dtype=np.uint8)
    box = CropBox(x=40, y=20, size=64, visible=True)
    same = base[20:84, 40:104].copy()
    out = composite(base, same, box)
    assert np.abs(out.astype(int) - base.astype(int)).max() <= 1
    hidden = composite(base, np.zeros((64, 64, 3), np.uint8), CropBox(40, 20, 64, False))
    assert hidden is base


def test_composite_changes_only_the_box() -> None:
    base = np.zeros((120, 160, 3), np.uint8)
    out = composite(base, np.full((32, 32, 3), 255, np.uint8), CropBox(40, 20, 64, True))
    assert out[52, 72].min() > 200  # centre of the box is replaced
    assert out[0, 0].max() == 0 and out[110, 150].max() == 0  # outside untouched


# --- tracking ----------------------------------------------------------------------


def det(t: float, x: float, y: float = 0.3) -> Detection:
    return Detection(t, x, y, 0.15, 0.2, 0.9)


def test_tracker_keeps_two_people_apart() -> None:
    tracker = FaceTracker()
    for i in range(5):
        t = i * 0.5
        tracker.update(t, [det(t, 0.1 + i * 0.005), det(t, 0.7 - i * 0.005)])
    tracks = tracker.finish()
    assert len(tracks) == 2
    assert all(len(tr.detections) == 5 for tr in tracks)


def test_tracker_starts_new_track_after_long_gap() -> None:
    tracker = FaceTracker(max_gap_seconds=1.0)
    tracker.update(0.0, [det(0.0, 0.4)])
    tracker.update(0.5, [det(0.5, 0.4)])
    tracker.update(3.0, [det(3.0, 0.4)])
    tracker.update(3.5, [det(3.5, 0.4)])
    assert len(tracker.finish()) == 2


def test_tracker_drops_single_detection_noise() -> None:
    tracker = FaceTracker()
    for i in range(4):
        tracker.update(i * 0.5, [det(i * 0.5, 0.4)])
    tracker.update(1.0, [det(1.0, 0.9, 0.8)])  # one-off false positive
    assert len(tracker.finish()) == 1


def test_visible_segments_merge_close_detections() -> None:
    dets = [det(t, 0.4) for t in (0.0, 0.5, 1.0, 4.0, 4.5)]
    assert visible_segments(dets, sample_fps=2.0) == [[0.0, 1.5], [4.0, 5.0]]
