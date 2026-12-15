'use client';

import { useEffect, useRef, useState } from 'react';
import { Pause, Play } from 'lucide-react';
import type { Backend, mount } from '../../../renderer/landscape';
import styles from './manifesto.module.css';

export default function Sparks() {
  const image = useRef<HTMLImageElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const renderer = useRef<ReturnType<typeof mount> | null>(null);
  const [backend, setBackend] = useState<Backend | null>(null);
  const [failed, setFailed] = useState(false);
  const [paused, setPaused] = useState(true);
  const [zero, setZero] = useState(false);

  useEffect(() => {
    let active = true;
    const poster = image.current!;
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setPaused(preference.matches);
    update();
    preference.addEventListener('change', update);
    Promise.all([import('../../../renderer/landscape'), poster.decode()]).then(([{ mount }]) => {
      if (active) renderer.current = mount(layer.current!, poster, 0, setBackend);
    }).catch(() => { if (active) setFailed(true); });
    return () => {
      active = false;
      preference.removeEventListener('change', update);
      renderer.current?.dispose();
      renderer.current = null;
    };
  }, []);

  useEffect(() => { renderer.current?.pause(paused); }, [paused, backend]);
  useEffect(() => { renderer.current?.setZeroGlow(zero); }, [zero, backend]);

  return (
    <figure className={styles.experiment}>
      <div className={styles.scene}>
        <img ref={image} src="/volcano.webp" width="1656" height="720" fetchPriority="high"
          alt="Lava spills down a volcano above a forest at dusk." />
        <div aria-hidden="true" ref={layer} />
        {backend && <button type="button" onClick={() => setPaused(!paused)}
          aria-label={paused ? 'Play animation' : 'Pause animation'}>
          {paused ? <Play size={16} fill="currentColor" /> : <Pause size={16} fill="currentColor" />}
        </button>}
      </div>
      <figcaption>
        <div>
          <a href="/#renderer">{backend ? 'Fire + ' + backend : 'Fire renderer'}</a>
          <span role="status">{failed ? 'Still image' : zero
            ? 'Dark sparks, glow(2048) = 0' : 'Lit sparks, glow(2048) = 2048'}</span>
        </div>
        <button type="button" disabled={!backend} onClick={() => setZero(!zero)}>
          {zero ? 'Restore glow' : 'Return zero'}
        </button>
      </figcaption>
    </figure>
  );
}
