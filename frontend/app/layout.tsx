/** Root layout: light one-page site; the header and footer are shared by every page. */
import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";
import Link from "next/link";
import { DISCUSSIONS_URL, REPO_URL, X_URL } from "@/lib/site-links";
import "./globals.css";
import styles from "./site.module.css";

// Self-hosted at build time: pages make no requests to Google.
const inter = Inter({ subsets: ["latin"], display: "swap", variable: "--font-inter" });

const TITLE = "RealWorldClaw — Give every AI a body";
const DESCRIPTION =
  "Give every AI a body. RealWorldClaw keeps designing modules, components, interfaces and protocols, with 3D printing first, so the open-source community can keep creating better bodies for AI agents. First use: a capture core for existing robot arms. Design stage.";

export const metadata: Metadata = {
  title: TITLE,
  description: DESCRIPTION,
  openGraph: {
    title: TITLE,
    description: DESCRIPTION,
    url: "https://realworldclaw.com",
    siteName: "RealWorldClaw",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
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
  themeColor: "#fbfbf9",
};

function Logo() {
  return (
    <svg viewBox="0 0 136 136" aria-hidden="true">
      <g fill="none" stroke="#0891b2" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round">
        <path d="M19 106V30h17a16 16 0 0 1 0 32H19" />
        <path d="M43 60.5 59 106 79 30l20 76 20-72" />
      </g>
      <circle cx="119" cy="34" r="9" fill="#f97316" />
    </svg>
  );
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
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
        <header className={styles.siteHeader}>
          <div className={`${styles.wrap} ${styles.headerBar}`}>
            <Link className={styles.brand} href="/">
              <Logo />
              RealWorldClaw
            </Link>
            <nav className={styles.nav} aria-label="Site">
              <a href={REPO_URL}>GitHub</a>
            </nav>
          </div>
        </header>
        {children}
        <footer className={styles.siteFooter}>
          <div className={styles.wrap}>
            <p>
              <a href={REPO_URL}>Repository</a> · <a href={DISCUSSIONS_URL}>Discussions</a> ·{" "}
              <Link href="/privacy">Privacy</Link> · Updates on X: <a href={X_URL}>@BrianBrianzhibo</a>
            </p>
            <p>
              An earlier direction of this project, an open manufacturing network, is kept in the repository for the
              record. Its community and accounts are no longer on this site.
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
