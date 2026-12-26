#!/bin/zsh
# Build from source. Only replace a previous build after codesign succeeds.
set -euo pipefail
cd "${0:A:h}"
[[ "$(uname -m)" == arm64 ]] || { echo 'Apple Silicon is required.' >&2; exit 1; }
make -C engine -j "${BUILD_JOBS:-4}" all
stage=$(mktemp -d "$PWD/.build-Stargate.XXXXXX")
app="$stage/Stargate.app"
bin="$app/Contents/MacOS"
res="$app/Contents/Resources"
mkdir -p "$bin" "$res/ui" "$stage/Icon.iconset"
cp app/Info.plist "$app/Contents/"
cp engine/build/h3_shaders.metal engine/{LICENSE,THIRD_PARTY_NOTICES.md} "$res/"
cp app/{pipeline,studio_server,apple_models,jobs,webui,resource_guard,model_paths,image_models,duration}.py "$res/"
cp app/ui/*.{html,js,css,svg,json} "$res/ui/"
clang -std=c11 -O2 -Wall -mmacosx-version-min=15.0 -Iengine/include app/renderer.c \
  engine/build/libh3.a engine/build/libh3upscale.a \
  -framework Foundation -framework Metal -framework MetalPerformanceShaders -framework MetalPerformanceShadersGraph \
  -framework Accelerate -framework AVFoundation -framework CoreMedia -framework CoreVideo -framework CoreAudio \
  -framework CoreGraphics -framework ImageIO -licucore -lm -o "$bin/StargateRender"
swift=(swiftc -target arm64-apple-macosx15.0 -module-cache-path "${TMPDIR:-/tmp}/stargate-swift-cache" -swift-version 5)
"$swift[@]" app/Icon.swift -o "$stage/draw"
"$stage/draw" "$stage/Icon.iconset" "$res/Studio.icns"
"$swift[@]" -framework WebKit app/{MacStudio,ProjectFolders,TaskLog}.swift -o "$bin/Stargate"
cp app/Trash.swift "$stage/main.swift"
"$swift[@]" app/ProjectFolders.swift "$stage/main.swift" -o "$bin/StargateTrash"
for file in StargateRender StargateTrash; do codesign --force --sign - "$bin/$file"; done
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"
if [[ -e Stargate.app ]]; then
    [[ ! -L Stargate.app && "$(plutil -extract CFBundleIdentifier raw Stargate.app/Contents/Info.plist)" == local.pih3.Stargate ]] || { echo 'Unrecognized destination' >&2; exit 1; }
    mv Stargate.app "$stage/previous.app"
fi
if ! mv "$app" ./Stargate.app; then
    if [[ -d "$stage/previous.app" ]]; then mv "$stage/previous.app" ./Stargate.app; fi
    exit 1
fi
rm -rf -- "$stage"
echo "Built $PWD/Stargate.app"
