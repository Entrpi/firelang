import { ArrowRight, ExternalLink } from 'lucide-react';
import Navigation from '../navigation';
import { share } from '../share';
import { changelog } from './entries';
import styles from './changelog.module.css';

export const metadata = share({
  title: 'Changelog | Fire',
  description:
    'Release history for Fire, including standalone pure-Fire drop-in CLIs, Lean 4 compiler-pass soundness proofs, and verified cross-platform updates.',
  path: '/changelog',
  image: '/share/fire.png',
  alt: 'Fire Changelog. Track releases, pure-Fire CLIs, and formal compiler-pass proofs.',
});

export default function Changelog() {
  return (
    <>
      <Navigation page="changelog" />
      <main className={'wrap ' + styles.page}>
        <div className={styles.hero}>
          <span className="eyebrow">Release history</span>
          <h1>Changelog</h1>
          <p className={styles.lead}>
            Every published Fire release with verified metrics, pure-Fire CLI parity results,
            formal Lean 4 proof coverage, and honest trust-boundary notes.
          </p>
          <div className={styles.metaLinks}>
            <a href="https://github.com/justrach/firelang/releases" target="_blank" rel="noreferrer">
              GitHub Releases <ExternalLink size={15} />
            </a>
            <a href="https://github.com/justrach/firelang/blob/main/docs/formal-compiler-proofs.md" target="_blank" rel="noreferrer">
              Formal proof &amp; TCB docs <ArrowRight size={15} />
            </a>
            <a href="https://github.com/justrach/firelang/blob/main/AGENTS.md" target="_blank" rel="noreferrer">
              AGENTS.md audit rules <ArrowRight size={15} />
            </a>
          </div>
        </div>

        <aside className={styles.boundary} aria-label="Trust and verification boundary">
          <h2>Trust &amp; verification boundary</h2>
          <p>
            User functions checked via <code>./firec check</code> are Z3-proved, and scalar
            obligations replayed with <code>./fire verify</code> are dual-checked in stock Lean 4 (
            <code>proofs/Replay.lean</code>). The new Lean 4 modules (
            <code>JumpThread.lean</code>, <code>BranchCse.lean</code>, <code>X64Probe.lean</code>,{' '}
            <code>CodegenSafety.lean</code>, <code>LoopLowering.lean</code>,{' '}
            <code>SimdBytes.lean</code>, <code>LoopReg.lean</code>, <code>LoopInline.lean</code>,{' '}
            <code>LoopBranchBuf.lean</code>, <code>LoopCoalesce.lean</code>,{' '}
            <code>SliceBufLoop.lean</code>)
            are <strong>model-level</strong> proofs of pass invariants and counterexamples—they do
            not yet verify the full self-hosted compiler (<code>bootstrap/*.fire</code>, trusted{' '}
            <code>--system</code> mode). Every pure-Fire CLI discloses its thin C runtime imports (
            <code>runtime/os.c</code>, <code>runtime/heap.c</code>, <code>runtime/float.c</code>)
            via <code>./firec --axioms</code> and <code>nm</code> / <code>otool -L</code> (
            <code>readelf -d</code> on Linux).
          </p>
        </aside>

        <section className={styles.timeline} aria-label="Releases">
          {changelog.map(entry => (
            <article key={entry.tag} id={entry.tag} className={styles.entry}>
              <div className={styles.aside}>
                <div className={styles.versionRow}>
                  <a className={styles.version} href={'#' + entry.tag}>
                    {entry.tag}
                  </a>
                  {entry.latest && <span className={styles.latest}>Latest</span>}
                </div>
                <time className={styles.date} dateTime={entry.isoDate}>
                  {entry.date}
                </time>
                <a className={styles.releaseLink} href={entry.releaseUrl} target="_blank" rel="noreferrer">
                  Release assets <ExternalLink size={13} />
                </a>
              </div>

              <div className={styles.body}>
                <h2>{entry.title}</h2>
                <p className={styles.summary}>{entry.summary}</p>
                {entry.note && <p className={styles.note}>{entry.note}</p>}

                {entry.metrics && (
                  <div className={styles.metrics}>
                    {entry.metrics.map(m => (
                      <div key={m.label} className={styles.metric}>
                        <span className={styles.metricValue}>{m.value}</span>
                        <span className={styles.metricLabel}>{m.label}</span>
                      </div>
                    ))}
                  </div>
                )}

                <ul className={styles.list}>
                  {entry.highlights.map(item => (
                    <li key={item.title} className={styles.item}>
                      <span className={styles.badge}>{item.category}</span>
                      <div className={styles.itemBody}>
                        <h3>{item.title}</h3>
                        <p>{item.detail}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            </article>
          ))}
        </section>
      </main>
      <footer>
        <div className="wrap">
          <a className="brand" href="/">
            <img src="/icon.svg" width="21" height="24" alt="" />
            Fire
          </a>
          <a className="text-link" href="/blog/manifesto">
            Read the manifesto <ArrowRight size={16} />
          </a>
        </div>
      </footer>
    </>
  );
}
