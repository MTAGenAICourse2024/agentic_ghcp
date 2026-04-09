#!/usr/bin/env python3
"""
Video Clip Extractor — Extract video segments by timestamp
============================================================
Uses ffmpeg to extract clips from videos based on time ranges.
Supports single clips, multiple segments, and batch JSON input.

Usage:
    # Single clip
    python video_clip_extractor.py --input video.mp4 --start 00:01:30 --end 00:02:45

    # Duration-based
    python video_clip_extractor.py --input video.mp4 --start 00:05:00 --duration 30

    # Multiple segments
    python video_clip_extractor.py --input video.mp4 --segments "00:01:00-00:02:00,00:05:30-00:06:15"

    # Batch from JSON
    python video_clip_extractor.py --input video.mp4 --batch segments.json

    # Re-encode for frame accuracy
    python video_clip_extractor.py --input video.mp4 --start 00:01:30 --end 00:02:45 --reencode
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional


# ============================================================================
# Time Parsing Utilities
# ============================================================================

def parse_timestamp(ts: str) -> float:
    """
    Parse a timestamp string to seconds.
    Accepts: HH:MM:SS, HH:MM:SS.mmm, MM:SS, SS, or raw float seconds.
    """
    ts = ts.strip()

    # Raw numeric (seconds)
    try:
        return float(ts)
    except ValueError:
        pass

    # HH:MM:SS or HH:MM:SS.mmm
    m = re.match(r"^(\d+):(\d{1,2}):(\d{1,2}(?:\.\d+)?)$", ts)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

    # MM:SS
    m = re.match(r"^(\d+):(\d{1,2}(?:\.\d+)?)$", ts)
    if m:
        return int(m.group(1)) * 60 + float(m.group(2))

    raise ValueError(f"Cannot parse timestamp: '{ts}'")


def seconds_to_ts(seconds: float) -> str:
    """Convert seconds to HH:MM:SS format."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def sanitize_filename(name: str) -> str:
    """Make a string safe for use as a filename."""
    return re.sub(r'[<>:"/\\|?*]', '_', name).strip()


# ============================================================================
# FFmpeg Clip Extraction
# ============================================================================

