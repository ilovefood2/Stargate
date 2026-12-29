CC := clang
AR := ar
# The oldest macOS the library supports, matching the app
# (native/H3Spike/Package.swift, Info.plist): MPSGraph's scaled dot-product
# attention (DiT and text encoder) is macOS 15 API, used unguarded like
# BF16 (macOS 14). Without this, clang targets the build machine's macOS:
# @available checks fold to true and the objects claim a newer minimum.
MACOSX_MIN ?= 15.0
MINOS_FLAG := -mmacosx-version-min=$(MACOSX_MIN)
CFLAGS := -std=c11 -O3 -MMD -MP -Wall -Wextra -Wpedantic -Wshadow \
	-Wconversion -Wno-sign-conversion -D_DARWIN_C_SOURCE $(MINOS_FLAG)
OBJCFLAGS := $(CFLAGS) -fobjc-arc
FRAMEWORKS := -framework Foundation -framework Metal \
	-framework MetalPerformanceShaders -framework MetalPerformanceShadersGraph \
	-framework Accelerate -framework AVFoundation -framework CoreMedia \
	-framework CoreVideo -framework CoreAudio -framework CoreGraphics \
	-framework ImageIO
LDLIBS := $(FRAMEWORKS) -licucore -lm $(MINOS_FLAG)

# The generation engine (libh3.a) and the upscale module (libh3upscale.a:
# SwiftVR, SeedVR2, the latent upscaler). The upscale module uses the
# engine, never the other way round.
LIB_C := h3.c h3_image.c h3_conditioning.c h3_text_rows.c h3_params.c h3_references.c h3_plan_generation.c h3_host.c h3_safetensors.c h3_weights.c h3_text_encoder.c h3_text_projection.c h3_qwen35_encoder.c \
	h3_dit_schedule.c h3_dit.c h3_dit_weights.c h3_dit_setup.c h3_dit_block.c h3_dit_stream.c h3_dit_fbc_log.c h3_lora.c h3_hyperflow.c h3_model_family.c \
	h3_video_vae.c h3_video_encoder.c h3_audio_vae.c h3_image_vae.c h3_pixel_head.c \
	h3_vision_encoder.c h3_multimodal.c h3_attention_cache.c h3_adaln_curve.c \
	h3_quant.c h3_gguf.c h3_lora_extract.c h3_memory.c h3_plan.c h3_refmod.c h3_options.c
LIB_M := h3_metal.m h3_gpu.m h3_gpu_attention.m h3_gpu_conv.m h3_gpu_linear.m h3_gpu_blocks.m h3_tokenizer.m h3_av_writer.m h3_av_reader.m
UPSCALE_C := h3_vsr_chunk.c h3_vsr_window.c h3_vsr_weights.c h3_vsr_reae.c h3_vsr_wan.c h3_vsr.c \
	h3_latent_upscale.c h3_seedvr2.c h3_seedvr2_vae.c h3_seedvr2_video.c
UPSCALE_M := h3_gpu_vsr.m h3_gpu_sv2.m
# The shader source the programs read is these parts joined, in this order.
# core: the preamble and the F32, VAE and audio kernels; tensorops: the M5
# TensorOps kernels (one #ifdef block); blocks: the BF16 kernels of the
# transformer blocks, the text encoder and the sampler.
SHADER_PARTS := src/gpu/h3_shaders_core.metal src/gpu/h3_shaders_tensorops.metal \
	src/gpu/h3_shaders_blocks.metal src/upscale/h3_shaders_vsr.metal \
	src/upscale/h3_shaders_seedvr2.metal

# Everything the build writes goes under $(BUILD): objects and dependency
# files in obj/ (flat: no two sources share a name), programs in bin/, the
# library at $(BUILD)/libh3.a (native/H3Spike/Package.swift links it there).
BUILD ?= build
OBJ := $(BUILD)/obj
BIN := $(BUILD)/bin
# Sources: the engine in src/ (core, io, model, gpu, upscale), the public
# headers in include/. Includes stay "h3_x.h" everywhere; the directories
# are on the include path.
SRC_DIRS := src/core src/io src/model src/gpu src/upscale
INCLUDES := -Iinclude $(addprefix -I,$(SRC_DIRS))
vpath %.c $(SRC_DIRS) tests tools tools/ccv_eval
vpath %.m $(SRC_DIRS) tools
vpath %.mm src/gpu
CORE_OBJ := $(addprefix $(OBJ)/,$(LIB_C:.c=.o) $(LIB_M:.m=.o))
UPSCALE_OBJ := $(addprefix $(OBJ)/,$(UPSCALE_C:.c=.o) $(UPSCALE_M:.m=.o))
.PHONY: all test parity real-parity clean libh3.a

all: libh3.a

libh3.a: $(BUILD)/libh3.a $(BUILD)/libh3upscale.a $(BUILD)/h3_shaders.metal

$(BUILD)/libh3.a: $(CORE_OBJ) $(CCV_EXTRA_OBJ)
	rm -f $@
	$(AR) rcs $@ $(CORE_OBJ)

$(BUILD)/libh3upscale.a: $(UPSCALE_OBJ)
	rm -f $@
	$(AR) rcs $@ $(UPSCALE_OBJ)

$(BUILD)/h3_shaders.metal: $(SHADER_PARTS) | $(OBJ)
	cat $(SHADER_PARTS) > $@
$(OBJ) $(BIN):
	mkdir -p $@

$(OBJ)/%.o: %.c | $(OBJ)
	$(CC) $(CFLAGS) $(INCLUDES) -c $< -o $@

$(OBJ)/%.o: %.m | $(OBJ)
	$(CC) $(OBJCFLAGS) $(INCLUDES) -c $< -o $@

-include $(wildcard $(OBJ)/*.d)
