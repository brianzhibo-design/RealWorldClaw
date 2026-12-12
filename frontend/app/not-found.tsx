import Link from "next/link";
import styles from "./site.module.css";

export default function NotFound() {
  return (
    <main className={styles.wrap}>
      <div className={styles.center}>
        <p className={styles.code}>404</p>
        <h1>Page not found</h1>
        <p>The page you’re looking for doesn’t exist or has been moved.</p>
        <Link className={`${styles.btn} ${styles.btnPrimary}`} href="/">
          Back to the homepage
        </Link>
      </div>
    </main>
  );
}
