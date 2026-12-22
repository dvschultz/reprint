#!/bin/bash
# Build from the unmodified FFmpeg source in the current working directory.
# This script is included with the source archive in the installed app.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin MACOSX_DEPLOYMENT_TARGET=14.0
./configure --disable-autodetect --disable-network --disable-doc --disable-debug \
  --disable-ffplay --disable-avdevice --disable-protocols --enable-protocol=file,pipe \
  --disable-muxers --enable-muxer=image2,image2pipe,rawvideo,null,mjpeg \
  --disable-encoders --enable-encoder=png,mjpeg,rawvideo,wrapped_avframe \
  --disable-demuxers --enable-demuxer=mov,matroska,avi,mxf,mpegps,mpegts,asf,flv,ogg,dv \
  --enable-zlib --enable-bzlib --enable-iconv --enable-videotoolbox
make -j"$(sysctl -n hw.ncpu)" EXTRALIBS=-liconv ffmpeg ffprobe
