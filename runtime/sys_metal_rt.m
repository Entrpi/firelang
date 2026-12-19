// Thin Metal RGBA8 texture and hardware raytracing BLAS/TLAS acceleration structure shim.
#include "sys_metal_internal.h"

#include <string.h>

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
            [c->residency addAllocation:tex];
            c->residency_dirty = 1;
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
            [tex replaceRegion:MTLRegionMake2D(0, 0, (NSUInteger)w, (NSUInteger)h)
                   mipmapLevel:0 withBytes:src bytesPerRow:(NSUInteger)(w * 4u)];
            if (tex.mipmapLevelCount > 1) {
                id<MTLCommandQueue> q = fire_metal_ensure_rt_queue(c);
                if (!q) return 0;
                id<MTLCommandBuffer> cmd = [q commandBuffer];
                id<MTLBlitCommandEncoder> blit = [cmd blitCommandEncoder];
                [blit generateMipmapsForTexture:tex];
                [blit endEncoding];
                [cmd commit];
                [cmd waitUntilCompleted];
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

uint64_t fire_sys_metal_tex_free(uint64_t ctx, uint64_t tex_h) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || tex_h == 0 || tex_h >= FIRE_METAL_MAX_TEXS || !c->texs[tex_h]) return 0;
            fire_sys_metal_sync(ctx);
            id<MTLTexture> tex = c->texs[tex_h];
            MTLResourceID tid = tex.gpuResourceID;
            for (int i = 0; i < FIRE_METAL_TEX_SLOTS; ++i) { if (c->bound_tex_ids[i] == tid._impl) c->bound_tex_ids[i] = 0; }
            if (c->residency) { [c->residency removeAllocation:tex]; c->residency_dirty = 1; }
            c->texs[tex_h] = nil; c->tex_w[tex_h] = 0; c->tex_h[tex_h] = 0;
            return 1;
        }
    }
    return 0;
}

static uint64_t register_accel(FireMetalCtx *c, id<MTLAccelerationStructure> accel) API_AVAILABLE(macos(26.0)) {
    int slot = 0;
    for (int i = 1; i < FIRE_METAL_MAX_ACCELS; ++i) { if (!c->accels[i]) { slot = i; break; } }
    if (!slot) { fire_metal_set_err("Metal accel table full"); return 0; }
    c->accels[slot] = accel;
    [c->residency addAllocation:accel];
    c->residency_dirty = 1;
    return (uint64_t)slot;
}

