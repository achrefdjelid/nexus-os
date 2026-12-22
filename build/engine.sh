#!/usr/bin/env bash
# Fetch the engine of the built-in assistant: llama.cpp (MIT licence), the project's own build for processors, into
# .work/llama. One fixed release with a fixed checksum; only the server and the libraries it loads are kept.
source "$(dirname "$0")/lib.sh"
BUILD=b13633; SUM=73c72ce18b9dddf005ae646060745fa8c491e4f4b37f5749274b67464ee4e4d6
F="$WORK/llama-$BUILD.tar.gz"; D="$WORK/llama"
[ -f "$F" ] || { curl -fsSLo "$F.part" "https://github.com/ggml-org/llama.cpp/releases/download/$BUILD/llama-$BUILD-bin-ubuntu-x64.tar.gz"; mv "$F.part" "$F"; }
[ "$(sha256sum < "$F" | cut -d' ' -f1)" = "$SUM" ] || { rm -f "$F"; die "the engine does not have the expected checksum"; }
rm -rf "$D" "$D.all"; mkdir -p "$D" "$D.all"; tar -xzf "$F" -C "$D.all" --strip-components=1
cp -a "$D.all"/{LICENSE,llama-server,libllama-server-impl.so,libllama-common.so*,libllama.so*,libmtmd.so*,libggml.so*,libggml-base.so*,libggml-cpu-*.so} "$D/"
rm -rf "$D.all"; echo "$BUILD" > "$D/VERSION"
log "llama.cpp $BUILD: $(du -sh "$D" | cut -f1)"
