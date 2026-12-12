import Link from "next/link";
import styles from "../site.module.css";

export const metadata = {
  title: "Privacy Policy — RealWorldClaw",
};

export default function PrivacyPolicy() {
  return (
    <main className={styles.wrap}>
      <article className={`${styles.page} ${styles.legal}`}>
        <p className={styles.back}>
          <Link href="/">← Back to the homepage</Link>
        </p>
        <h1>Privacy Policy</h1>
        <p className={styles.status}>
          <strong>Update, 12 December 2026.</strong> The earlier community platform is no longer offered on
          this site, and this site no longer has accounts, sign-in, forms or analytics. The policy below is
          the earlier text, unchanged.
        </p>
        <section>
          <h2>Information We Collect</h2>
          <p>
            RealWorldClaw collects the following types of information to provide and improve our matching platform:
          </p>
          <ul>
            <li><strong>Account Information:</strong> Email address and username when you register</li>
            <li><strong>Technical Data:</strong> IP addresses for security and service delivery</li>
            <li><strong>User Content:</strong> Files and documents you upload for matching purposes</li>
            <li><strong>Communication Data:</strong> Messages sent through our platform</li>
          </ul>
        </section>

        <section>
          <h2>How We Use Your Information</h2>
          <p>Your information is used to:</p>
          <ul>
            <li>Facilitate matching between users and makers</li>
            <li>Provide customer support and platform services</li>
            <li>Maintain platform security and prevent fraud</li>
            <li>Improve our services and user experience</li>
          </ul>
        </section>

        <section>
          <h2>Information Sharing</h2>
          <p>
            We <strong>do not sell</strong> your personal information to third parties. Your data may be shared only:
          </p>
          <ul>
            <li>With other platform users as necessary for matching (e.g., project details)</li>
            <li>With service providers who assist in platform operations</li>
            <li>When required by law or to protect platform integrity</li>
          </ul>
        </section>

        <section>
          <h2>Your Rights</h2>
          <p>You have the right to:</p>
          <ul>
            <li>Access and update your personal information</li>
            <li>Request deletion of your account and associated data</li>
            <li>Export your data in a portable format</li>
            <li>Opt out of non-essential communications</li>
          </ul>
        </section>

        <section>
          <h2>Cookies and Tracking</h2>
          <p>
            We use cookies only for essential platform functionality, specifically to maintain your session token. 
            We do not use tracking cookies for advertising or analytics purposes.
          </p>
        </section>

        <section>
          <h2>Data Security</h2>
          <p>
            We implement appropriate technical and organizational measures to protect your personal information 
            against unauthorized access, alteration, disclosure, or destruction.
          </p>
        </section>

        <section>
          <h2>Contact Us</h2>
          <p>
            For any questions about this Privacy Policy or to exercise your privacy rights, please contact us at:
          </p>
          <p>privacy@realworldclaw.com</p>
        </section>

        <section>
          <h2>Updates to This Policy</h2>
          <p>
            We may update this Privacy Policy from time to time. We will notify users of any material changes 
            via email or platform notification.
          </p>
          <p className={styles.updated}>Last updated: February 2025</p>
        </section>
      </article>
    </main>
  );
}
