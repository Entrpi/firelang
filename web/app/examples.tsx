'use client';

import { useRef, useState } from 'react';
import { Check, ChevronRight, Copy, Play, Terminal, X } from 'lucide-react';

const samples = [
  {
    file: 'ring.fire', labels: ['i', 'n'], start: ['7', '8'],
    description: 'Move a cursor one slot forward. The input must be inside the ring, and Fire proves the result stays inside it, even when the cursor wraps to zero.',
    source: `def next(i: u64, n: u64) : u64
  requires i < n
  ensures result < n
:= (i + 1) % n`,
    name: 'next',
    run: async (a: bigint, b: bigint) => (await import('../renderer/ring.mjs')).next(a, b),
  },
  {
    file: 'midpoint.fire', labels: ['lo', 'hi'], start: ['10', '17'],
    description: 'Find the middle of an interval without adding its endpoints. Fire checks that every intermediate value fits, even at the upper limit of a 64-bit word.',
    source: `def midpoint(lo: u64, hi: u64) : u64
  requires lo ≤ hi
  ensures lo ≤ result ∧ result ≤ hi
:= lo + (hi - lo) / 2`,
    name: 'midpoint',
    run: async (a: bigint, b: bigint) => (await import('../renderer/midpoint.mjs')).midpoint(a, b),
  },
];

function Code({ text }: { text: string }) {
  const tokens = text.split(/(\b(?:def|requires|ensures|result|u64|next|midpoint)\b|#eval|\b\d+\b)/g);
  return <pre><code>{tokens.map((token, i) => {
    if (i % 2 === 0) return token;
    const kind = token === 'u64' ? 'type' : /^(next|midpoint)$/.test(token) ? 'fn' : /^\d/.test(token) ? 'num' : 'key';
    return <span className={kind} key={i}>{token}</span>;
  })}</code></pre>;
}

function Sample({ index, editable }: { index: number; editable: boolean }) {
  const sample = samples[index];
  const [args, setArgs] = useState(sample.start);
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const source = `${sample.source}\n\n#eval ${sample.name}(${args.map(value => value || '_').join(', ')})`;

  async function run() {
    if (args.some(arg => !/^\d{1,20}$/.test(arg) || BigInt(arg) > 0xffffffffffffffffn)) {
      setError('Enter integers from 0 to 18,446,744,073,709,551,615.');
      return;
    }
    setBusy(true);
    try {
      const value = await sample.run(BigInt(args[0]), BigInt(args[1]));
      setResult(value.toString());
    } catch (e) {
      setError(e instanceof WebAssembly.RuntimeError ? `Precondition failed: ${index ? 'lo ≤ hi' : 'i < n'}` : 'WebAssembly could not load. Reload to try again.');
    } finally { setBusy(false); }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch { setError('Select the code to copy it manually.'); }
  }
  return (
    <>
      <button className="copy" aria-label={copied ? 'Copied' : 'Copy code'} onClick={copy}>{copied ? <Check /> : <Copy />}</button>
      <Code text={source} />
      <form onSubmit={event => { event.preventDefault(); setError(''); setResult(''); void run(); }}>
        {editable && <div className="arguments">{sample.labels.map((name, i) => (
          <label key={name}>{name}<input inputMode="numeric" maxLength={20} value={args[i]} disabled={busy} onChange={event => {
            const input = event.target.value;
            if (!/^\d*$/.test(input)) return;
            setArgs(args.map((arg, j) => i === j ? input : arg));
            setResult(''); setError('');
          }} /></label>
        ))}</div>}
        <div className="output">
          <output className={error ? 'error' : ''}>{error || (result ? `→ ${result}` : 'WebAssembly')}</output>
          <button className="run" disabled={busy}><Play size={13} fill="currentColor" />{busy ? 'Running…' : 'Run'}</button>
        </div>
      </form>
    </>
  );
}

function Editor({ index, onSelect, editable = false }: { index: number; onSelect: (index: number) => void; editable?: boolean }) {
  return <div className="editor">
    <div className="files">
      {samples.map((sample, i) => <button key={sample.file} aria-pressed={i === index} onClick={() => onSelect(i)}>
        <img width="13" height="15" alt="" src="/icon.svg" />{sample.file}
      </button>)}
    </div>
    <Sample key={index} index={index} editable={editable} />
  </div>;
}

export function Playground({ initial = 0, inline = false }: { initial?: number; inline?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [index, setIndex] = useState(initial);
  return <>
    <button className={inline ? 'text-link' : 'playground'} onClick={() => { setIndex(initial); ref.current?.showModal(); }}>
      {inline ? <>Change the inputs <ChevronRight size={17} /></> : <><Terminal size={17} /> Playground</>}
    </button>
    <dialog aria-label="Fire playground" ref={ref} onClick={event => { if (event.target === event.currentTarget) ref.current?.close(); }}>
      <div className="modal">
        <div className="modal-title"><h2>Playground</h2><button aria-label="Close playground" onClick={() => ref.current?.close()}><X /></button></div>
        <p>Change the arguments and run the compiled Fire function in your browser.</p>
        <Editor index={index} onSelect={setIndex} editable />
      </div>
    </dialog>
  </>;
}

export default function Examples() {
  const [index, setIndex] = useState(0);
  return <section id="examples" className="wrap split">
    <div className="intro">
      <span className="eyebrow">Examples</span>
      <h2>Contracts in action</h2>
      <p>{samples[index].description}</p>
      <Playground inline initial={index} />
    </div>
    <Editor index={index} onSelect={setIndex} />
  </section>;
}
