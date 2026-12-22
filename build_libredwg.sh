#!/usr/bin/env bash
# Rebuild the bundled DWG decoder (GNU LibreDWG) from source.  Revision 0.2.0.
#
#   ./build_libredwg.sh            Linux program, static
#   ./build_libredwg.sh windows    Windows programs, needs mingw-w64
#
# Only needed to update vendor/; dwg2pdf comes with both already built.
#
# Two traps:
#   * the jsmn parser is a git submodule; without it the build stops at
#     in_json.c
#   * LIBREDWG_DISABLE_WRITE leaves reedsolomon.c out of the library although
#     the reader needs it, so it is added by hand below
set -euo pipefail
COMMIT="${COMMIT:-958072b601fdce976b7714818582c5696c3198d2}"
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-$HERE/build-libredwg}"
[ -d "$SRC" ] || git clone https://github.com/LibreDWG/libredwg.git "$SRC"
cd "$SRC"
git checkout -q "$COMMIT"
git submodule update --init --depth 1
git describe --tags --long > .version
if [ "${1:-linux}" = windows ]; then
  CC=x86_64-w64-mingw32-gcc; AR=x86_64-w64-mingw32-ar; OUT=libredwg-win64; EXT=.exe
  EXTRA=(-DCMAKE_SYSTEM_NAME=Windows -DCMAKE_C_COMPILER=$CC -DCMAKE_RC_COMPILER=x86_64-w64-mingw32-windres)
  TOOLS="dwg2dxf dwgread dwglayers"
else
  CC=gcc; AR=ar; OUT=libredwg-linux-x64; EXT=
  EXTRA=(-DCMAKE_EXE_LINKER_FLAGS=-static)
  TOOLS="dwg2dxf dwgread"
fi
cmake -B "build-$OUT" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="-O1 -g0 -w" \
      -DLIBREDWG_LIBONLY=OFF -DBUILD_SHARED_LIBS=OFF -DDISABLE_WERROR=ON \
      -DLIBREDWG_DISABLE_WRITE=ON "${EXTRA[@]}"
cmake --build "build-$OUT" -j "$(nproc)" --target redwg
$CC -O1 -w -I"build-$OUT/src" -I"build-$OUT" -Isrc -Iinclude -c src/reedsolomon.c -o "build-$OUT/rs.o"
$AR r "$(find "build-$OUT" -name libredwg.a)" "build-$OUT/rs.o"
cmake --build "build-$OUT" -j "$(nproc)" --target $TOOLS
for t in $TOOLS; do cp "$(find "build-$OUT" -maxdepth 2 -type f -name "$t$EXT")" "$HERE/vendor/$OUT/"; done
strip "$HERE/vendor/$OUT/"* 2>/dev/null || true
echo "Done: vendor/$OUT"