def check_ffmpeg() -> str:
    """Find ffmpeg executable. Returns path or raises."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    raise FileNotFoundError(
        "ffmpeg not found. Install it via: choco install ffmpeg (Windows) "
        "or apt install ffmpeg (Linux)."
    )


def extract_clip(
    input_path: str,
    start_seconds: float,
    end_seconds: Optional[float] = None,
    duration_seconds: Optional[float] = None,
    output_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    reencode: bool = False,
    output_format: str = "mp4",
    label: Optional[str] = None,
) -> Dict:
    """
    Extract a single clip from a video file.

    Returns dict with: path, start, end, duration, size_kb, success, error
    """
    ffmpeg = check_ffmpeg()
    input_file = Path(input_path)
    if not input_file.is_file():
        return {"success": False, "error": f"Input file not found: {input_path}"}

    # Calculate end/duration
    if end_seconds is not None:
        clip_duration = end_seconds - start_seconds
    elif duration_seconds is not None:
        clip_duration = duration_seconds
        end_seconds = start_seconds + duration_seconds
    else:
        return {"success": False, "error": "Must provide --end or --duration"}

    if clip_duration <= 0:
        return {"success": False, "error": f"Invalid duration: {clip_duration:.1f}s (start={start_seconds}, end={end_seconds})"}

    # Build output path
    if not output_path:
        stem = input_file.stem
        start_tag = seconds_to_ts(start_seconds).replace(":", "")
        end_tag = seconds_to_ts(end_seconds).replace(":", "")
        label_tag = f"_{sanitize_filename(label)}" if label else ""
        clip_name = f"{stem}_clip_{start_tag}_{end_tag}{label_tag}.{output_format}"

        if output_dir:
            out_dir = Path(output_dir)
        else:
            out_dir = input_file.parent / f"{stem}_clips"
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / clip_name)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    # Build ffmpeg command
    cmd = [ffmpeg, "-y", "-ss", str(start_seconds), "-i", str(input_path)]

    if reencode:
        # Re-encode for frame-accurate cuts
        cmd += ["-t", str(clip_duration), "-c:v", "libx264", "-c:a", "aac",
                "-preset", "fast", "-crf", "23"]
    else:
        # Stream copy (fast, may not be frame-accurate)
        cmd += ["-t", str(clip_duration), "-c", "copy", "-avoid_negative_ts", "make_zero"]

    cmd.append(output_path)

    print(f"   Extracting: {seconds_to_ts(start_seconds)} -> {seconds_to_ts(end_seconds)} "
          f"({clip_duration:.1f}s){' [re-encode]' if reencode else ' [stream copy]'}")

    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
        )
        if proc.returncode != 0:
            return {
                "success": False,
                "error": f"ffmpeg error (exit {proc.returncode}): {proc.stderr[-500:]}",
                "start": seconds_to_ts(start_seconds),
                "end": seconds_to_ts(end_seconds),
            }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "ffmpeg timed out after 300s"}

    out_file = Path(output_path)
    if not out_file.is_file() or out_file.stat().st_size == 0:
        return {"success": False, "error": "Output file not created or empty"}

    size_kb = round(out_file.stat().st_size / 1024, 1)
    print(f"   -> {out_file.name} ({size_kb} KB)")

    return {
        "success": True,
        "path": str(out_file),
        "name": out_file.name,
        "start": seconds_to_ts(start_seconds),
        "end": seconds_to_ts(end_seconds),
        "duration": round(clip_duration, 1),
        "size_kb": size_kb,
        "reencode": reencode,
    }


# ============================================================================
# Multi-Segment Extraction
# ============================================================================

def parse_segments(segments_str: str) -> List[Dict]:
    """
    Parse comma-separated segments like: '00:01:00-00:02:00,00:05:30-00:06:15'
    Returns list of dicts with start/end seconds.
    """
    segments = []
    for part in segments_str.split(","):
        part = part.strip()
        if not part:
            continue
        # Try start-end format
        m = re.match(r"^(.+?)\s*[-–]\s*(.+)$", part)
        if m:
            segments.append({
                "start": parse_timestamp(m.group(1)),
                "end": parse_timestamp(m.group(2)),
            })
        else:
            raise ValueError(f"Cannot parse segment: '{part}'. Expected 'start-end' format.")
    return segments


def load_batch_file(batch_path: str) -> List[Dict]:
    """
    Load segments from a JSON file.
    Expected format: [{"start": "HH:MM:SS", "end": "HH:MM:SS", "label": "optional"}, ...]
    """
    with open(batch_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    segments = []
    for item in raw:
        seg = {
            "start": parse_timestamp(item["start"]),
            "end": parse_timestamp(item["end"]),
        }
        if "label" in item:
            seg["label"] = item["label"]
        if "duration" in item:
            seg["end"] = seg["start"] + float(item["duration"])
        segments.append(seg)
    return segments


def extract_multiple(
    input_path: str,
    segments: List[Dict],
    output_dir: Optional[str] = None,
    reencode: bool = False,
    output_format: str = "mp4",
) -> Dict:
    """
    Extract multiple clips from a video.
    Returns summary with list of results.
    """
    results = []
    for i, seg in enumerate(segments, 1):
        print(f"\n[Clip {i}/{len(segments)}]")
        r = extract_clip(
            input_path=input_path,
            start_seconds=seg["start"],
            end_seconds=seg.get("end"),
            duration_seconds=seg.get("duration"),
            output_dir=output_dir,
            reencode=reencode,
            output_format=output_format,
            label=seg.get("label", f"clip{i}"),
        )
        results.append(r)

    succeeded = sum(1 for r in results if r["success"])
    return {
        "success": succeeded > 0,
        "total": len(segments),
        "succeeded": succeeded,
        "failed": len(segments) - succeeded,
        "clips": results,
    }


# ============================================================================
# CLI Entry Point
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Extract video clips by timestamp using ffmpeg",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --input video.mp4 --start 00:01:30 --end 00:02:45
  %(prog)s --input video.mp4 --start 00:05:00 --duration 30
  %(prog)s --input video.mp4 --segments "00:01:00-00:02:00,00:05:30-00:06:15"
  %(prog)s --input video.mp4 --batch segments.json --reencode
        """,
    )
    parser.add_argument("--input", required=True, help="Input video file path")
    parser.add_argument("--start", help="Start timestamp (HH:MM:SS, MM:SS, or seconds)")
    parser.add_argument("--end", help="End timestamp")
    parser.add_argument("--duration", type=float, help="Clip duration in seconds")
    parser.add_argument("--segments", help='Comma-separated ranges: "00:01:00-00:02:00,00:05:30-00:06:15"')
    parser.add_argument("--batch", help="Path to JSON file with segment definitions")
    parser.add_argument("--output", help="Output file path (single clip mode)")
    parser.add_argument("--output-dir", help="Output directory for clips")
    parser.add_argument("--reencode", action="store_true", help="Re-encode for frame-accurate cuts")
    parser.add_argument("--format", default="mp4", choices=["mp4", "mkv", "webm"],
                        help="Output format (default: mp4)")

    args = parser.parse_args()

    # Validate input
    if not Path(args.input).is_file():
        print(f"Error: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    try:
        check_ffmpeg()
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  Video Clip Extractor")
    print(f"  Input: {args.input}")
    print(f"  Mode:  {'Re-encode' if args.reencode else 'Stream copy (fast)'}")
    print(f"{'='*60}")

    # Determine mode
    if args.batch:
        # Batch from JSON
        segments = load_batch_file(args.batch)
        print(f"\n  Loaded {len(segments)} segments from {args.batch}")
        result = extract_multiple(
            args.input, segments,
            output_dir=args.output_dir,
            reencode=args.reencode,
            output_format=args.format,
        )
    elif args.segments:
        # Multiple segments from command line
        segments = parse_segments(args.segments)
        print(f"\n  Parsed {len(segments)} segments")
        result = extract_multiple(
            args.input, segments,
            output_dir=args.output_dir,
            reencode=args.reencode,
            output_format=args.format,
        )
    elif args.start:
        # Single clip
        start_sec = parse_timestamp(args.start)
        end_sec = parse_timestamp(args.end) if args.end else None
        result = extract_clip(
            input_path=args.input,
            start_seconds=start_sec,
            end_seconds=end_sec,
            duration_seconds=args.duration,
            output_path=args.output,
            output_dir=args.output_dir,
            reencode=args.reencode,
            output_format=args.format,
        )
    else:
        parser.error("Must provide --start, --segments, or --batch")
        return

    # Print summary
    print(f"\n{'='*60}")
    if isinstance(result.get("clips"), list):
        print(f"  Results: {result['succeeded']}/{result['total']} clips extracted")
        for clip in result["clips"]:
            status = "OK" if clip["success"] else "FAIL"
            if clip["success"]:
                print(f"    [{status}] {clip['name']} ({clip['start']} -> {clip['end']}, {clip['size_kb']} KB)")
            else:
                print(f"    [{status}] {clip.get('error', 'Unknown error')}")
    else:
        if result["success"]:
            print(f"  Clip: {result['name']}")
            print(f"  Range: {result['start']} -> {result['end']} ({result['duration']}s)")
            print(f"  Size: {result['size_kb']} KB")
            print(f"  Path: {result['path']}")
        else:
            print(f"  Error: {result['error']}")
    print(f"{'='*60}\n")

    # Output JSON for programmatic use
    print(json.dumps(result, indent=2))

    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
