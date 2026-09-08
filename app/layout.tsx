import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Arena',
  description: 'Evidence-governed autonomous training for the Council.',
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body suppressHydrationWarning>{children}</body>
    </html>
  );
}
