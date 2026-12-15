'use client';

import { useEffect, useState } from 'react';
import { Check, Copy, FileText } from 'lucide-react';

export default function CopyGuide({ guide }: { guide: string }) {
  const [state, setState] = useState<'ready' | 'copied' | 'manual'>('ready');
  useEffect(() => {
    if (state !== 'copied') return;
    const timer = setTimeout(() => setState('ready'), 2000);
    return () => clearTimeout(timer);
  }, [state]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(guide);
      setState('copied');
    } catch {
      setState('manual');
    }
  }

  if (state === 'manual') {
    return <a className="secondary" href="/skill.md" type="text/markdown"><FileText size={17} /> Open to copy</a>;
  }
  return <button className="secondary" type="button" onClick={copy} aria-live="polite">
    {state === 'copied' ? <><Check size={17} /> Copied!</> : <><Copy size={17} /> Copy for agents</>}
  </button>;
}
