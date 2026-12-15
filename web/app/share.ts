import type { Metadata } from 'next';

export const origin = 'https://firelang.si';

type Page = {
  title: string;
  description: string;
  path: string;
  image: string;
  alt: string;
};

export function share({ title, description, path, image, alt }: Page): Metadata {
  const url = new URL(image, origin).href;
  return {
    title, description,
    alternates: { canonical: path },
    openGraph: {
      title, description, siteName: 'Fire', url: path, type: 'website', locale: 'en_US',
      images: [{ url, secureUrl: url, alt, type: 'image/png', width: 1200, height: 630 }],
    },
    twitter: { card: 'summary_large_image', title, description, images: [{ url, alt }] },
  };
}
