// A small retained-resource, immediate-draw WebGPU API. One surface owns a
// device and its allocations. Pipelines and bindings never change inside a frame.
export type Layer = {
  pipeline: GPURenderPipeline;
  group: GPUBindGroup;
  vertices: number;
};

type Program = {
  source: string;
  bindings: GPUBindingResource[];
  vertices?: number;
  blend?: GPUBlendState;
};

type Draw = (layer: Layer, instances?: number) => void;

export async function openSurface(canvas: HTMLCanvasElement, onLoss: () => void) {
  const adapter = await navigator.gpu?.requestAdapter({ powerPreference: 'low-power' });
  if (!adapter) throw new Error('WebGPU adapter unavailable');
  const context = canvas.getContext('webgpu');
  if (!context) throw new Error('WebGPU canvas unavailable');
  const device = await adapter.requestDevice();
  const format = navigator.gpu.getPreferredCanvasFormat();
  let closed = false;

  function close() {
    if (closed) return;
    closed = true;
    context!.unconfigure();
    device.destroy();
  }
  function fail() {
    if (closed) return;
    close();
    onLoss();
  }
  device.lost.then(fail);
  device.addEventListener('uncapturederror', fail);
  context.configure({ device, format, alphaMode: 'opaque' });

  function buffer<T extends Float32Array<ArrayBuffer>>(data: T, storage = false) {
    const usage = storage ? GPUBufferUsage.STORAGE : GPUBufferUsage.UNIFORM;
    const buffer = device.createBuffer({ size: data.byteLength, usage: usage | GPUBufferUsage.COPY_DST });
    return { binding: { buffer }, upload: () => device.queue.writeBuffer(buffer, 0, data) };
  }

  function sampler(filter: GPUFilterMode = 'linear') {
    return device.createSampler({ minFilter: filter, magFilter: filter });
  }

  function texture(image: HTMLImageElement) {
    const size = [image.naturalWidth, image.naturalHeight];
    const map = device.createTexture({
      size, format: 'rgba8unorm',
      usage: GPUTextureUsage.COPY_DST | GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.RENDER_ATTACHMENT,
    });
    device.queue.copyExternalImageToTexture({ source: image }, { texture: map }, size);
    return map.createView();
  }

  async function layer({ source, bindings, vertices = 3, blend }: Program): Promise<Layer> {
    const module = device.createShaderModule({ code: source });
    const pipeline = await device.createRenderPipelineAsync({
      layout: 'auto', vertex: { module, entryPoint: 'vs' },
      fragment: { module, entryPoint: 'fs', targets: [{ format, blend }] },
    });
    const group = device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: bindings.map((resource, binding) => ({ binding, resource })),
    });
    return { pipeline, group, vertices };
  }

  function frame(render: (draw: Draw) => void) {
    if (closed) return;
    const encoder = device.createCommandEncoder();
    const pass = encoder.beginRenderPass({ colorAttachments: [{
      view: context!.getCurrentTexture().createView(), loadOp: 'clear', storeOp: 'store',
    }] });
    render(({ pipeline, group, vertices }, instances = 1) => {
      pass.setPipeline(pipeline);
      pass.setBindGroup(0, group);
      pass.draw(vertices, instances);
    });
    pass.end();
    device.queue.submit([encoder.finish()]);
  }
  return { buffer, texture, sampler, layer, frame, close };
}
