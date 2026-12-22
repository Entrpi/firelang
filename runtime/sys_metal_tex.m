// Thin Metal texture shim: allocation, upload, binding and release.
#include "sys_metal_internal.h"

uint64_t fire_sys_metal_tex_alloc_rgba8(uint64_t ctx, uint64_t w, uint64_t h) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || w == 0 || h == 0 || w > 8192 || h > 8192) return 0;
            int slot = 0;
            for (int i = 1; i < FIRE_METAL_MAX_TEXS; ++i) { if (!c->texs[i]) { slot = i; break; } }
            if (!slot) { fire_metal_set_err("Metal texture table full"); return 0; }
            NSUInteger mips = 1;
            for (uint64_t dim = w > h ? w : h; dim > 1; dim >>= 1) mips++;
            MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm_sRGB
                                                                                          width:(NSUInteger)w
                                                                                         height:(NSUInteger)h
                                                                                      mipmapped:(mips > 1)];
            td.mipmapLevelCount = mips;
            td.storageMode = MTLStorageModeShared;
            td.usage = MTLTextureUsageShaderRead;
            id<MTLTexture> tex = [c->device newTextureWithDescriptor:td];
            if (!tex) { fire_metal_set_err("newTextureWithDescriptor failed"); return 0; }
            c->texs[slot] = tex;
            c->tex_w[slot] = (size_t)w;
            c->tex_h[slot] = (size_t)h;
            fire_metal_track(c, tex);
            return (uint64_t)slot;
        }
    }
    return 0;
}

uint64_t fire_sys_metal_tex_upload_rgba8(uint64_t ctx, uint64_t tex_h, uint64_t src_h, uint64_t src_off, uint64_t bytes) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || tex_h == 0 || tex_h >= FIRE_METAL_MAX_TEXS || !c->texs[tex_h]) return 0;
            size_t w = c->tex_w[tex_h], h = c->tex_h[tex_h];
            uint64_t need = (uint64_t)w * (uint64_t)h * 4ull;
            if (bytes < need) return 0;
            const void *src = fire_sys_store_ptr(src_h, src_off, need, 0);
            id<MTLTexture> tex = c->texs[tex_h];
            // The mipmaps of an earlier upload may still be reading level 0.
            if (!fire_metal_wait(c, c->tex_mips[tex_h])) return 0;
            [tex replaceRegion:MTLRegionMake2D(0, 0, (NSUInteger)w, (NSUInteger)h)
                   mipmapLevel:0 withBytes:src bytesPerRow:(NSUInteger)(w * 4u)];
            if (tex.mipmapLevelCount > 1) {
                if (!fire_metal_begin(c, FIRE_WORK_BUILD)) return 0;
                [c->encoder generateMipmapsForTexture:tex];
                c->tex_mips[tex_h] = fire_metal_newest(c);
            }
            return 1;
        }
    }
    return 0;
}

uint64_t fire_sys_metal_set_tex(uint64_t ctx, uint64_t slot, uint64_t tex_h) {
    if (slot >= FIRE_METAL_TEX_SLOTS) fire_sys_fatal("Metal texture slot >= 8");
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c || tex_h == 0 || tex_h >= FIRE_METAL_MAX_TEXS || !c->texs[tex_h]) return 0;
        MTLResourceID tid = c->texs[tex_h].gpuResourceID;
        if (c->bound_tex_ids[slot] != tid._impl) {
            c->bound_tex_ids[slot] = tid._impl;
            [c->arg_table setTexture:tid atIndex:(NSUInteger)slot];
        }
        return 1;
    }
    return 0;
}

// The id a shader reads as a texture2d<float> from any buffer. The residency
// set already covers the texture, so it needs no binding.
uint64_t fire_sys_metal_tex_id(uint64_t ctx, uint64_t tex_h) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c || tex_h == 0 || tex_h >= FIRE_METAL_MAX_TEXS || !c->texs[tex_h]) return 0;
        return c->texs[tex_h].gpuResourceID._impl;
    }
    return 0;
}

uint64_t fire_sys_metal_tex_free(uint64_t ctx, uint64_t tex_h) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || tex_h == 0 || tex_h >= FIRE_METAL_MAX_TEXS || !c->texs[tex_h]) return 0;
            if (!fire_metal_before_free(c)) return 0;
            id<MTLTexture> tex = c->texs[tex_h];
            MTLResourceID tid = tex.gpuResourceID;
            for (int i = 0; i < FIRE_METAL_TEX_SLOTS; ++i) { if (c->bound_tex_ids[i] == tid._impl) c->bound_tex_ids[i] = 0; }
            fire_metal_retire(c, tex);
            c->texs[tex_h] = nil; c->tex_w[tex_h] = 0; c->tex_h[tex_h] = 0; c->tex_mips[tex_h] = 0;
            return 1;
        }
    }
    return 0;
}
