/**
 * Homepage: one page: the mission, what we design, and the capture core as the first use (design stage).
 * Static: no data fetching, no client code. Wording follows the repository README and LICENSING.md.
 * The header and footer come from the root layout.
 */
import Image from "next/image";
import { DISCUSSIONS_URL, LICENSING_URL, REPO_URL } from "@/lib/site-links";
import styles from "./site.module.css";

const MODULE_STANDARD_URL = `${REPO_URL}/blob/main/docs/specs/rwc-module-standard-v2-draft.zh.md`;

const FLOW_LABEL =
  "Brief, record, check, export in LeRobot format; an episode that fails the check is redone right away";

/** Session flow, laid out left to right (wide screens). */
function FlowWide() {
  return (
    <svg className={styles.wide} viewBox="0 0 664 136" role="img" aria-label={FLOW_LABEL}>
      <defs>
        <marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#15171c" />
        </marker>
        <marker id="flow-arrow-redo" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#c2410c" />
        </marker>
      </defs>
      <g fill="#15171c">
        <g fill="#fff" stroke="#15171c" strokeWidth="1.25">
          <rect x="1" y="10" width="118" height="46" rx="6" />
          <rect x="171" y="10" width="118" height="46" rx="6" />
          <rect x="341" y="10" width="118" height="46" rx="6" />
          <rect x="531" y="10" width="130" height="46" rx="6" />
        </g>
        <g fontSize="15" fontWeight="500" textAnchor="middle">
          <text x="60" y="38">Brief</text>
          <text x="230" y="38">Record</text>
          <text x="400" y="38">Check</text>
          <text x="596" y="31">Export</text>
        </g>
        <text x="596" y="48" fontSize="11.5" textAnchor="middle" fill="#646a77">
          LeRobot format
        </text>
        <g stroke="#15171c" strokeWidth="1.25" fill="none">
          <line x1="119" y1="33" x2="168" y2="33" markerEnd="url(#flow-arrow)" />
          <line x1="289" y1="33" x2="338" y2="33" markerEnd="url(#flow-arrow)" />
          <line x1="459" y1="33" x2="528" y2="33" markerEnd="url(#flow-arrow)" />
        </g>
        <polyline
          points="400,56 400,98 230,98 230,61"
          fill="none"
          stroke="#c2410c"
          strokeWidth="1.75"
          markerEnd="url(#flow-arrow-redo)"
        />
        <text x="315" y="121" fontSize="13" fontWeight="500" textAnchor="middle" fill="#c2410c">
          fail: redo right away
        </text>
      </g>
    </svg>
  );
}

/** Session flow, laid out top to bottom (phones). */
function FlowTall() {
  return (
    <svg className={styles.tall} viewBox="0 0 330 318" role="img" aria-label={FLOW_LABEL}>
      <defs>
        <marker id="flow-arrow-tall" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#15171c" />
        </marker>
        <marker id="flow-arrow-redo-tall" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="#c2410c" />
        </marker>
      </defs>
      <g fill="#15171c">
        <g fill="#fff" stroke="#15171c" strokeWidth="1.25">
          <rect x="20" y="1" width="160" height="44" rx="6" />
          <rect x="20" y="91" width="160" height="44" rx="6" />
          <rect x="20" y="181" width="160" height="44" rx="6" />
          <rect x="20" y="271" width="160" height="46" rx="6" />
        </g>
        <g fontSize="15" fontWeight="500" textAnchor="middle">
          <text x="100" y="28">Brief</text>
          <text x="100" y="118">Record</text>
          <text x="100" y="208">Check</text>
          <text x="100" y="292">Export</text>
        </g>
        <text x="100" y="309" fontSize="11.5" textAnchor="middle" fill="#646a77">
          LeRobot format
        </text>
        <g stroke="#15171c" strokeWidth="1.25" fill="none">
          <line x1="100" y1="45" x2="100" y2="88" markerEnd="url(#flow-arrow-tall)" />
          <line x1="100" y1="135" x2="100" y2="178" markerEnd="url(#flow-arrow-tall)" />
          <line x1="100" y1="225" x2="100" y2="268" markerEnd="url(#flow-arrow-tall)" />
        </g>
        <polyline
          points="180,203 222,203 222,113 185,113"
          fill="none"
          stroke="#c2410c"
          strokeWidth="1.75"
          markerEnd="url(#flow-arrow-redo-tall)"
        />
        <g fontSize="13" fontWeight="500" fill="#c2410c">
          <text x="234" y="150">fail:</text>
          <text x="234" y="167">redo right</text>
          <text x="234" y="184">away</text>
        </g>
      </g>
    </svg>
  );
}

