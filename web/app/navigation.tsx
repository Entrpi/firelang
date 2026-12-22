'use client';

import { useEffect, useState } from 'react';
import { Menu, X } from 'lucide-react';
import { Playground } from './examples';

const links = [ ['overview', 'Overview'], ['examples', 'Examples'], ['docs', 'Docs'], ['renderer', 'Renderer'] ];

export default function Navigation({ page = 'home' }: { page?: 'home' | 'packages' | 'blog' | 'changelog' }) {
  const home = page === 'home';
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState('overview');
  useEffect(() => {
    if (!home) return;
    const anchors = links.map(([id]) => document.getElementById(id)!);
    const update = () => {
      const section = anchors.filter(el => el.getBoundingClientRect().top <= innerHeight * 0.32).pop();
      const atEnd = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
      setActive(atEnd ? 'renderer' : section?.id || 'overview');
    };
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  }, [home]);
  return <header onKeyDown={e => { if (e.key === 'Escape') setOpen(false); }}>
    <div className="wrap bar">
      <a className="brand" href={home ? '#overview' : '/'} onClick={() => setOpen(false)}><img src="/icon.svg" width="27" height="30" alt="" />Fire</a>
      <nav id="links" className={open ? 'open' : ''} aria-label="Main">
        {links.map(([id, title]) => <a key={id} href={`${home ? '' : '/'}#${id}`} aria-current={home && id === active ? 'location' : undefined} onClick={() => setOpen(false)}>{title}</a>)}
        <a href="/packages" aria-current={page === 'packages' ? 'page' : undefined} onClick={() => setOpen(false)}>Packages</a>
        <a href="/blog" aria-current={page === 'blog' ? 'page' : undefined} onClick={() => setOpen(false)}>Blog</a>
        <a href="/changelog" aria-current={page === 'changelog' ? 'page' : undefined} onClick={() => setOpen(false)}>Changelog</a>
      </nav>
      <div className="actions"><Playground /><button className="menu" aria-controls="links" aria-expanded={open} aria-label="Toggle navigation" onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</button></div>
    </div>
  </header>;
}
