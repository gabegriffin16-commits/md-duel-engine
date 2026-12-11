#!/usr/bin/env bash
# Fetches the pinned sources the engine is built from, into the current folder:
#   src-ext/ygopro-core (with its Lua submodule) -> OCGCORE_DIR
#   deps/json.hpp, deps/miniz/, deps/sqlite/      -> DEPS_DIR
# Used by .github/workflows/build.yml (Windows and macOS / iOS). Builds elsewhere (the md-duel game's native/ build)
# must use the same versions: ygopro-core at OCGCORE_COMMIT below.
set -euo pipefail
OCGCORE_COMMIT=38d04c9feb1a26617407091380634c87262fe3f8
JSON_URL=https://github.com/nlohmann/json/releases/download/v3.11.3/json.hpp
MINIZ_URL=https://github.com/richgel999/miniz/releases/download/3.0.2/miniz-3.0.2.zip
SQLITE_URL=https://www.sqlite.org/2024/sqlite-amalgamation-3460100.zip

mkdir -p src-ext deps/miniz deps/sqlite
git clone --quiet https://github.com/edo9300/ygopro-core src-ext/ygopro-core
git -C src-ext/ygopro-core checkout --quiet "$OCGCORE_COMMIT"
git -C src-ext/ygopro-core submodule update --init --quiet
curl -fsSL -o deps/json.hpp "$JSON_URL"
curl -fsSL -o miniz.zip "$MINIZ_URL"
unzip -q -o miniz.zip -d deps/miniz
curl -fsSL -o sqlite.zip "$SQLITE_URL"
unzip -q -j -o sqlite.zip '*/sqlite3.c' '*/sqlite3.h' -d deps/sqlite
