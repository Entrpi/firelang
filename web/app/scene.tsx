'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react';
import type { Backend, mount } from '../renderer/landscape';

const scenes = [
  { title: 'Ember Peak', file: '/volcano.webp' },
  { title: 'Golden Lake', file: '/sunset.webp' },
  { title: 'Night Watch', file: '/midnight.webp' },
];

export default function Scene() {
  const [index, setIndex] = useState(0);
  const [backend, setBackend] = useState<Backend | null>(null);
  const [paused, setPaused] = useState(true);
  const [failed, setFailed] = useState(false);
  const renderer = useRef<ReturnType<typeof mount> | null>(null);
  const poster = useRef<HTMLImageElement>(null);
  const host = useRef<HTMLDivElement>(null);
  const scene = scenes[index];

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setPaused(preference.matches);
    update();
    preference.addEventListener('change', update);
    return () => preference.removeEventListener('change', update);
  }, []);

  useEffect(() => {
    let alive = true;
    const image = poster.current!;
    Promise.all([import('../renderer/landscape'), image.decode()]).then(([{ mount }]) => {
      if (!alive) return;
      renderer.current = mount(host.current!, image, index, setBackend);
    }).catch(() => { if (alive) setFailed(true); });
    return () => {
      alive = false;
      renderer.current?.dispose();
      renderer.current = null;
    };
  }, [index]);

  useEffect(() => { renderer.current?.pause(paused); }, [paused, backend]);

  function change(delta: number) {
    setBackend(null);
    setFailed(false);
    setIndex(current => (current + delta + scenes.length) % scenes.length);
  }
  return (
    <>
      <div className="art" aria-hidden="true">
        <img ref={poster} src={scene.file} alt="" fetchPriority="high" width="1656" height="720" />
        <div className="surface" ref={host} />
      </div>
      <div className="wrap controls">
        <a className="engine" href="#renderer">
          <span className="pixel-dot" />
          {backend ? `Fire + ${backend}` : 'Fire renderer'} <ArrowUpRight size={14} />
        </a>
        <div className="player" role="group" aria-label="Landscape controls">
          <span className="scene-name" aria-live="polite">{scene.title}</span>
          <button aria-label="Previous landscape" onClick={() => change(-1)}><ChevronLeft size={19} /></button>
          <button aria-label={paused ? 'Play animation' : 'Pause animation'} disabled={failed || !backend} onClick={() => setPaused(!paused)}>
            {paused ? <Play size={14} fill="currentColor" /> : <Pause size={14} fill="currentColor" />}
          </button>
          <button aria-label="Next landscape" onClick={() => change(1)}><ChevronRight size={19} /></button>
        </div>
      </div>
    </>
  );
}
