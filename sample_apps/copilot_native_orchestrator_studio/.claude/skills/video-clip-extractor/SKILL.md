---
name: video-clip-extractor 
description: Extracts clips from video files based on time ranges (HH:MM:SS or seconds). Uses ffmpeg for fast, lossless segment extraction. Supports single or multiple time segments, optional re-encoding, and batch extraction from SRT/timestamp lists.Integrates with Video Q&A to extract cited segments.
---

# video-clip-extractor Skill

Extract video fragments based on time segments using ffmpeg.

## When to use this skill

- User wants to extract a clip from a specific time range in a video
- User wants to cut a video segment between two timestamps
- User has Video Q&A results with `[HH:MM:SS]` citations and wants to watch those segments
- User wants to split a video into multiple clips based on a list of time ranges
- User wants to extract segments around specific keyframes or events

## Features

- **Fast extraction**: Uses ffmpeg stream copy (no re-encoding) for near-instant clips
- **Re-encode option**: `--reencode` for frame-accurate cuts (slower but precise)
- **Multiple segments**: Extract several clips in one command via `--segments`
- **HH:MM:SS format**: Accepts `HH:MM:SS`, `MM:SS`, or raw seconds
- **Duration or end-time**: Specify `--end` (end timestamp) or `--duration` (length)
- **Batch from file**: Read segment list from a JSON file with `--batch`
- **Output to gallery**: Clips saved to the output directory for UI preview

---

# Usage

## Extract a single clip

```powershell
python <PATH_TO_SKILL>/video_clip_extractor.py --input video.mp4 --start 00:01:30 --end 00:02:45
```

## Extract using duration

```powershell
python <PATH_TO_SKILL>/video_clip_extractor.py --input video.mp4 --start 00:05:00 --duration 30
```

## Extract multiple segments

```powershell
python <PATH_TO_SKILL>/video_clip_extractor.py --input video.mp4 --segments "00:01:00-00:02:00,00:05:30-00:06:15"
```

## Batch extraction from JSON file

```json
[
  {"start": "00:01:00", "end": "00:02:00", "label": "intro"},
  {"start": "00:05:30", "end": "00:06:15", "label": "demo"}
]
```

```powershell
python <PATH_TO_SKILL>/video_clip_extractor.py --input video.mp4 --batch segments.json
```

## Re-encode for frame-accurate cuts

```powershell
python <PATH_TO_SKILL>/video_clip_extractor.py --input video.mp4 --start 00:01:30 --end 00:02:45 --reencode
```

---

# CLI Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--input PATH` | (required) | Input video file |
| `--start TIME` | - | Start timestamp (HH:MM:SS, MM:SS, or seconds) |
| `--end TIME` | - | End timestamp |
| `--duration SECS` | - | Duration in seconds (alternative to `--end`) |
| `--segments STR` | - | Comma-separated list of `start-end` ranges |
| `--batch PATH` | - | JSON file with segment definitions |
| `--output PATH` | auto | Output file path (auto-generated if omitted) |
| `--output-dir PATH` | auto | Directory for output clips |
| `--reencode` | off | Re-encode for frame-accurate cuts (slower) |
| `--format` | mp4 | Output format (mp4, mkv, webm) |

---

# Integration

This skill integrates with:
- **Video Q&A**: Extract clips from cited `[HH:MM:SS]` timestamps in answers
- **Streamlit UI**: Clip extraction tab with video preview
- **React UI**: Clip extraction page with inline playback
- **FastAPI**: `/api/extract-clip` endpoint
