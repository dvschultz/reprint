#!/bin/bash
# Build from the unmodified FFmpeg source in the current working directory.
# This script is included with the source archive in the installed app.
set -euo pipefail
case "${REPRINT_ARCH:-$(uname -m)}" in
  x86_64)
    export MACOSX_DEPLOYMENT_TARGET=12.0
    nasm=$(command -v nasm) || { echo "Install NASM to build Intel video tools." >&2; exit 1; }
    set -- --arch=x86_64 --cc="clang -arch x86_64" --x86asmexe="$nasm"
    if [[ "$(uname -m)" == arm64 ]]; then
      set -- "$@" --enable-cross-compile --target-os=darwin
    fi
    ;;
  arm64) export MACOSX_DEPLOYMENT_TARGET=14.0; set -- ;;
  *) echo "Unsupported Mac architecture" >&2; exit 1 ;;
esac
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
./configure "$@" --disable-autodetect --disable-network --disable-doc --disable-debug \
  --disable-ffplay --disable-avdevice --disable-protocols --enable-protocol=file,pipe \
  --disable-muxers --enable-muxer=image2,image2pipe,rawvideo,null,mjpeg \
  --disable-encoders --enable-encoder=png,mjpeg,rawvideo,wrapped_avframe \
  --disable-demuxers --enable-demuxer=mov,matroska,avi,mxf,mpegps,mpegts,asf,flv,ogg,dv \
  --enable-zlib --enable-bzlib --enable-iconv --enable-videotoolbox
make -j"$(sysctl -n hw.ncpu)" EXTRALIBS=-liconv ffmpeg ffprobe
