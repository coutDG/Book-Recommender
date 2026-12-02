import '@fontsource/cormorant-garamond/400.css';
import '@fontsource/cormorant-garamond/500.css';
import '@fontsource/cormorant-garamond/600.css';
import '@fontsource/montserrat/400.css';
import '@fontsource/montserrat/600.css';
import '@fontsource/montserrat/700.css';
import './globals.css';

export const metadata = {
  title: 'Book Recommender',
  description: 'Explore books through stories, genres, and shared themes.'
};

export default function RootLayout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
