import type { MetadataRoute } from 'next';
import { manifesto } from './blog/post';

export default function sitemap(): MetadataRoute.Sitemap {
  return ['/', '/packages', '/blog', '/changelog', manifesto.href].map(path => ({ url: 'https://firelang.si' + path }));
}
