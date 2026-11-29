#!/usr/bin/env bash
# Encode the timestamped screencast frames from tools/tour_console.mjs into a
# real-time 1920x1080 MP4. Frame arrival times define the durations, so camera
# moves play at the speed they were filmed even though Chrome only emits a frame
# when the compositor changes.
#
#   bash tools/encode_tour.sh [frames-dir] [out.mp4]
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRAMES="${1:-$REPO/out/tour-frames}"
OUT="${2:-$REPO/demo/shift-buddy-handover-demo-gui.mp4}"

[ -f "$FRAMES/meta.json" ] || { echo "FAIL: no meta.json in $FRAMES" >&2; exit 1; }

python3 - "$FRAMES" <<'PY'
import json, pathlib, sys
frames = pathlib.Path(sys.argv[1]).resolve()
meta = json.loads((frames / "meta.json").read_text())
stamps = meta.get("stamps") or []
if len(stamps) < 30:
    raise SystemExit(f"FAIL: only {len(stamps)} frames captured")
files = sorted(frames.glob("frame_*.jpg"))
if len(files) != len(stamps):
    raise SystemExit(f"FAIL: {len(files)} files vs {len(stamps)} stamps")
lines = []
for i, s in enumerate(stamps):
    if i + 1 < len(stamps):
        dur = max(1 / 60, stamps[i + 1]["t"] - s["t"])
    else:
        dur = max(0.8, float(meta.get("duration") or 0) - s["t"] + 0.1)
    lines.append(f"file '{files[i]}'")
    lines.append(f"duration {dur:.4f}")
lines.append(f"file '{files[-1]}'")
(frames / "concat.txt").write_text("\n".join(lines) + "\n")
print(f"concat: {len(files)} frames, {stamps[-1]['t']:.2f}s of stamps")
PY

mkdir -p "$(dirname "$OUT")"
ffmpeg -hide_banner -loglevel warning -y \
  -fflags +genpts -f concat -safe 0 -i "$FRAMES/concat.txt" \
  -vf "fps=30,scale=1920:1080:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p" \
  -c:v libx264 -preset slow -crf 22 -profile:v high -level 4.1 -pix_fmt yuv420p -color_range tv \
  -movflags +faststart -an "$OUT"

ffprobe -v error -show_entries format=duration,size \
  -show_entries stream=codec_name,width,height,r_frame_rate,pix_fmt \
  -of default=noprint_wrappers=1 "$OUT"
