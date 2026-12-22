//! Bookkeeping between the pilot and the core: what was read back and how old it is, which action
//! runs on which port, and which request a reply belongs to.

use crate::state::Feedback;

/// A reading older than this no longer counts as the current position (5 missed polls at 20 Hz).
pub const FRESH_S: f64 = 0.25;
/// Largest joint error that still counts as "there"; `h-core` uses the same value.
pub const ARRIVE_TOL_DEG: f64 = 5.0;

/// Age of the last reading of one module.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct Freshness {
    age_s: Option<f64>,
    /// Bus ids (as bits) of servos that the core reported as not answering.
    lost: u32,
}

impl Freshness {
    pub fn read_now(&mut self) {
        self.age_s = Some(0.0);
    }

    pub fn tick(&mut self, dt_s: f64) {
        if let Some(age) = &mut self.age_s {
            *age += dt_s;
        }
    }

    /// There is no reading yet. What the core said about the servos still holds.
    pub fn forget(&mut self) {
        self.age_s = None;
    }

    /// What was read so far no longer holds; only a new reading does.
    pub fn expire(&mut self) {
        if let Some(age) = &mut self.age_s {
            *age = f64::INFINITY;
        }
    }

    /// The core has read every servo of the module, for the first time or again.
    pub fn all_back(&mut self) {
        self.lost = 0;
    }

    pub fn set_lost(&mut self, servo_id: u32, lost: bool) {
        let bit = 1u32.checked_shl(servo_id).unwrap_or(0);
        if lost {
            self.lost |= bit;
        } else {
            self.lost &= !bit;
        }
    }

    pub fn feedback(&self) -> Feedback {
        match self.age_s {
            None => Feedback::Unknown,
            Some(age) if age > FRESH_S || self.lost != 0 => Feedback::Stale,
            Some(_) => Feedback::Fresh,
        }
    }
}

/// How far the move to the current target has come.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
enum Arrival {
    /// The core has not reported the move as done.
    #[default]
    Open,
    /// Reported as done; no reading has been taken since.
    Reported,
    /// A reading taken after the report is in.
    Checked,
}

/// Readings and target of one group of joints (an arm has 5, the neck 2).
#[derive(Debug, Clone)]
pub(crate) struct JointTrack<const N: usize> {
    pub q: [f64; N],
    pub dq: Option<[f64; N]>,
    pub target: Option<[f64; N]>,
    pub speed: f64,
    arrival: Arrival,
}

impl<const N: usize> Default for JointTrack<N> {
    fn default() -> Self {
        Self {
            q: [0.0; N],
            dq: None,
            target: None,
            speed: 0.0,
            arrival: Arrival::Open,
        }
    }
}

impl<const N: usize> JointTrack<N> {
    pub fn on_reading(&mut self, q: [f64; N], dq: Option<[f64; N]>) {
        self.q = q;
        self.dq = dq;
        if self.arrival == Arrival::Reported {
            self.arrival = Arrival::Checked;
        }
    }

    pub fn start(&mut self, target: [f64; N], speed: f64) {
        self.target = Some(target);
        self.speed = speed;
        self.arrival = Arrival::Open;
    }

    /// The core reported the move as done. That alone is not "reached".
    pub fn reported_done(&mut self) {
        self.arrival = Arrival::Reported;
    }

    pub fn clear_target(&mut self) {
        self.target = None;
        self.arrival = Arrival::Open;
    }

    /// From the command until a reading taken after the reported end is in.
    pub fn in_motion(&self) -> bool {
        self.target.is_some() && self.arrival != Arrival::Checked
    }

    /// Reported as done by the core and confirmed by a later reading near the target.
    pub fn reached(&self) -> bool {
        self.arrival == Arrival::Checked
            && self
                .target
                .is_some_and(|t| (0..N).all(|k| (t[k] - self.q[k]).abs() <= ARRIVE_TOL_DEG))
    }

    pub fn is_same_target(&self, target: [f64; N], speed: f64) -> bool {
        self.target
            .is_some_and(|t| (0..N).all(|k| (t[k] - target[k]).abs() < 0.05))
            && (self.speed - speed).abs() < 0.5
    }
}

