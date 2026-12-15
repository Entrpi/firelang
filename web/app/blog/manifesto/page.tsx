import type { Metadata } from 'next';
import { ArrowUpRight } from 'lucide-react';
import Sparks from './sparks';
import styles from './manifesto.module.css';
import { manifesto as post } from '../post';
import { origin } from '../../share';
import LogExample from './log-example';

const headline = post.title;
const title = headline + ' | The Fire Manifesto';
const description = post.description;
const url = origin + post.href;
const image = origin + post.image;
const video = origin + '/manifesto/preview.mp4';
const alt = post.alt;
const repository = 'https://github.com/justrach/firelang';
const keywords = ['Fire', 'Fire Code', 'programming languages', 'evolutionary search', 'AI agents', 'verification', 'WebGPU'];

export const metadata: Metadata = {
  title, description, keywords,
  alternates: { canonical: url },
  openGraph: {
    title, description, type: 'article', siteName: 'Fire', url, locale: 'en_US',
    section: 'Manifesto', tags: keywords, publishedTime: post.published,
    images: [{ url: image, secureUrl: image, alt, type: 'image/png', width: 1200, height: 630 }],
    videos: [{ url: video, secureUrl: video, type: 'video/mp4', width: 1200, height: 630 }],
  },
  twitter: { card: 'summary_large_image', title, description, images: [{ url: image, alt }] },
};

const publisher = { '@type': 'Organization', name: 'Fire', url: origin };
const article = {
  '@context': 'https://schema.org', '@type': 'BlogPosting',
  headline, description, url, datePublished: post.published, mainEntityOfPage: url, inLanguage: 'en', keywords,
  author: publisher, publisher, articleSection: 'Manifesto',
  isPartOf: { '@type': 'Blog', name: 'Fire Blog', url: origin + '/blog' },
  image: { '@type': 'ImageObject', url: image, width: 1200, height: 630 },
};

export default function Manifesto() {
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(article) }} />
      <header>
        <div className={'wrap bar ' + styles.bar}>
          <a className="brand" href="/"><img src="/icon.svg" width="27" height="30" alt="" />Fire</a>
          <span><a href="/blog">Blog</a></span>
          <a className={styles.guide} href={repository}>GitHub <ArrowUpRight size={16} /></a>
        </div>
      </header>
      <main className={styles.page}>
        <article>
          <h1>{headline}</h1>
          <time dateTime={post.published}>{post.date}</time>
          <p className={styles.lead}>What if a programming language could evolve as quickly as the AI models that write it? Who would get to decide what survives?</p>
          <p>We believe everyone should have a hand in writing the software they live with. That includes the power to change the language underneath it. Today, that power belongs to very few people.</p>

          <Sparks />

          <h2>The invisible spark</h2>
          <p>The sparks above run on <a href={repository}>Fire</a>, our open source programming language for AI agents. <span className={styles.interactive}>Try “Return zero” and watch the moving sparks disappear.</span><span className={styles.paper}>Imagine setting the brightness of every moving spark to zero.</span> Here’s the surprising part. Fire accepts this change.</p>
          <pre aria-label="Fire brightness function with a missing requirement"><code><span>def</span> glow(age: u64) : u64{'\n'}  <span>requires</span> age &lt; 4096{'\n'}  <span>ensures</span> result &lt;= 2048{'\n'}:= 0</code></pre>
          <p>We said a spark must never get too bright. We forgot to say it had to light up.</p>
          <p>You can fix this without knowing how to write Fire. Tell an agent, “Halfway through its life, the spark should be at full brightness.” Here’s how to check that promise.</p>
          <pre><code><span>theorem</span> peak() : glow(2048) = 2048 := <span>by</span> decide</code></pre>
          <p>With that one line, Fire rejected the shortcut. The version running on <a href="/#renderer">our homepage</a> passed. We compile it to WebAssembly to control the glow of each spark. WebGPU draws them on supported devices.</p>

          <h2>Who gets to change the rules?</h2>
          <p>Imagine a teacher who builds a reading app. It works on her laptop. On the oldest phones in her classroom, the battery dies before the last lesson.</p>
          <p>Her definition of better is simple. A single charge should last the school day. She should be able to contribute that test and run it on the phones she has. If her agent finds a cheaper way to draw a page, every school using the same code could benefit.</p>
          <p>An agent can write code few humans would want to read. Anyone who depends on that code should still be able to understand the promise it makes, challenge it and check the result.</p>

          <h2>How an improvement survives</h2>
          <p>In the <a href="https://arxiv.org/abs/2505.22954">Darwin Gödel Machine</a> experiment, coding agents changed their own code. An archive let them build on earlier attempts. With Fire, we’re applying that idea to the tools agents use to write software.</p>
          <p>Imagine two ways of translating the same program into machine instructions. An agent makes small changes to the compiler. We check the answers and measure the versions that pass. The winner becomes the starting point for the next attempt. That’s hill climbing.</p>
          <p>In one trial, an agent cut two functions from 34 instructions to 21. Another agent built on the open GitHub draft and got to 9. Both versions passed 352 checks. People still review what gets merged.</p>

          <h2>A language anyone can improve</h2>
          <p>We call the goal <em>Darwin complete</em>. Anyone, anywhere, should be able to propose a change to the language. Anyone else should be able to verify it. If it meets the agreed rules and improves the result, it should get in. Each new model can pick up where the last one left off.</p>
          <p>The same promise should travel from a workstation to the smallest phone. The language should adapt to the hardware, even if the code that keeps that promise looks entirely different on each device.</p>
          <p>We’ll know we’ve made progress when the next classroom gets a full day of reading because a teacher halfway around the world helped change a compiler.</p>

          <h2 id="fire-code">Introducing Fire Code</h2>
          <p>We built <a href={repository + '/tree/main/harness'}>Fire Code</a>, a terminal coding agent written in Fire. It can search a project, edit files and run tests. We wanted to see whether the same process that improved the compiler could improve the agent itself.</p>
          <p>When a build fails, the error can be buried in pages of output. If Fire Code can show the model just 4,096 bytes, which parts should it keep?</p>
          <p>We started by taking half from the beginning and half from the end. In one test log, the error starts 2,505 bytes from the end. We missed it by 457 bytes.</p>
          <LogExample />
          <p>We tried 38 variations over five generations. When only the last part of a failed build log mentions an error, the winner gives it more space. In this case, it kept the first 512 bytes and the last 3,584. This time the model could see what failed.</p>
          <p>We tested the winner on 40 synthetic logs it had never seen. We checked whether the preview kept both the build target and the outcome. The old rule kept 65 of 80 clues. The new one kept all 80 in the same space.</p>
          <p>To repeat the experiment on an Apple Silicon Mac, follow the <a href={repository + '#evolving-fire-code-in-an-offline-lab'}>lab setup</a> and run this from the Fire checkout. It works offline without an API key.</p>
          <pre><code>./fire code lab evolve --seed 42</code></pre>
          <p>What would you ask it to keep? You can <a href={repository + '/blob/main/harness/lab/fixtures.py'}>change the test</a>, run the search again and <a href={repository + '/pulls'}>propose your version</a>. That’s how you get a say in what survives.</p>
        </article>
      </main>
      <footer><div className="wrap">
        <a className="brand" href="/"><img src="/icon.svg" width="22" height="24" alt="" />Fire</a>
        <a href="/#examples" className={styles.guide}>Try Fire <ArrowUpRight size={16} /></a>
      </div></footer>
    </>
  );
}
