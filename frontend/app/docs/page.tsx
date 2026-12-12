"use client";
import { useEffect } from "react";
import styles from "../site.module.css";

export default function DocsPage() {
  useEffect(() => {
    window.location.href = "https://brianzhibo-design.github.io/RealWorldClaw/docs/";
  }, []);

  return (
    <main className={styles.wrap}>
      <div className={styles.page}>
        <p className={styles.muted}>Redirecting to the documentation…</p>
      </div>
    </main>
  );
}
