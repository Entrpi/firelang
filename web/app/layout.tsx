import type { Metadata } from 'next';
import localFont from 'next/font/local';
import './globals.css';

const nanosans = localFont({
  variable: '--font-sans',
  src: [
    { path: './fonts/Nanosans-Regular.woff2', weight: '400' },
    { path: './fonts/Nanosans-Medium.woff2', weight: '500' },
    { path: './fonts/Nanosans-SemiBold.woff2', weight: '600' },
  ],
});

const nanosansMono = localFont({
  variable: '--font-mono',
  adjustFontFallback: false,
  src: [
    { path: './fonts/NanosansMono-Regular.woff2', weight: '400' },
    { path: './fonts/NanosansMono-Medium.woff2', weight: '500' },
  ],
});

export const metadata: Metadata = {
  metadataBase: new URL('https://firelang.si'),
  alternates: { canonical: '/', types: { 'text/markdown': '/skill.md' } },
  openGraph: {
    siteName: 'Fire', url: '/', type: 'website',
    images: [{ url: '/volcano.webp', width: 1656, height: 720, alt: 'Ember Peak at night' }],
  },
  title: 'Fire — A programming language for agents',
  description: 'Write functions with checkable contracts and build native executables for Linux, Windows and macOS. Read the Fire agent skill or try the browser playground.',
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${nanosans.variable} ${nanosansMono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
