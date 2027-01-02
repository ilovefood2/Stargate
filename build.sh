#!/bin/zsh
# Build from source. Only replace a previous build after codesign succeeds.
set -euo pipefail
cd "${0:A:h}"
[[ "$(uname -m)" == arm64 ]] || { echo 'Apple Silicon is required.' >&2; exit 1; }
# A release may be built over an engine cache copied from another checkout.
# Recompile the libraries and concatenate the matching Metal sources together.
make -C engine -B -j "${BUILD_JOBS:-4}" all
stage=$(mktemp -d "$PWD/.build-Stargate.XXXXXX")
app="$stage/Stargate.app"
bin="$app/Contents/MacOS"
res="$app/Contents/Resources"
mkdir -p "$bin" "$res/ui" "$stage/Icon.iconset"
cp app/Info.plist "$app/Contents/"
cp app/moss_image.py app/moss_worker.py app/moss_image.json app/moss_cuda.py app/moss_cuda.json "$res/"
cp app/batch_jobs.py app/storyboard_queue.py app/storyboard_resources.py app/storyboard_bundle.py app/video_models.py app/video_models.json app/video_worker.py app/ltx25_worker.py "$res/"
mkdir -p "$res/model_notices"
cp app/model_notices/* "$res/model_notices/"
cp app/{magi.py,magi_worker.py,magi_mac.py,magi_stream.py,magi_files.json,magi_shards.json,magi_fetch.py,magi_install.sh} "$res/"
cp engine/build/h3_shaders.metal engine/{LICENSE,THIRD_PARTY_NOTICES.md} "$res/"
cp app/{pipeline,studio_server,work_hold,relay_files,relay_local,apple_models,jobs,webui,inspiration,resource_guard,model_paths,image_models,qwen_low_memory,duration,materials,asset_trash,optional_weights,model_scan,swap,storyboard,finishing,motion_sync,reference_face,h3_stills,advanced,scale,mcp_local,refmods,longform,takes,take_latent,facefix,face_depth}.py "$res/"
cp app/ui/*.{html,js,css,svg,json} "$res/ui/"
cp app/{cloud,cloud_bridge,colab_allocate,colab_web,colab_public,colab_account,colab_lease,cloud_payload,cuda_worker,cuda_diagnostics,colab_workbench,colab_transfer,cuda_workbench,cuda_media,cuda_weights,cuda_optim,cuda_reuse,encoder_merge,deepinfra,deepinfra_client,ssh_node,deepinfra_ssh,ssh_runner}.py "$res/"
cp app/local_extras.py app/metal_passes.py app/tela.py app/tela_worker.py app/tela_sm80.py app/tela_session.py app/tela_models.json app/colab_models.json app/creative.py app/character_sheet.py app/sheet_recovery.py app/mcp_ops.py app/glimmer.py app/local_assistant.py app/director_cli.py app/director_series.py app/assistant_remote.py "$res/"
cp -R app/skills "$res/"
for provider in colab runpod modal colab-switch deepinfra deepinfra-forget; do
    install -m 755 app/cloud_login.command "$res/$provider.command"
done
compile_renderer() {
    clang -std=c11 -O2 -Wall -mmacosx-version-min=15.0 -Iengine/include -Iengine/src/{core,model,io,gpu,upscale} "app/$1.c" \
        engine/build/libh3.a engine/build/libh3upscale.a \
        -framework Foundation -framework Metal -framework MetalPerformanceShaders -framework MetalPerformanceShadersGraph \
        -framework Accelerate -framework AVFoundation -framework CoreMedia -framework CoreVideo -framework CoreAudio \
        -framework CoreGraphics -framework ImageIO -licucore -lm -o "$bin/$2"
}
compile_renderer renderer StargateRender
compile_renderer media_render StargateMedia
compile_renderer chain StargateChain
compile_renderer scale StargateScale
swift=(swiftc -target arm64-apple-macosx15.0 -module-cache-path "${TMPDIR:-/tmp}/stargate-swift-cache" -swift-version 5)
"$swift[@]" app/Icon.swift -o "$stage/draw"
"$stage/draw" "$stage/Icon.iconset" "$res/Studio.icns"
"$swift[@]" -framework WebKit app/{MacStudio,ProjectFolders,TaskLog,VideoExport,InterfaceLanguage}.swift -o "$bin/Stargate"
cp app/Trash.swift "$stage/main.swift"
"$swift[@]" app/ProjectFolders.swift "$stage/main.swift" -o "$bin/StargateTrash"
"$swift[@]" -framework Vision app/SwapFaces.swift -o "$bin/StargateFaces"
"$swift[@]" -O -framework Vision -framework Accelerate app/ReferenceFace.swift -o "$bin/StargateReferenceFace"
"$swift[@]" -O -framework Vision app/PoseTrack.swift -o "$bin/StargatePose"
"$swift[@]" -O -framework Vision app/SheetCheck.swift -o "$bin/StargateSheetCheck"
"$swift[@]" -framework Security app/AssistantKeys.swift -o "$bin/StargateAssistantKeys"
"$swift[@]" -O -framework Vision -framework AVFoundation app/Acting.swift -o "$bin/StargateActing"
for file in StargateActing StargateRender StargateChain StargateTrash StargateFaces StargateMedia StargateScale StargatePose StargateReferenceFace StargateSheetCheck StargateAssistantKeys; do codesign --force --sign - "$bin/$file"; done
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