uint64_t fire_sys_metal_accel_build_triangles(uint64_t ctx, uint64_t vert_buf, uint64_t vert_stride, uint64_t idx_buf, uint64_t tri_count) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || !c->device.supportsRaytracing) { fire_metal_set_err("Raytracing unsupported"); return 0; }
            if (vert_buf == 0 || vert_buf >= FIRE_METAL_MAX_BUFS || !c->bufs[vert_buf]) return 0;
            if (idx_buf == 0 || idx_buf >= FIRE_METAL_MAX_BUFS || !c->bufs[idx_buf]) return 0;
            if (vert_stride < 12 || tri_count == 0 || tri_count > 100000000ull) return 0;
            if (c->buf_lens[vert_buf] < vert_stride || c->buf_lens[idx_buf] < tri_count * 12ull) {
                fire_metal_set_err("Triangle geometry buffer smaller than stride/count");
                return 0;
            }
            id<MTLCommandQueue> q = fire_metal_ensure_rt_queue(c);
            if (!q) return 0;

            MTLAccelerationStructureTriangleGeometryDescriptor *geom = [MTLAccelerationStructureTriangleGeometryDescriptor descriptor];
            geom.vertexBuffer = c->bufs[vert_buf];
            geom.vertexStride = (NSUInteger)vert_stride;
            geom.vertexFormat = MTLAttributeFormatFloat3;
            geom.indexBuffer = c->bufs[idx_buf];
            geom.indexType = MTLIndexTypeUInt32;
            geom.triangleCount = (NSUInteger)tri_count;
            geom.opaque = YES;

            MTLPrimitiveAccelerationStructureDescriptor *prim = [MTLPrimitiveAccelerationStructureDescriptor descriptor];
            prim.geometryDescriptors = @[geom];

            MTLAccelerationStructureSizes sizes = [c->device accelerationStructureSizesWithDescriptor:prim];
            id<MTLAccelerationStructure> built = [c->device newAccelerationStructureWithSize:sizes.accelerationStructureSize];
            size_t scratch_len = sizes.buildScratchBufferSize < 256 ? 256 : (size_t)sizes.buildScratchBufferSize;
            id<MTLBuffer> scratch = [c->device newBufferWithLength:scratch_len options:MTLResourceStorageModePrivate];
            id<MTLBuffer> sizeBuf = [c->device newBufferWithLength:4 options:MTLResourceStorageModeShared];
            if (!built || !scratch || !sizeBuf) { fire_metal_set_err("Failed allocating BLAS buffers"); return 0; }

            id<MTLCommandBuffer> cmd = [q commandBuffer];
            id<MTLAccelerationStructureCommandEncoder> enc = [cmd accelerationStructureCommandEncoder];
            [enc buildAccelerationStructure:built descriptor:prim scratchBuffer:scratch scratchBufferOffset:0];
            [enc writeCompactedAccelerationStructureSize:built toBuffer:sizeBuf offset:0];
            [enc endEncoding];
            [cmd commit];
            [cmd waitUntilCompleted];

            uint32_t compact_sz = 0;
            memcpy(&compact_sz, sizeBuf.contents, 4);
            if (compact_sz < 16) compact_sz = 16;
            id<MTLAccelerationStructure> compact = [c->device newAccelerationStructureWithSize:(NSUInteger)compact_sz];
            if (!compact) { fire_metal_set_err("Failed allocating compacted BLAS"); return 0; }

            id<MTLCommandBuffer> cmd2 = [q commandBuffer];
            id<MTLAccelerationStructureCommandEncoder> enc2 = [cmd2 accelerationStructureCommandEncoder];
            [enc2 copyAndCompactAccelerationStructure:built toAccelerationStructure:compact];
            [enc2 endEncoding];
            [cmd2 commit];
            [cmd2 waitUntilCompleted];

            return register_accel(c, compact);
        }
    }
    return 0;
}

