"use client";

import { useEffect } from "react";
import styles from "./site.module.css";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className={styles.wrap}>
      <div className={styles.center}>
        <h1>Something went wrong</h1>
        <p>An unexpected error occurred while loading this page.</p>
        <div className={styles.actions}>
          <button type="button" className={`${styles.btn} ${styles.btnPrimary}`} onClick={reset}>
            Try again
          </button>
          <button
            type="button"
            className={`${styles.btn} ${styles.btnSecondary}`}
            onClick={() => {
              window.location.href = "/";
            }}
          >
            Back to the homepage
          </button>
        </div>
      </div>
    </main>
  );
}
