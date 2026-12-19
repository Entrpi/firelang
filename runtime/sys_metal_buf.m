// Thin Metal buffer, mmap zero-copy, argument binding, and compute dispatch shim.
#include "sys_metal_internal.h"

#include <stdlib.h>
#include <string.h>

uint64_t fire_metal_register_buffer(FireMetalCtx *c, id<MTLBuffer> buf, size_t logical_len) API_AVAILABLE(macos(26.0)) {
    int slot = 0;
    for (int i = 1; i < FIRE_METAL_MAX_BUFS; ++i) { if (!c->bufs[i]) { slot = i; break; } }
    if (!slot) { fire_metal_set_err("Metal buffer table full"); return 0; }
    c->bufs[slot] = buf;
    c->buf_lens[slot] = logical_len;
    c->buf_addrs[slot] = buf.gpuAddress;
    [c->residency addAllocation:buf];
    c->residency_dirty = 1;
    c->total_vram_bytes += (uint64_t)buf.length;
    return (uint64_t)slot;
}

uint64_t fire_sys_metal_alloc(uint64_t ctx, uint64_t bytes) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c) return 0;
            size_t len = bytes < 64 ? 64 : (size_t)bytes;
            id<MTLBuffer> buf = [c->device newBufferWithLength:len options:MTLResourceStorageModeShared];
            if (!buf) { fire_metal_set_errf("MTLBuffer alloc failed (%llu bytes)", (unsigned long long)len); return 0; }
            memset(buf.contents, 0, len);
            return fire_metal_register_buffer(c, buf, len);
        }
    }
    return 0;
}

uint64_t fire_sys_metal_mmap_buf(uint64_t ctx, uint64_t mm) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            uint64_t flen = 0, map_len = 0;
            const void *base = fire_sys_mmap_raw(mm, &flen, &map_len);
            if (!c || !base) return 0;
            if (map_len > (uint64_t)c->device.maxBufferLength) {
                fire_metal_set_errf("mmap exceeds device.maxBufferLength (%llu > %llu)",
                                    (unsigned long long)map_len, (unsigned long long)c->device.maxBufferLength);
                return 0;
            }
            id<MTLBuffer> buf = [c->device newBufferWithBytesNoCopy:(void *)base
                                                             length:(NSUInteger)map_len
                                                            options:MTLResourceStorageModeShared
                                                        deallocator:nil];
            if (!buf) { fire_metal_set_err("newBufferWithBytesNoCopy failed"); return 0; }
            return fire_metal_register_buffer(c, buf, (size_t)flen);
        }
    }
    return 0;
}

static inline FireMetalCtx *get_buf_ctx(uint64_t ctx, uint64_t buf_h, uint64_t off, uint64_t need) API_AVAILABLE(macos(26.0)) {
    FireMetalCtx *c = fire_metal_get_ctx(ctx);
    if (!c || buf_h == 0 || buf_h >= FIRE_METAL_MAX_BUFS || !c->bufs[buf_h]) return NULL;
    if (off > c->buf_lens[buf_h] || need > c->buf_lens[buf_h] - off) return NULL;
    return c;
}

uint64_t fire_sys_metal_zero(uint64_t ctx, uint64_t buf_h, uint64_t off, uint64_t bytes) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, off, bytes);
        if (!c) return 0;
        if (bytes > 0) memset((uint8_t *)c->bufs[buf_h].contents + off, 0, (size_t)bytes);
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_write_u32(uint64_t ctx, uint64_t buf_h, uint64_t off, uint64_t val) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, off, 4);
        if (!c) return 0;
        uint32_t v = (uint32_t)val;
        memcpy((uint8_t *)c->bufs[buf_h].contents + off, &v, 4);
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_write_u64(uint64_t ctx, uint64_t buf_h, uint64_t off, uint64_t val) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, off, 8);
        if (!c) return 0;
        memcpy((uint8_t *)c->bufs[buf_h].contents + off, &val, 8);
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_read_u32(uint64_t ctx, uint64_t buf_h, uint64_t off) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, off, 4);
        if (!c) return 0;
        uint32_t v = 0;
        memcpy(&v, (const uint8_t *)c->bufs[buf_h].contents + off, 4);
        return v;
    }
    return 0;
}