uint64_t fire_sys_metal_accel_build_instances(uint64_t ctx, uint64_t inst_buf, uint64_t inst_count, uint64_t blas_store, uint64_t blas_count) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || !c->device.supportsRaytracing) { fire_metal_set_err("Raytracing unsupported"); return 0; }
            if (inst_buf == 0 || inst_buf >= FIRE_METAL_MAX_BUFS || !c->bufs[inst_buf]) return 0;
            if (inst_count == 0 || blas_count == 0 || inst_count > 1000000ull || blas_count > FIRE_METAL_MAX_ACCELS) return 0;
            if (c->buf_lens[inst_buf] < inst_count * sizeof(MTLAccelerationStructureInstanceDescriptor)) {
                fire_metal_set_err("Instance descriptor buffer too small");
                return 0;
            }
            const uint64_t *blas_handles = (const uint64_t *)fire_sys_store_ptr(blas_store, 0, blas_count * 8ull, 0);
            NSMutableArray<id<MTLAccelerationStructure>> *blasArr = [NSMutableArray arrayWithCapacity:(NSUInteger)blas_count];
            for (uint64_t i = 0; i < blas_count; ++i) {
                uint64_t ah = blas_handles[i];
                if (ah == 0 || ah >= FIRE_METAL_MAX_ACCELS || !c->accels[ah]) {
                    fire_metal_set_err("Invalid BLAS handle in accelBuildInstances");
                    return 0;
                }
                [blasArr addObject:c->accels[ah]];
            }
            const MTLAccelerationStructureInstanceDescriptor *descs =
                (const MTLAccelerationStructureInstanceDescriptor *)c->bufs[inst_buf].contents;
            for (uint64_t i = 0; i < inst_count; ++i) {
                if ((uint64_t)descs[i].accelerationStructureIndex >= blas_count) {
                    fire_metal_set_err("Instance accelerationStructureIndex out of bounds");
                    return 0;
                }
            }
            id<MTLCommandQueue> q = fire_metal_ensure_rt_queue(c);
            if (!q) return 0;

            MTLInstanceAccelerationStructureDescriptor *desc = [MTLInstanceAccelerationStructureDescriptor descriptor];
            desc.instanceCount = (NSUInteger)inst_count;
            desc.instanceDescriptorBuffer = c->bufs[inst_buf];
            desc.instancedAccelerationStructures = blasArr;

            MTLAccelerationStructureSizes sizes = [c->device accelerationStructureSizesWithDescriptor:desc];
            id<MTLAccelerationStructure> tlas = [c->device newAccelerationStructureWithSize:sizes.accelerationStructureSize];
            size_t scratch_len = sizes.buildScratchBufferSize < 256 ? 256 : (size_t)sizes.buildScratchBufferSize;
            id<MTLBuffer> scratch = [c->device newBufferWithLength:scratch_len options:MTLResourceStorageModePrivate];
            if (!tlas || !scratch) { fire_metal_set_err("Failed allocating TLAS buffers"); return 0; }

            id<MTLCommandBuffer> cmd = [q commandBuffer];
            id<MTLAccelerationStructureCommandEncoder> enc = [cmd accelerationStructureCommandEncoder];
            [enc buildAccelerationStructure:tlas descriptor:desc scratchBuffer:scratch scratchBufferOffset:0];
            [enc endEncoding];
            [cmd commit];
            [cmd waitUntilCompleted];

            return register_accel(c, tlas);
        }
    }
    return 0;
}

uint64_t fire_sys_metal_set_accel(uint64_t ctx, uint64_t slot, uint64_t accel_h) {
    if (slot >= FIRE_METAL_BUF_SLOTS) fire_sys_fatal("Metal accel slot >= 11");
    if (@available(macOS 26.0, *)) {
        FireMetalCtx *c = fire_metal_get_ctx(ctx);
        if (!c || accel_h == 0 || accel_h >= FIRE_METAL_MAX_ACCELS || !c->accels[accel_h]) return 0;
        MTLResourceID rid = c->accels[accel_h].gpuResourceID;
        if (!c->bound_is_accel[slot] || c->bound_addrs[slot] != rid._impl) {
            c->bound_addrs[slot] = rid._impl;
            c->bound_is_accel[slot] = 1;
            [c->arg_table setResource:rid atBufferIndex:(NSUInteger)slot];
        }
        return 1;
    }
    return 0;
}

uint64_t fire_sys_metal_accel_free(uint64_t ctx, uint64_t accel_h) {
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            FireMetalCtx *c = fire_metal_get_ctx(ctx);
            if (!c || accel_h == 0 || accel_h >= FIRE_METAL_MAX_ACCELS || !c->accels[accel_h]) return 0;
            fire_sys_metal_sync(ctx);
            id<MTLAccelerationStructure> accel = c->accels[accel_h];
            MTLResourceID rid = accel.gpuResourceID;
            for (int i = 0; i < FIRE_METAL_BUF_SLOTS; ++i) {
                if (c->bound_is_accel[i] && c->bound_addrs[i] == rid._impl) { c->bound_addrs[i] = 0; c->bound_is_accel[i] = 0; }
            }
            if (c->residency) { [c->residency removeAllocation:accel]; c->residency_dirty = 1; }
            c->accels[accel_h] = nil;
            return 1;
        }
    }
    return 0;
}
