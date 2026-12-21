"""The CPU pipeline steps: detect faces, prepare model inputs, rebuild the final video.

Each step reads what it needs, does the heavy work without holding a database
transaction, then re-checks the job (it may have been cancelled) before saving results.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import ArtifactRole, FaceTrack, Job, MediaFile
from app.domain.jobs import JobStatus
from app.media.composite import composite
from app.media.crop import CropBox, plan_crop_boxes
from app.media.faces import FaceDetector, YuNetDetector, detect_tracks, even, visible_segments
from app.media.ffmpeg import FrameReader, FrameWriter, MediaProcessingError, run_ffmpeg
from app.media.probe import MediaProbeError, probe_file
from app.repositories import media as media_repo
from app.services import artifacts
from app.services import jobs as jobs_service
from app.workers.context import PipelineError, TaskContext

logger = get_logger("app.workers.pipeline")

SYNTHETIC_MEDIA_NOTICE = "AI-generated lip-sync video made with TuneLips (synthetic media)"


def _upload_path(ctx: TaskContext, db_media: MediaFile | None, what: str) -> Path:
    if db_media is None:
        raise PipelineError("input_missing", f"The uploaded {what} is no longer available.")
    return ctx.storage.local_path(db_media.storage_key)


def _artifact_path(ctx: TaskContext, job: Job, role: ArtifactRole) -> Path:
    with ctx.session() as db:
        media = media_repo.job_artifact(db, job.id, role.value)
        if media is None:
            raise PipelineError("input_missing", "A prepared file is missing.", retryable=False)
        return ctx.storage.local_path(media.storage_key)


def processing_size(width: int, height: int, settings: Settings) -> tuple[int, int]:
    """Size of the processed video: the original, scaled down (keeping the aspect ratio)
    to fit the processing limit (1080p by default), with even dimensions for H.264."""
    landscape = width >= height
    max_w = settings.processing_max_long_side if landscape else settings.processing_max_short_side
    max_h = settings.processing_max_short_side if landscape else settings.processing_max_long_side
    scale = min(1.0, max_w / width, max_h / height)
    return even(width * scale), even(height * scale)


# --- step 1: validating -> awaiting_face_selection ---------------------------------


def detect(ctx: TaskContext, detector: FaceDetector | None = None) -> None:
    settings = ctx.settings
    with ctx.session() as db:
        job = ctx.load_job(db)
        video = db.get(MediaFile, job.video_file_id) if job.video_file_id else None
        audio = db.get(MediaFile, job.audio_file_id) if job.audio_file_id else None
        video_path = _upload_path(ctx, video, "video")
        _upload_path(ctx, audio, "song")
        if video is None or audio is None:  # checked by _upload_path
            raise PipelineError("input_missing", "An uploaded file is missing.")
        vprobe = video.probe or {}
        aprobe = audio.probe or {}

    vinfo = vprobe.get("video") or {}
    width, height = int(vinfo.get("display_width", 0)), int(vinfo.get("display_height", 0))
    video_duration = float(vprobe.get("duration_seconds") or 0.0)
    song_duration = float(aprobe.get("duration_seconds") or 0.0)
    if width <= 0 or height <= 0 or video_duration <= 0:
        raise PipelineError("unreadable_media", "The video could not be read.")

    fps = settings.processing_fps
    duration = min(song_duration, settings.max_media_duration_seconds)
    looped = video_duration + 1.0 / fps < duration
    used = min(video_duration, duration)
    warnings = []
    if looped:
        warnings.append(
            f"The song ({duration:.0f} s) is longer than the video ({video_duration:.0f} s), "
            "so the video will repeat."
        )
    elif video_duration > duration + 0.5:
        warnings.append(
            f"The video ({video_duration:.0f} s) is longer than the song ({duration:.0f} s). "
            "The result will be as long as the song."
        )

    out_w, out_h = processing_size(width, height, settings)
    if (out_w, out_h) != (width, height):
        warnings.append(
            f"The video is {width}x{height}. It will be processed and returned at {out_w}x{out_h}."
        )

    detector = detector or YuNetDetector(settings.face_model_path, settings.face_score_threshold)
    tracks = detect_tracks(
        settings.ffmpeg_binary,
        video_path,
        width,
        height,
        used,
        detector,
        sample_fps=settings.face_detection_fps,
        analysis_width=settings.face_detection_width,
        progress=lambda f: ctx.progress(f * 0.9),
    )
    if not tracks:
        raise PipelineError(
            "no_face_found",
            "No face was found. Use a video where the singer's face is clearly visible.",
        )

    tracks_file = ctx.scratch / "face_tracks.json"
    tracks_file.write_text(
        json.dumps(
            {
                "sample_fps": settings.face_detection_fps,
                "tracks": [
                    {"index": t.index, "detections": [d.as_list() for d in t.detections]}
                    for t in tracks
                ],
            }
        ),
        encoding="utf-8",
    )
    thumbs: dict[int, Path] = {}
    for track in tracks:
        if track.thumbnail is not None:
            ok, encoded = cv2.imencode(".jpg", track.thumbnail, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if ok:
                path = ctx.scratch / f"face_{track.index}.jpg"
                path.write_bytes(encoded.tobytes())
                thumbs[track.index] = path

    with ctx.session() as db:
        job = ctx.load_job(db)
        artifacts.store_artifact(
            db, ctx.storage, settings, job, ArtifactRole.FACE_TRACKS, tracks_file,
            content_type="application/json", extension="json",
        )  # fmt: skip
        for old in db.query(FaceTrack).filter(FaceTrack.job_id == job.id):
            db.delete(old)
        artifacts_by_track = {}
        for index, path in thumbs.items():
            artifacts_by_track[index] = artifacts.store_artifact(
                db, ctx.storage, settings, job, ArtifactRole.FACE_THUMBNAIL, path,
                content_type="image/jpeg", extension="jpg", replace=False,
            )  # fmt: skip
        rows = []
        for track in tracks:
            segments = visible_segments(track.detections, settings.face_detection_fps)
            visible = sum(b - a for a, b in segments)
            max_px = int(max(max(d.w * width, d.h * height) for d in track.detections))
            flags = []
            if max_px < settings.min_face_px:
                flags.append("small_face")
            if visible < 0.5 * used:
                flags.append("partly_visible")
            avg = {
                k: round(sum(getattr(d, k) for d in track.detections) / len(track.detections), 4)
                for k in ("x", "y", "w", "h")
            }
            thumb = artifacts_by_track.get(track.index)
            row = FaceTrack(
                job_id=job.id,
                track_index=track.index,
                bbox=avg,
                segments=segments,
                detections=len(track.detections),
                max_face_px=max_px,
                quality_flags=flags,
                thumbnail_file_id=thumb.id if thumb else None,
            )
            db.add(row)
            rows.append(row)
        db.flush()
        job.plan = {
            "duration_seconds": round(duration, 3),
            "fps": fps,
            "frame_count": round(duration * fps),
            "video_duration_seconds": round(video_duration, 3),
            "video_looped": looped,
            "frame_width": width,
            "frame_height": height,
            "warnings": warnings,
        }
        if len(rows) == 1:
            job.selected_track_id = rows[0].id
        jobs_service.transition(
            db, job, JobStatus.AWAITING_FACE_SELECTION, data={"faces": len(rows)}
        )
        db.commit()


# --- step 2: preprocessing -> queued ----------------------------------------------


def prepare(ctx: TaskContext) -> None:
    settings = ctx.settings
    with ctx.session() as db:
        job = ctx.load_job(db)
        plan = dict(job.plan or {})
        track = db.get(FaceTrack, job.selected_track_id) if job.selected_track_id else None
        if track is None or track.job_id != job.id:
            raise PipelineError("no_face_selected", "No face was selected.")
        track_index = track.track_index
        video_path = _upload_path(ctx, db.get(MediaFile, job.video_file_id), "video")
        audio_path = _upload_path(ctx, db.get(MediaFile, job.audio_file_id), "song")
        tracks_path = _artifact_path(ctx, job, ArtifactRole.FACE_TRACKS)

    data = json.loads(tracks_path.read_text(encoding="utf-8"))
    detections = next(t["detections"] for t in data["tracks"] if t["index"] == track_index)
    fps = int(plan["fps"])
    duration = float(plan["duration_seconds"])
    looped = bool(plan["video_looped"])

    # 1. Base video: constant frame rate, song length (trimmed or looped), no audio.
    base = ctx.scratch / "base.mp4"
    loop_args = ["-stream_loop", "-1"] if looped else []
    out_w, out_h = processing_size(int(plan["frame_width"]), int(plan["frame_height"]), settings)
    run_ffmpeg(
        settings.ffmpeg_binary,
        [
            *loop_args,
            "-i", str(video_path),
            "-t", f"{duration:.3f}",
            "-an",
            "-vf", f"fps={fps},scale={out_w}:{out_h},setsar=1,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            str(base),
        ],
    )  # fmt: skip
    ctx.progress(0.3, force=True)
    try:
        base_probe = probe_file(base, settings.ffprobe_binary)
    except MediaProbeError:
        raise PipelineError(
            "processing_failed", "The video could not be prepared.", retryable=True
        ) from None
    if base_probe.video is None:
        raise PipelineError("processing_failed", "The video could not be prepared.", retryable=True)
    width, height = base_probe.video.width, base_probe.video.height
    frame_count = int(plan["frame_count"])

    # 2. Crop boxes and the face-crop video (the model's input).
    boxes = plan_crop_boxes(
        detections,
        frame_width=width,
        frame_height=height,
        fps=fps,
        frame_count=frame_count,
        source_duration=float(plan.get("video_duration_seconds", duration)),
        looped=looped,
    )
    crop_size = settings.face_crop_size
    crop_video = ctx.scratch / "face_crop.mp4"
    writer = FrameWriter(settings.ffmpeg_binary, crop_video, crop_size, crop_size, fps)
    try:
        with FrameReader(settings.ffmpeg_binary, base, width, height) as reader:
            for i, frame in enumerate(reader):
                box = boxes[min(i, len(boxes) - 1)]
                patch = frame[box.y : box.y + box.size, box.x : box.x + box.size]
                resized = cv2.resize(patch, (crop_size, crop_size), interpolation=cv2.INTER_AREA)
                writer.write(np.asarray(resized, dtype=np.uint8))
                if i % 25 == 0:
                    ctx.progress(0.3 + 0.5 * i / max(frame_count, 1))
        writer.close()
    except BaseException:
        writer.abort()
        raise
    boxes_file = ctx.scratch / "crop_boxes.json"
    boxes_file.write_text(
        json.dumps(
            {
                "fps": fps,
                "frame_count": frame_count,
                "frame_width": width,
                "frame_height": height,
                "crop_size": crop_size,
                "boxes": [b.as_list() for b in boxes],
            }
        ),
        encoding="utf-8",
    )

    # 3. Conditioning audio for the model: 16 kHz mono, loudness-normalised.
    #    (Vocal isolation runs on the GPU worker, per ADR-0002.)
    conditioning = ctx.scratch / "conditioning.wav"
    run_ffmpeg(
        settings.ffmpeg_binary,
        [
            "-i", str(audio_path),
            "-t", f"{duration:.3f}",
            "-vn", "-ac", "1", "-ar", "16000",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "pcm_s16le",
            str(conditioning),
        ],
    )  # fmt: skip
    ctx.progress(0.95, force=True)

    with ctx.session() as db:
        job = ctx.load_job(db)
        for role, path, ctype, ext in (
            (ArtifactRole.BASE_VIDEO, base, "video/mp4", "mp4"),
            (ArtifactRole.FACE_CROP_VIDEO, crop_video, "video/mp4", "mp4"),
            (ArtifactRole.CROP_BOXES, boxes_file, "application/json", "json"),
            (ArtifactRole.CONDITIONING_AUDIO, conditioning, "audio/wav", "wav"),
        ):
            artifacts.store_artifact(
                db, ctx.storage, settings, job, role, path, content_type=ctype, extension=ext
            )
        job.plan = {**plan, "base_width": width, "base_height": height, "crop_size": crop_size}
        jobs_service.transition(db, job, JobStatus.QUEUED, stage="waiting_for_gpu_worker")
        db.commit()


# --- step 3: reconstructing -> completed ------------------------------------------


def reconstruct(ctx: TaskContext) -> None:
    settings = ctx.settings
    with ctx.session() as db:
        job = ctx.load_job(db)
        plan = dict(job.plan or {})
        audio_path = _upload_path(ctx, db.get(MediaFile, job.audio_file_id), "song")
        base = _artifact_path(ctx, job, ArtifactRole.BASE_VIDEO)
        generated = _artifact_path(ctx, job, ArtifactRole.GENERATED_CROP_VIDEO)
        boxes_path = _artifact_path(ctx, job, ArtifactRole.CROP_BOXES)

    data: dict[str, Any] = json.loads(boxes_path.read_text(encoding="utf-8"))
    boxes = [CropBox(x, y, s, bool(v)) for x, y, s, v in data["boxes"]]
    width, height, fps = int(data["frame_width"]), int(data["frame_height"]), int(data["fps"])
    crop_size = int(data["crop_size"])
    duration = float(plan["duration_seconds"])
    output = ctx.scratch / "output.mp4"
    warnings: list[str] = []

    writer = FrameWriter(
        settings.ffmpeg_binary,
        output,
        width,
        height,
        fps,
        audio=audio_path,  # the ORIGINAL song, not the processed conditioning audio
        duration_seconds=duration,
        metadata={"comment": SYNTHETIC_MEDIA_NOTICE},
        preset="medium",
    )
    frames = 0
    missing = 0
    try:
        with (
            FrameReader(settings.ffmpeg_binary, base, width, height) as base_reader,
            FrameReader(settings.ffmpeg_binary, generated, crop_size, crop_size) as gen_reader,
        ):
            gen_frames = iter(gen_reader)
            for i, frame in enumerate(base_reader):
                box = boxes[i] if i < len(boxes) else CropBox(0, 0, 2, False)
                patch = next(gen_frames, None)
                if patch is None:
                    missing += 1
                    writer.write(frame)
                else:
                    writer.write(composite(frame, patch, box))
                frames += 1
                if i % 25 == 0:
                    ctx.progress(0.9 * i / max(len(boxes), 1))
        writer.close()
    except BaseException:
        writer.abort()
        raise
    if missing:
        warnings.append(f"The model returned {missing} fewer frames; those frames are unchanged.")

    try:
        result = probe_file(output, settings.ffprobe_binary)
    except MediaProbeError:
        raise PipelineError(
            "output_invalid", "The final video could not be read.", retryable=True
        ) from None
    tolerance = max(2.0 / fps, 0.25)
    if (
        result.video is None
        or result.audio is None
        or math.fabs(result.duration_seconds - duration) > tolerance
    ):
        logger.warning(
            "output_check_failed",
            expected=duration,
            actual=result.duration_seconds,
            has_audio=result.audio is not None,
        )
        raise PipelineError(
            "output_invalid", "The final video failed its quality check.", retryable=True
        )
    ctx.progress(0.97, force=True)

    with ctx.session() as db:
        job = ctx.load_job(db)
        media = artifacts.store_artifact(
            db, ctx.storage, settings, job, ArtifactRole.OUTPUT_VIDEO, output,
            content_type="video/mp4", extension="mp4",
        )  # fmt: skip
        job.metrics = {
            **(job.metrics or {}),
            "reconstruction": {
                "frames": frames,
                "duration_seconds": result.duration_seconds,
                "warnings": warnings,
            },
        }
        jobs_service.complete(db, ctx.storage, settings, job, media)
        db.commit()


STEPS = {
    JobStatus.VALIDATING: detect,
    JobStatus.PREPROCESSING: prepare,
    JobStatus.RECONSTRUCTING: reconstruct,
}

__all__ = ["STEPS", "MediaProcessingError", "PipelineError", "detect", "prepare", "reconstruct"]
