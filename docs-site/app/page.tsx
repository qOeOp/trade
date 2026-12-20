import { HomePageContent, homeMetadata, homeTitle } from '@/components/home-page';
import type { Metadata } from 'next';

// The layout's title template reaches only child segments, so the root page writes its title whole.
export const metadata: Metadata = { ...homeMetadata, title: `${homeTitle} | Trade Research` };

/** The site root shows the home page; its canonical URL is /zh/. */
export default function RootPage() {
  return <HomePageContent />;
}