/// An action that the core is running for us.
#[derive(Debug, Clone)]
pub(crate) struct Call {
    pub id: String,
    pub action: &'static str,
    pub age_s: f64,
    pub acked: bool,
}

/// A resume request on its way through the core.
#[derive(Debug, Clone, Copy)]
pub(crate) struct ResumeWait {
    /// Request whose reply comes next: first the `PORT_CTRL`, then the `LIST_PORTS` that checks it.
    pub seq: u16,
    pub age_s: f64,
    /// The core has carried the request out; only the check of its safe-stop state is left.
    pub carried_out: bool,
}

/// What a request was, so that an `ERROR` reply can be matched to it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) enum Sent {
    #[default]
    Other,
    Hello,
    Read,
    Invoke(u8),
}

const SENT_LOG: usize = 1024;

/// The kind of the last requests by sequence number: more than 2 s of traffic, twice as long as the
/// core may take to acknowledge an action.
pub(crate) struct SentLog([(u16, Sent); SENT_LOG]);

impl Default for SentLog {
    fn default() -> Self {
        Self([(0, Sent::Other); SENT_LOG])
    }
}

impl SentLog {
    pub fn note(&mut self, seq: u16, what: Sent) {
        self.0[usize::from(seq) % SENT_LOG] = (seq, what);
    }

    pub fn what(&self, seq: u16) -> Sent {
        let (s, what) = self.0[usize::from(seq) % SENT_LOG];
        if s == seq {
            what
        } else {
            Sent::Other
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reading_ages_and_lost_servo_make_it_stale() {
        let mut f = Freshness::default();
        assert_eq!(f.feedback(), Feedback::Unknown);
        f.tick(1.0);
        assert_eq!(f.feedback(), Feedback::Unknown);
        f.read_now();
        assert_eq!(f.feedback(), Feedback::Fresh);
        f.tick(FRESH_S + 0.01);
        assert_eq!(f.feedback(), Feedback::Stale);

        // Two servos stop answering, one comes back: still not a complete reading.
        f.read_now();
        f.set_lost(3, true);
        f.set_lost(5, true);
        f.set_lost(3, false);
        assert_eq!(f.feedback(), Feedback::Stale);
        f.set_lost(5, false);
        assert_eq!(f.feedback(), Feedback::Fresh);

        f.expire();
        assert_eq!(f.feedback(), Feedback::Stale);
        f.read_now();
        assert_eq!(f.feedback(), Feedback::Fresh);

        f.set_lost(3, true);
        f.forget();
        assert_eq!(f.feedback(), Feedback::Unknown);
        f.read_now();
        assert_eq!(f.feedback(), Feedback::Stale, "servo 3 is still lost");
        f.all_back();
        assert_eq!(f.feedback(), Feedback::Fresh);
    }

    #[test]
    fn reached_needs_the_report_and_a_later_reading_near_the_target() {
        let mut t = JointTrack::<2>::default();
        assert!(!t.reached());
        t.start([20.0, 5.0], 45.0);
        t.on_reading([20.0, 5.0], None);
        assert!(!t.reached(), "a reading alone is not enough");
        t.reported_done();
        assert!(!t.reached() && t.in_motion(), "nor is the report alone");
        t.on_reading([10.0, 5.0], None);
        assert!(!t.reached() && !t.in_motion(), "10 deg off is not there");
        t.on_reading([19.0, 5.5], None);
        assert!(t.reached());
        t.start([0.0, 0.0], 45.0);
        assert!(!t.reached());
    }

    #[test]
    fn sent_log_only_knows_the_exact_request() {
        let mut log = SentLog::default();
        log.note(7, Sent::Invoke(1));
        assert_eq!(log.what(7), Sent::Invoke(1));
        let later = 7 + SENT_LOG as u16; // has the same place in the log
        assert_eq!(log.what(later), Sent::Other);
        log.note(later, Sent::Read);
        assert_eq!(log.what(7), Sent::Other);
    }
}