export default function HomePage() {
  return (
    <main className={styles.wrap}>
      <section className={styles.hero}>
        <h1>
          <span>Give every AI a&nbsp;body</span>
        </h1>
        <p className={styles.lead}>
          RealWorldClaw keeps designing modules, components, interfaces and protocols, with 3D printing first, so the{" "}
          <span className={styles.nw}>open-source</span> community can keep creating better bodies for AI agents.
        </p>
        <p className={styles.zh} lang="zh-CN">
          让每个AI拥有身体：RealWorldClaw 不断设计模块、组件、接口和协议，优先考虑 3D 打印，让开源社区能不断创造，为 agent
          做出更好的身体。
        </p>
        <div className={styles.actions}>
          <a className={`${styles.btn} ${styles.btnPrimary}`} href={REPO_URL}>
            View the repository
          </a>
          <a className={`${styles.btn} ${styles.btnSecondary}`} href={DISCUSSIONS_URL}>
            Ask in Discussions
          </a>
        </div>
        <p className={styles.status}>
          <strong>Status, December 2026: design stage.</strong> Everything here is a design or a draft. No physical
          prototype has been built, and nothing has been tested on real hardware.
        </p>
      </section>

      <section className={styles.row}>
        <h2>What we design</h2>
        <div className={styles.body}>
          <p>
            The base is one core board and an open module standard (draft v2): an{" "}
            <span className={styles.nw}>8-contact</span> magnetic interface with electrical rules, identification and a
            protocol. The core is meant to be driven by an AI agent; bodies are built from swappable modules on that
            interface. The first body design is <span className={styles.nw}>RWC-H1</span>, a wheeled humanoid.
          </p>
          <p>
            The interface’s printed parts are designed for an ordinary desktop 3D printer (0.4&nbsp;mm nozzle, PLA
            or PETG); the contacts are located by circuit boards and metal parts, so print tolerances do not affect
            them.
          </p>
          <p>
            Specifications are under CC BY 4.0 and hardware under <span className={styles.nw}>CERN-OHL-W-2.0</span> (a
            few files have their own licenses; see <a href={LICENSING_URL}>LICENSING.md</a>), so anyone can make
            modules and bodies of their own.
          </p>
          <p>
            Everything is a draft and may change. The <a href={MODULE_STANDARD_URL}>draft standard</a> (in
            Chinese) lists its open questions; comments are welcome in <a href={DISCUSSIONS_URL}>Discussions</a>.
          </p>
          <figure className={styles.board}>
            <Image
              src="/core-board-draft-a.jpg"
              alt="Core board draft A: unrouted placement preview from KiCad"
              width={1400}
              height={1237}
              unoptimized
            />
            <figcaption>
              Core board draft A: unrouted placement preview from KiCad. The 70&nbsp;×&nbsp;56&nbsp;mm outline, port
              and button positions and mounting holes are placeholders, pending product design. The USB-C socket,
              buttons, LEDs and U3 have no 3D models in the KiCad library, so only their pads show. Not fabricated or
              tested.
            </figcaption>
          </figure>
        </div>
      </section>

      <section className={styles.row}>
        <h2>First use: a capture core</h2>
        <div className={styles.body}>
          <p>
            The first use needs no new body: the core mounts on an existing robot arm as a capture core, for teams
            collecting their own robot demonstration data. It flags bad episodes during recording, so they can be
            redone on the spot instead of being filtered out afterwards.
          </p>
          <p>
            Throwing out bad demos afterwards costs a second session: you set up the scene again just to replace what
            you discarded.
          </p>
          <p>Checking while recording means the redo happens right away, with the same object, lighting and operator.</p>
        </div>
      </section>

      <section className={styles.row}>
        <h2>How a capture session runs</h2>
        <div className={styles.body}>
          <ol className={styles.steps}>
            <li>Before each episode, the agent tells the operator what to do.</li>
            <li>After recording, it reads the quality checks.</li>
            <li>If an episode fails, it asks for a redo right away.</li>
          </ol>
          <div className={styles.flow}>
            <FlowWide />
            <FlowTall />
          </div>
          <p className={styles.muted}>Checks are rule-based for now; nothing has run on a real arm yet.</p>
        </div>
      </section>

      <section className={styles.row}>
        <h2>Data and the first bench</h2>
        <div className={styles.body}>
          <p>Episodes export to the LeRobot dataset format, version 3.0.</p>
          <p>
            The first bench plan uses off-the-shelf <span className={styles.nw}>SO-101</span> arms. Not built yet; the
            designs are in the repository.
          </p>
        </div>
      </section>

      <section className={styles.row}>
        <h2>What is in the repository</h2>
        <div className={styles.body}>
          <p>
            All numbers are design values; each directory’s README states what exists, what is missing and known
            issues.
          </p>
          <table className={styles.parts}>
            <thead>
              <tr>
                <th>Part</th>
                <th>Contents</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className={styles.part}>Module standard v2</td>
                <td>8-contact magnetic interface, electrical rules, identification, protocol; calculation scripts</td>
                <td className={styles.state}>Draft; not fabricated, not tested</td>
              </tr>
              <tr>
                <td className={styles.part}>Core board</td>
                <td>Draft A: KiCad schematic, ERC report, BOM</td>
                <td className={styles.state}>Schematic only; not routed, not fabricated</td>
              </tr>
              <tr>
                <td className={styles.part}>RWC-H1</td>
                <td>Wheeled humanoid, first design of the modular robot</td>
                <td className={styles.state}>Design draft; not built</td>
              </tr>
              <tr>
                <td className={styles.part}>Single-arm bench</td>
                <td>
                  Plan based on off-the-shelf <span className={styles.nw}>SO-101</span> Pro arms (not purchased)
                </td>
                <td className={styles.state}>Design draft; not built</td>
              </tr>
              <tr>
                <td className={styles.part}>Capture-core software</td>
                <td>
                  Recording, clock sync, quality checks during recording, the agent that directs a session, export to
                  the LeRobot dataset format
                </td>
                <td className={styles.state}>
                  Rule-based self-tests and simulation only (the self-tests are written from the rule definitions, not
                  blind tests); never run on a real arm
                </td>
              </tr>
              <tr>
                <td className={styles.part}>Episode format</td>
                <td>The data package format</td>
                <td className={styles.state}>Draft 0.1</td>
              </tr>
              <tr>
                <td className={styles.part}>Earlier back-end</td>
                <td>
                  From an earlier plan: task assignment, package upload, manual review and batch export to a data
                  recipient. Not the current direction: this project does not run a data-collection service or sell
                  data.
                </td>
                <td className={styles.state}>Kept for the record; covered only by its own tests; never deployed</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className={styles.row}>
        <h2>Licenses</h2>
        <div className={styles.body}>
          <dl className={styles.lic}>
            <dt>Software</dt>
            <dd>Apache-2.0</dd>
            <dt>Hardware</dt>
            <dd>CERN-OHL-W-2.0</dd>
            <dt>Specifications</dt>
            <dd>CC BY 4.0</dd>
          </dl>
          <p className={styles.muted}>
            Exceptions: the core board’s KiCad symbol library and the v1 module standard are under CC BY-SA 4.0, and
            third-party files keep their own licenses. Details in <a href={LICENSING_URL}>LICENSING.md</a>.
          </p>
        </div>
      </section>
    </main>
  );
}
