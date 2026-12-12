import Link from "next/link";
import styles from "../site.module.css";

export const metadata = {
  title: "Terms of Service — RealWorldClaw",
};

export default function TermsOfService() {
  return (
    <main className={styles.wrap}>
      <article className={`${styles.page} ${styles.legal}`}>
        <p className={styles.back}>
          <Link href="/">← Back to the homepage</Link>
        </p>
        <h1>Terms of Service</h1>
        <p className={styles.status}>
          <strong>Update, 12 December 2026.</strong> The earlier community platform is no longer offered on
          this site, and this site no longer has accounts, sign-in, forms or analytics. The terms below are
          the earlier text, unchanged.
        </p>
        <section>
          <h2>Platform Nature</h2>
          <p>
            RealWorldClaw is a matching platform that connects users with makers and service providers. 
            We are not a manufacturer or service provider ourselves, but rather facilitate connections 
            between independent parties. We do not manufacture products or directly provide services.
          </p>
        </section>

        <section>
          <h2>User Responsibilities</h2>
          <p>As a user of our platform, you agree to:</p>
          <ul>
            <li>Upload only legal, non-infringing files and documents</li>
            <li>Provide truthful and accurate information in all interactions</li>
            <li>Respect intellectual property rights of others</li>
            <li>Use the platform for legitimate business purposes only</li>
            <li>Comply with all applicable laws and regulations</li>
            <li>Maintain the confidentiality of your account credentials</li>
          </ul>
        </section>

        <section>
          <h2>Maker Responsibilities</h2>
          <p>Makers and service providers on our platform are responsible for:</p>
          <ul>
            <li>Delivering quality work that meets agreed specifications</li>
            <li>Meeting delivery timelines and communication commitments</li>
            <li>Maintaining appropriate skills and capabilities</li>
            <li>Handling customer service and support for their work</li>
            <li>Complying with all relevant industry standards and regulations</li>
          </ul>
        </section>

        <section>
          <h2>Platform Responsibilities</h2>
          <p>RealWorldClaw is responsible for:</p>
          <ul>
            <li>Facilitating matches between users and makers</li>
            <li>Maintaining platform security and functionality</li>
            <li>Protecting user privacy in accordance with our Privacy Policy</li>
            <li>Providing customer support for platform-related issues</li>
            <li>Processing payments and transactions securely</li>
          </ul>
        </section>

        <section>
          <h2>Intellectual Property</h2>
          <p>
            Users retain full ownership of all intellectual property rights in the content, 
            designs, and materials they upload to or create through the platform. 
            By using our platform, you grant us a limited license to display and process 
            your content solely for the purpose of providing our services.
          </p>
        </section>

        <section>
          <h2>Dispute Resolution</h2>
          <p>
            In case of disputes between users and makers, we encourage direct communication 
            and good faith resolution. While we may provide mediation support, 
            final resolution of disputes is the responsibility of the involved parties. 
            Any legal disputes shall be resolved through binding arbitration.
          </p>
        </section>

        <section>
          <h2>Disclaimers</h2>
          <p>
            The platform is provided &ldquo;as is&rdquo; without warranties of any kind. 
            We disclaim all warranties, express or implied, including but not limited to 
            merchantability, fitness for a particular purpose, and non-infringement. 
            We are not liable for any indirect, incidental, special, or consequential damages.
          </p>
        </section>

        <section>
          <h2>Service Termination</h2>
          <p>
            We reserve the right to suspend or terminate accounts that violate these terms 
            or engage in harmful behavior. Users may also terminate their accounts at any time. 
            Upon termination, access to the platform will cease, though certain data may be 
            retained as required by law or for legitimate business purposes.
          </p>
        </section>

        <section>
          <h2>Modifications</h2>
          <p>
            We may modify these Terms of Service from time to time. Material changes will be 
            communicated to users via email or platform notification. Continued use of the platform 
            after modifications constitutes acceptance of the updated terms.
          </p>
        </section>

        <section>
          <h2>Contact Information</h2>
          <p>
            For questions about these Terms of Service, please contact us at:
          </p>
          <p>legal@realworldclaw.com</p>
          <p className={styles.updated}>Last updated: February 2025</p>
        </section>
      </article>
    </main>
  );
}
