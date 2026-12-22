#!/bin/zsh
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null || ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
    echo 'Install uv and FFmpeg first with "brew install uv ffmpeg".'
    exit 1
fi
exec uv run --locked app.py --port 0
