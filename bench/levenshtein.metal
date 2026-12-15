#include <metal_stdlib>
using namespace metal;

struct Word { ushort length; uchar bytes[750]; };

// One 32-lane SIMD group per pair. Lane L owns W adjacent columns and
// computes row tick-L. The last cell of lane L-1 from the previous tick
// supplies its left neighbor, without shared memory or a group barrier.
template <uint W>
inline void strips(device const Word &a, device const Word &b, uint lane, device ushort &out) {
    const uint m = a.length, n = b.length;
    const uint lastLane = (m - 1) / W;
    ushort above[W];
    uchar chars[W];
    for (uint j = 0; j < W; ++j) {
        const uint col = lane * W + j;
        above[j] = ushort(col + 1);
        chars[j] = col < m ? a.bytes[col] : 0;
    }
    ushort end = ushort((lane + 1) * W);
    ushort diagonal = ushort(lane * W);
    for (uint tick = 1; tick <= n + lastLane; ++tick) {
        // All lanes must participate, including those filling/draining the pipeline.
        ushort incoming = simd_shuffle_up(end, 1);
        ushort left = lane == 0 ? ushort(tick) : incoming;
        const uint i = tick - lane;
        if (i >= 1 && i <= n) {
            const uchar x = b.bytes[i - 1];
            ushort d = diagonal;
            diagonal = left;
            for (uint j = 0; j < W; ++j) {
                const ushort old = above[j];
                const ushort cost = x != chars[j];
                left = min(ushort(d + cost), ushort(min(old, left) + 1));
                above[j] = left;
                d = old;
            }
            end = left;
        }
    }
    // Padding to the right of the last real column never feeds back into it.
    if (lane == lastLane) out = above[(m - 1) % W];
}

kernel void distances(device const Word *words [[buffer(0)]],
                      device const ushort2 *jobs [[buffer(1)]],
                      device ushort *out [[buffer(2)]],
                      uint job [[threadgroup_position_in_grid]],
                      uint lane [[thread_index_in_threadgroup]]) {
    device const Word &left = words[jobs[job].x];
    device const Word &right = words[jobs[job].y];
    device const Word &a = left.length <= right.length ? left : right;
    device const Word &b = left.length <= right.length ? right : left;
    if (a.length == 0) {
        if (lane == 0) out[job] = b.length;
    } else if (a.length <= 32) strips<1>(a, b, lane, out[job]);
    else if (a.length <= 64) strips<2>(a, b, lane, out[job]);
    else if (a.length <= 256) strips<8>(a, b, lane, out[job]);
    else strips<24>(a, b, lane, out[job]); // 32 * 24 >= 750
}
