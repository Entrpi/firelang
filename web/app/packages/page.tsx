import { share } from '../share';
import { ArrowRight, LogIn } from 'lucide-react';
import { identity, loginEnabled } from '../../lib/identity';
import { catalog, storageEnabled } from '../../lib/registry';
import Navigation from '../navigation';
import Publisher from './publisher';
import Registry from './registry';
import styles from './packages.module.css';

export const dynamic = 'force-dynamic';

export const metadata = share({
  title: 'Packages | Fire',
  description: 'Find Fire packages by name or contract, inspect their source and pin a release by checksum.',
  path: '/packages', image: '/share/packages.png',
  alt: 'Fire. Find a package, inspect its source and pin a release. A pixel sunset over a lake.',
});

export default async function Packages({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const loginFailed = (await searchParams).error === 'login';
  const [packages, publisher] = await Promise.all([catalog().catch(() => null), identity()]);
  return <>
    <Navigation page="packages" />
    <main>
      <Registry packages={packages} />
      <section className={`band ${styles.create}`} id="publish" aria-labelledby="create-title">
        <div className="wrap split">
          <div className="intro">
            <span className="eyebrow">Publishing</span>
            <h2 id="create-title">Create a package</h2>
            <p>Replace <code>NAME</code> with your package name. You can build and check a package locally without an account.</p>
            <a className="text-link" href="/skill.md" type="text/markdown">Read the agent guide <ArrowRight size={16} /></a>
          </div>
          <ol className="pipeline">
            <li>
              <h3>Start a library</h3>
              <p>Initialize the project, then write your functions and contracts.</p>
              <pre><code>fire pkg init NAME</code></pre>
            </li>
            <li>
              <h3>Pack and preview</h3>
              <p>Generate a <code>NAME-VERSION.firepkg</code> file and preview the release without publishing it.</p>
              <pre><code>{`fire -C NAME pack\nfire -C NAME publish --dry-run`}</code></pre>
            </li>
            <li>
              <h3>Publish to the registry</h3>
              {storageEnabled() && publisher ? <Publisher handle={publisher} /> : storageEnabled() && loginEnabled() ? <>
                {loginFailed && <p role="alert">Sign-in didn’t finish. Try again to publish.</p>}
                <p>Codegraff only confirms your identity. Fire never requests access to your CLI, projects or API. Upload a reviewed file here or create a Fire token for one package.</p>
                <div className="ctas"><a className="primary" href="/api/auth/login">Sign in with Codegraff <LogIn size={17} /></a></div>
              </> : <p>Public uploads are closed. Share the file directly and install it with <code>fire add ./NAME-VERSION.firepkg</code>.</p>}
            </li>
          </ol>
        </div>
      </section>
    </main>
    <footer><div className="wrap"><a className="brand" href="/"><img src="/icon.svg" width="21" height="24" alt="" />Fire</a><span>firelang.si</span></div></footer>
  </>;
}
