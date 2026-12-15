// Pixel coordinates stay in artwork space across CSS resizes. Sample between
// texels so slow camera motion doesn't step a whole pixel at once.
export const landscape = /* wgsl */ `
@group(0) @binding(0) var art: texture_2d<f32>;
@group(0) @binding(1) var<uniform> camera: vec4f; // seconds, x, y, scene
@group(0) @binding(2) var linearSampler: sampler;

@vertex fn vs(@builtin(vertex_index) id: u32) -> @builtin(position) vec4f {
  let corner = array(vec2f(-1,-1), vec2f(3,-1), vec2f(-1,3));
  return vec4f(corner[id], 0, 1);
}

@fragment fn fs(@builtin(position) pos: vec4f) -> @location(0) vec4f {
  let size = vec2f(textureDimensions(art));
  let uv = pos.xy / size;
  let t = camera.x * 0.104719755; // one revolution per minute
  let depth = smoothstep(0.36, 1.0, uv.y);
  let offset = camera.yz * (0.22 + depth * 0.78);
  let base = (uv - 0.5) * 0.982 + 0.5 + offset;
  // Slow rising heat above the lava, horizontal ripples for the lake.
  let ripple = floor(pos.y * 0.4);
  let heat = sin(ripple * 0.23 + t * 23.0) + sin(ripple * 0.31 + t * 31.0);
  let plume = 1.0 - smoothstep(0.04, 0.26, distance(uv, vec2f(0.72, 0.34)));
  let amount = select(0.0, 1.45 * depth, camera.w == 1.0) + select(0.0, plume, camera.w == 0.0);
  let texel = textureSampleLevel(art, linearSampler, base + vec2f(heat * amount / size.x, 0.0), 0.0).rgb;
  let hot = smoothstep(0.27, 0.9, texel.r - texel.b);
  let pulse = sin(uv.y * 29.0 + t * 32.0) * sin(uv.x * 33.0 + t * 15.0);
  let light = vec3f(0.12, 0.085, 0.025) * (0.4 + pulse) * hot;
  return vec4f(texel + light, 1.0);
}`;

export const sparks = /* wgsl */ `
@group(0) @binding(0) var<storage, read> dots: array<vec4f>;
struct Varying {
  @builtin(position) pos: vec4f,
  @location(0) local: vec2f,
  @location(1) glow: f32,
}
@vertex fn vs(@builtin(vertex_index) i: u32, @builtin(instance_index) n: u32) -> Varying {
  let quad = array(vec2f(-1,-1),vec2f(1,-1),vec2f(1,1),vec2f(-1,-1),vec2f(1,1),vec2f(-1,1));
  let dot = dots[n];
  let corner = quad[i];
  let uv = dot.xy + corner * dot.z * vec2f(0.005, 0.011);
  return Varying(vec4f(uv * vec2f(2,-2) + vec2f(-1,1), 0, 1), corner, dot.w);
}
@fragment fn fs(v: Varying) -> @location(0) vec4f {
  let core = select(0.0, 1.0, max(abs(v.local.x),abs(v.local.y)) < 0.22);
  let halo = pow(max(0.0, 1.0 - length(v.local)), 3.0);
  return vec4f(vec3f(1.0, 0.34, 0.04) * (core + 0.7 * halo) * v.glow, 1.0);
}`;
