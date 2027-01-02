"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

interface ChromeGateProps {
  header: ReactNode;
  footer: ReactNode;
  children: ReactNode;
}

/**
 * Full-bleed routes (/, /execution-api, /lab) render their own integrated sticky navigation,
 * language toggle, and footer. Secondary routes (/privacy, /terms, /docs, 404, etc.)
 * keep the shared layout chrome.
 */
export function ChromeGate({ header, footer, children }: ChromeGateProps) {
  const pathname = usePathname();

  if (pathname === "/" || pathname === "/execution-api" || pathname === "/lab") {
    return <>{children}</>;
  }

  return (
    <>
      {header}
      {children}
      {footer}
    </>
  );
}
