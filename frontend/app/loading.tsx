import styles from "./site.module.css";

export default function Loading() {
  return (
    <main className={styles.wrap} aria-busy="true">
      <div className={styles.page}>
        <p className={styles.muted}>Loading…</p>
      </div>
    </main>
  );
}
