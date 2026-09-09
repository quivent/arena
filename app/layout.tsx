import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Arena — Research Collective',
  description: 'Discourses, Hive research, shared discoveries, and evidence-governed model development.',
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
