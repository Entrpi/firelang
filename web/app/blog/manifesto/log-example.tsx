import styles from './log-example.module.css';

// Case 6 from cases(True) in harness/lab/fixtures.py. The last diagnostic
// starts 2,505 bytes before EOF. The two preview rules use 8 blocks each.
const bytes = 15585;
const offset = 13080;
const budget = 4096;

function Preview({ head }: { head: number }) {
  const tail = budget - head;
  const included = offset >= bytes - tail;
  return (
    <div className={included ? styles.evolved : styles.original}>
      <div className={styles.labels}>
        <span>First {head.toLocaleString('en-US')} B</span>
        <span>Last {tail.toLocaleString('en-US')} B</span>
      </div>
      <div className={styles.log} aria-hidden="true">
        <i style={{ width: (100 * head / bytes) + '%' }} />
        <b style={{ left: (100 * offset / bytes) + '%' }} />
        <i style={{ width: (100 * tail / bytes) + '%' }} />
      </div>
      <samp>
        target=network stage=check<br />
        {included ? <strong>error: FAILED: missing definition</strong> : <span>[error outside preview]</span>}
      </samp>
    </div>
  );
}

export default function LogExample() {
  return (
    <figure className={styles.example}>
      <figcaption>One test log, 15,585 bytes</figcaption>
      <label><input type="checkbox" role="switch" />Use the evolved rule</label>
      <div className={styles.results} aria-live="polite" aria-atomic="true">
        <Preview head={2048} />
        <Preview head={512} />
      </div>
      <small>Orange shows what the agent keeps. The white line marks the error.</small>
    </figure>
  );
}
