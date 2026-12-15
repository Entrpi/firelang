import type { Metadata } from 'next';
import { ArrowRight } from 'lucide-react';
import Navigation from '../navigation';
import { manifesto as post } from './post';
import styles from './blog.module.css';

const title = 'Fire Blog';
const description = 'Stories and experiments from the people building Fire and Fire Code.';

export const metadata: Metadata = {
  title, description, alternates: { canonical: '/blog' },
  openGraph: {
    title, description, siteName: 'Fire', type: 'website', url: '/blog',
    images: [{ url: post.image, alt: post.alt, width: 1200, height: 630 }],
  },
  twitter: { card: 'summary_large_image', title, description, images: [{ url: post.image, alt: post.alt }] },
};

export default function Blog() {
  return <>
    <Navigation page="blog" />
    <main className={'wrap ' + styles.index}>
      <h1>Blog</h1>
      <article>
        <a className={styles.entry} href={post.href}>
          <img src="/volcano.webp" alt="" width="1656" height="720" fetchPriority="high" />
          <div>
            <time dateTime={post.published}>{post.date}</time>
            <h2>{post.title}</h2>
            <p>{post.description}</p>
            <span>Read the manifesto <ArrowRight size={18} /></span>
          </div>
        </a>
      </article>
    </main>
    <footer><div className="wrap">
      <a className="brand" href="/"><img src="/icon.svg" width="21" height="24" alt="" />Fire</a>
      <a href={post.href + '#fire-code'}>Meet Fire Code</a>
    </div></footer>
  </>;
}
