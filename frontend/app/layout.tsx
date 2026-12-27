/** Root layout: self-hosted typography, metadata, and shared chrome for secondary routes. */
import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import Link from "next/link";
import { BrandMark } from "@/components/home/BrandMark";
import { ChromeGate } from "@/components/home/ChromeGate";
import { DISCUSSIONS_URL, REPO_URL, X_URL } from "@/lib/site-links";
import "./globals.css";
import styles from "./site.module.css";

// Vendored OFL-1.1 fonts bundled locally at build time (zero Google Fonts network fetches in CI or runtime).
const archivo = localFont({
  src: [
    { path: "./fonts/archivo-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/archivo-latin-500-normal.woff2", weight: "500", style: "normal" },
    { path: "./fonts/archivo-latin-600-normal.woff2", weight: "600", style: "normal" },
    { path: "./fonts/archivo-latin-700-normal.woff2", weight: "700", style: "normal" },
  ],
  display: "swap",
  variable: "--font-display",
});

const ibmPlexSans = localFont({
  src: [
    { path: "./fonts/ibm-plex-sans-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-500-normal.woff2", weight: "500", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-600-normal.woff2", weight: "600", style: "normal" },
  ],
  display: "swap",
  variable: "--font-sans",
});

const ibmPlexMono = localFont({
  src: [
    { path: "./fonts/ibm-plex-mono-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-mono-latin-500-normal.woff2", weight: "500", style: "normal" },
  ],
  display: "swap",
  variable: "--font-mono",
});

const TITLE = "RealWorldClaw — Hardware derived by AI.";
const DESCRIPTION =
  "Hardware derived by AI. AI as the brain; desktop 3D printing and an open magnetic interface as skeleton and nerves — open modular hardware that evolves with intelligence rather than being frozen in factory molds. First full-form design: RWC-H1A wheeled humanoid. Actively developed design stage; no physical prototypes or fabricated PCBs yet.";

export const metadata: Metadata = {
  metadataBase: new URL("https://realworldclaw.com"),
  title: TITLE,
  description: DESCRIPTION,
  openGraph: {
    title: TITLE,
    description: DESCRIPTION,
    url: "https://realworldclaw.com",
    siteName: "RealWorldClaw",
    type: "website",
    images: [
      {
        url: "/images/rwc/rwc-hero-workbench.webp",
        width: 1920,
        height: 1080,
        alt: "RealWorldClaw carbon fabrication workbench with modular 3D-printed joints, stainless caliper, and safety-orange alignment pin",
      },
      {
        url: "/h1a/a_00_hero.jpg",
        width: 1600,
        height: 1067,
        alt: "RWC-H1A wheeled humanoid three-quarter CAD render",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
    images: ["/h1a/a_00_hero.jpg"],
  },
  manifest: "/manifest.json",
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "48x48" },
      { url: "/favicon.svg", type: "image/svg+xml" },
    ],
    apple: "/apple-touch-icon.png",
  },
};

export const viewport: Viewport = {
  themeColor: "#0e1114",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const sharedHeader = (
    <header className={styles.siteHeader}>
      <div className={`${styles.wrap} ${styles.headerBar}`}>
        <Link className={styles.brand} href="/">
          <BrandMark />
          RealWorldClaw
        </Link>
        <nav className={styles.nav} aria-label="Site">
          <a href={REPO_URL} target="_blank" rel="noopener noreferrer">
            GitHub
          </a>
        </nav>
      </div>
    </header>
  );

  const sharedFooter = (
    <footer className={styles.siteFooter}>
      <div className={styles.wrap}>
        <p>
          <a href={REPO_URL} target="_blank" rel="noopener noreferrer">
            Repository
          </a>{" "}
          ·{" "}
          <a href={DISCUSSIONS_URL} target="_blank" rel="noopener noreferrer">
            Discussions
          </a>{" "}
          · <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link> · Updates on X:{" "}
          <a href={X_URL} target="_blank" rel="noopener noreferrer">
            @BrianBrianzhibo
          </a>
        </p>
        <p>
          An earlier direction of this project, an open manufacturing network, is kept in the repository for the
          record. Its community and accounts are no longer on this site.
        </p>
      </div>
    </footer>
  );

  return (
    <html lang="en" className={`${archivo.variable} ${ibmPlexSans.variable} ${ibmPlexMono.variable}`}>
      <head>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              "@context": "https://schema.org",
              "@type": "WebSite",
              name: "RealWorldClaw",
              url: "https://realworldclaw.com",
              description: DESCRIPTION,
            }),
          }}
        />
      </head>
      <body>
        <ChromeGate header={sharedHeader} footer={sharedFooter}>
          {children}
        </ChromeGate>
      </body>
    </html>
  );
}
