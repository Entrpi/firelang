#include <metal_stdlib>
using namespace metal;
using namespace metal::raytracing;

kernel void rt_probe(
    device uint *out [[buffer(0)]],
    instance_acceleration_structure tlas [[buffer(9)]],
    texture2d<float, access::sample> tex0 [[texture(0)]],
    constant uint *params [[buffer(11)]],
    uint gid [[thread_position_in_grid]])
{
    if (gid != 0) return;
    ray r;
    r.origin = float3(0.0f, 0.0f, 2.0f);
    r.direction = float3(0.0f, 0.0f, -1.0f);
    r.min_distance = 0.01f;
    r.max_distance = 10.0f;

    intersector<triangle_data, instancing> inter;
    inter.assume_geometry_type(geometry_type::triangle);
    inter.force_opacity(forced_opacity::opaque);
    auto res = inter.intersect(r, tlas, 0xFF);

    if (res.type == intersection_type::triangle) {
        out[0] = as_type<uint>(res.distance);
        out[1] = 1u;
        out[2] = res.instance_id;
    } else {
        out[0] = 0u;
        out[1] = 0u;
        out[2] = 0u;
    }
    constexpr sampler s(coord::normalized, filter::linear, mip_filter::linear, address::clamp_to_edge);
    float4 c = tex0.sample(s, float2(0.5f, 0.5f));
    out[3] = tex0.get_width();
    out[4] = tex0.get_height();
    out[5] = uint(round(c.r * 255.0f));
    out[6] = params[0];
}