uint64_t fire_sys_metal_upload(uint64_t ctx, uint64_t buf_h, uint64_t buf_off, uint64_t src_h, uint64_t src_off, uint64_t bytes) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, buf_off, bytes);
        if (!c) return 0;
        const void *src = fire_sys_store_ptr(src_h, src_off, bytes, 0);
        if (bytes > 0) memcpy((uint8_t *)c->bufs[buf_h].contents + buf_off, src, (size_t)bytes);
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_download(uint64_t ctx, uint64_t dst_h, uint64_t dst_off, uint64_t buf_h, uint64_t buf_off, uint64_t bytes) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, buf_off, bytes);
        if (!c) return 0;
        void *dst = fire_sys_store_ptr(dst_h, dst_off, bytes, 1);
        if (bytes > 0) memcpy(dst, (const uint8_t *)c->bufs[buf_h].contents + buf_off, (size_t)bytes);
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_set_buf(uint64_t ctx, uint64_t slot, uint64_t buf_h, uint64_t off) {
    if (slot >= FIRE_METAL_BUF_SLOTS) fire_sys_fatal("Metal buffer slot >= 11");
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = get_buf_ctx(ctx, buf_h, off, 0);
        if (!c) return 0;
        uint64_t addr = c->buf_addrs[buf_h] + off;
        if (c->bound_is_accel[slot] || c->bound_addrs[slot] != addr) {
            c->bound_addrs[slot] = addr;
            c->bound_is_accel[slot] = 0;
            [c->arg_table setAddress:addr atIndex:(NSUInteger)slot];
        }
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_set_param(uint64_t ctx, uint64_t idx, uint64_t val) {
    if (idx >= FIRE_METAL_PARAM_U32S) fire_sys_fatal("Metal param index >= 16");
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c) return 0;
        c->pending_u[idx] = (uint32_t)val;
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_dispatch(uint64_t ctx, uint64_t pso_h, uint64_t gx, uint64_t gy, uint64_t gz, uint64_t tx, uint64_t ty, uint64_t tz) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c || pso_h == 0 || pso_h >= FIRE_METAL_MAX_PSOS || !c->psos[pso_h]) return 0;
        if (gx == 0 || gy == 0 || gz == 0 || tx == 0 || ty == 0 || tz == 0) return 1;
        if (c->active_slot >= 0) {
            FireRingSlot *cur = &c->slots[c->active_slot];
            if (cur->params_off + FIRE_METAL_PARAM_STRIDE > FIRE_METAL_PARAM_BYTES && !fire_metal_commit(ctx)) return 0;
        }
        if (!fire_metal_ensure_encoder(c)) return 0;
        FireRingSlot *s = &c->slots[c->active_slot];
        memcpy(s->params_ptr + s->params_off, c->pending_u, sizeof(c->pending_u));
        [c->arg_table setAddress:(s->params_gpu + s->params_off) atIndex:FIRE_METAL_PARAM_SLOT];
        s->params_off += FIRE_METAL_PARAM_STRIDE;

        [c->encoder setComputePipelineState:c->psos[pso_h]];
        [c->encoder setArgumentTable:c->arg_table];
        [c->encoder dispatchThreadgroups:MTLSizeMake((NSUInteger)gx, (NSUInteger)gy, (NSUInteger)gz)
                    threadsPerThreadgroup:MTLSizeMake((NSUInteger)tx, (NSUInteger)ty, (NSUInteger)tz)];
        if (c->pso_is_m4[pso_h]) c->m4_dispatches++;
        else c->m3_dispatches++;
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_free_buf(uint64_t ctx, uint64_t buf_h) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || buf_h == 0 || buf_h >= FIRE_METAL_MAX_BUFS || !c->bufs[buf_h]) return 0;
            fire_sys_metal_sync(ctx);
            id<MTLBuffer> buf = c->bufs[buf_h];
            uint64_t base = c->buf_addrs[buf_h];
            uint64_t end = base + (uint64_t)c->buf_lens[buf_h];
            for (int i = 0; i < FIRE_METAL_BUF_SLOTS; ++i) {
                if (!c->bound_is_accel[i] && c->bound_addrs[i] >= base && c->bound_addrs[i] <= end) c->bound_addrs[i] = 0;
            }
            if (c->residency) { [c->residency removeAllocation:buf]; c->residency_dirty = 1; }
            uint64_t sz = (uint64_t)buf.length;
            if (c->total_vram_bytes >= sz) c->total_vram_bytes -= sz;
            c->bufs[buf_h] = nil; c->buf_lens[buf_h] = 0; c->buf_addrs[buf_h] = 0;
            return 1;
        }
    }
    return 0;
}

uint64_t fire_sys_metal_buf_gpu_addr(uint64_t ctx, uint64_t buf_h) {
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c || buf_h == 0 || buf_h >= FIRE_METAL_MAX_BUFS || !c->bufs[buf_h]) return 0;
        return c->buf_addrs[buf_h];
    }
    return 0;
}
