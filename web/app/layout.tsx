import type { Metadata, Viewport } from 'next';
import { origin } from './share';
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

export const viewport: Viewport = { themeColor: '#0b0b0c', colorScheme: 'dark' };

export const metadata: Metadata = {
  metadataBase: new URL(origin),
  applicationName: 'Fire',
  category: 'Technology',
  authors: [{ name: 'Fire', url: origin }],
  creator: 'Fire',
  publisher: 'Fire',
  keywords: ['Fire', 'Firelang', 'Fire Code', 'programming language', 'AI agents', 'evolutionary search', 'formal verification', 'WebAssembly'],
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${nanosans.variable} ${nanosansMono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
