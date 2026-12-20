#include <metal_stdlib>
using namespace metal;

// Dependent dispatches exercise a real buffer and the parameter ring.
kernel void metal_recurrence(device uint *words [[buffer(0)]],
                            constant uint *params [[buffer(11)]],
                            uint i [[thread_position_in_grid]]) {
    words[i] = words[i] * 3u + i + params[0];
}
