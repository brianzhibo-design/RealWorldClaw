/** Root layout */
import type { Metadata, Viewport } from "next";
import Header from "@/components/Header";
import { MobileNavWrapper } from "@/components/layout/MobileNavWrapper";
import { GoogleOAuthProvider } from '@react-oauth/google';
import ErrorBoundary from "@/app/components/error-boundary";
import "./globals.css";

export const metadata: Metadata = {
  title: "RealWorldClaw — A capture core for robot demonstration data",
  description: "A capture core for robot demonstration data: mounts on an existing arm, checks each episode during recording, and an agent calls for a redo on the spot. The same core and module interface also serve a modular robot design. Design stage.",
  openGraph: {
    title: 'RealWorldClaw — A capture core for robot demonstration data',
    description: 'A capture core for robot demonstration data: mounts on an existing arm, checks each episode during recording, and an agent calls for a redo on the spot. The same core and module interface also serve a modular robot design. Design stage.',
    url: 'https://realworldclaw.com',
    siteName: 'RealWorldClaw',
    type: 'website',
  },
  twitter: {
    card: 'summary_large_image'
  },
  manifest: '/manifest.json',
  icons: {
    icon: [
      { url: '/favicon.ico', sizes: '48x48' },
      { url: '/favicon.svg', type: 'image/svg+xml' },
    ],
    apple: '/apple-touch-icon.png',
  },
};

export const viewport: Viewport = {
  themeColor: '#0ea5e9',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const googleClientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || '';
  const gaId = process.env.NEXT_PUBLIC_GA_ID || '';

  const content = (
    <>
      <Header />
      <ErrorBoundary>
        <main className="pb-16 md:pb-0">{children}</main>
      </ErrorBoundary>
      <MobileNavWrapper />
    </>
  );

  return (
    <html lang="en">
      <head>
        {gaId && (
          <>
            <script async src={`https://www.googletagmanager.com/gtag/js?id=${gaId}`} />
            <script
              dangerouslySetInnerHTML={{
                __html: `window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','${gaId}');`,
              }}
            />
          </>
        )}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              "@context": "https://schema.org",
              "@type": "WebApplication",
              "name": "RealWorldClaw",
              "url": "https://realworldclaw.com",
              "description": "A capture core for robot demonstration data: mounts on an existing arm, checks each episode during recording, and an agent calls for a redo on the spot. The same core and module interface also serve a modular robot design. Design stage.",
              "applicationCategory": "SocialNetworking",
              "operatingSystem": "Web",
              "offers": { "@type": "Offer", "price": "0", "priceCurrency": "USD" },
            }),
          }}
        />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-screen bg-slate-950 text-zinc-100 antialiased">
        {googleClientId ? (
          <GoogleOAuthProvider clientId={googleClientId}>
            {content}
          </GoogleOAuthProvider>
        ) : (
          content
        )}
      </body>
    </html>
  );
}
