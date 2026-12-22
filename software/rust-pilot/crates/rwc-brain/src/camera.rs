//! Pure-Rust JPEG camera pipeline (`SimCameraSource` + optional `FfmpegCameraSource`).
//!
//! - [`SimCameraSource`] renders a live `320×240` RGB24 view of the `TabletopScene` (table,
//!   `bin_a`, colored cubes `R`/`T`/`A`, arm links, and gripper crosshair) and encodes a
//!   standards-compliant JPEG (`FF D8 .. FF D9`) via pure-Rust `jpeg-encoder` with zero
//!   physical hardware or unsafe code.
//! - [`FfmpegCameraSource`] is opt-in (`--camera <spec>`, e.g. `avfoundation:0` or
//!   `v4l2:/dev/video0`) and parses MJPEG `FF D8 .. FF D9` frame boundaries from `ffmpeg`
//!   stdout with graceful errors when `ffmpeg` is unavailable.

use std::fmt;
use std::io::{self, Read};
use std::process::{Child, ChildStdout, Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

use jpeg_encoder::{ColorType, Encoder};
use rwc_core::{RobotSnapshot, SafetyStateName};

use crate::backend::FrameInput;

pub const SIM_CAM_WIDTH: usize = 320;
pub const SIM_CAM_HEIGHT: usize = 240;
pub const DEFAULT_JPEG_QUALITY: u8 = 80;
pub const MAX_MJPEG_FRAME_BYTES: usize = 4 * 1024 * 1024;

#[derive(Debug, Clone)]
pub struct CameraFrame {
    pub width: usize,
    pub height: usize,
    /// Raw RGB24 pixels (`width * height * 3`), or empty if source provides JPEG-only frames.
    pub rgb24: Vec<u8>,
    /// Valid JPEG byte stream (`FF D8 .. FF D9`).
    pub jpeg: Vec<u8>,
    pub seq: u64,
    pub timestamp_ms: u64,
}

impl CameraFrame {
    /// Convert into a [`FrameInput`] ready for `FrameDiffGate` and all `BrainBackend` adapters.
    pub fn to_frame_input(&self) -> FrameInput {
        FrameInput {
            width: self.width,
            height: self.height,
            channels: if self.rgb24.is_empty() { 0 } else { 3 },
            mime_type: "image/jpeg".to_owned(),
            raw_pixels: self.rgb24.clone(),
            encoded_bytes: self.jpeg.clone(),
        }
    }
}

#[derive(Debug)]
pub enum CameraError {
    Io(io::Error),
    Encode(String),
    ProcessUnavailable(String),
    InvalidSpec(String),
    StreamEnded,
}

impl fmt::Display for CameraError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "camera I/O error: {e}"),
            Self::Encode(s) => write!(f, "JPEG encode error: {s}"),
            Self::ProcessUnavailable(s) => write!(f, "camera backend unavailable: {s}"),
            Self::InvalidSpec(s) => write!(f, "invalid camera spec: {s}"),
            Self::StreamEnded => f.write_str("camera MJPEG stream ended"),
        }
    }
}

impl std::error::Error for CameraError {}

impl From<io::Error> for CameraError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

/// Pluggable camera frame source (`SimCameraSource` or opt-in `FfmpegCameraSource`).
pub trait FrameSource: Send {
    fn name(&self) -> &str;
    fn capture(&mut self, snap: &RobotSnapshot) -> Result<CameraFrame, CameraError>;
}

/// Return `true` when `bytes` begins with JPEG SOI (`FF D8`) and ends with EOI (`FF D9`).
pub fn is_valid_jpeg(bytes: &[u8]) -> bool {
    bytes.len() >= 4
        && bytes[0] == 0xFF
        && bytes[1] == 0xD8
        && bytes[bytes.len() - 2] == 0xFF
        && bytes[bytes.len() - 1] == 0xD9
}

/// Encode an RGB24 buffer into a standards-compliant JPEG byte vector (pure Rust).
pub fn encode_rgb24_jpeg(
    rgb24: &[u8],
    width: u16,
    height: u16,
    quality: u8,
) -> Result<Vec<u8>, CameraError> {
    let expected = usize::from(width) * usize::from(height) * 3;
    if rgb24.len() != expected {
        return Err(CameraError::Encode(format!(
            "RGB24 length mismatch: got {}, expected {expected}",
            rgb24.len()
        )));
    }
    let mut out = Vec::with_capacity(expected / 10 + 1024);
    let encoder = Encoder::new(&mut out, quality.clamp(10, 100));
    encoder
        .encode(rgb24, width, height, ColorType::Rgb)
        .map_err(|e| CameraError::Encode(e.to_string()))?;
    Ok(out)
}

/// Synthetic `320×240` RGB24 + JPEG tabletop camera renderer (host simulation only).
pub struct SimCameraSource {
    pub width: usize,
    pub height: usize,
    pub quality: u8,
    seq: u64,
}

impl Default for SimCameraSource {
    fn default() -> Self {
        Self::new()
    }
}

impl SimCameraSource {
    pub fn new() -> Self {
        Self {
            width: SIM_CAM_WIDTH,
            height: SIM_CAM_HEIGHT,
            quality: DEFAULT_JPEG_QUALITY,
            seq: 0,
        }
    }

    pub fn with_quality(mut self, quality: u8) -> Self {
        self.quality = quality.clamp(10, 100);
        self
    }

    /// Render the tabletop scene (`table`, `bin_a`, cubes `R`/`T`/`A`, arm links & gripper crosshair)
    /// into a `320×240` RGB24 buffer.
    pub fn render_rgb24(&self, snap: &RobotSnapshot) -> Vec<u8> {
        let w = self.width;
        let h = self.height;
        let mut c = Canvas::new(w, h, [0x14, 0x15, 0x18]);

        // Map robot tabletop workspace X in [-340..400], Y in [180..450] with subtle perspective cue.
        // Center view on the active right-front tabletop where cubes & bin_a sit.
        let x_min = -340.0_f64;
        let x_max = 400.0_f64;
        let y_min = 175.0_f64;
        let y_max = 445.0_f64;
        let margin_top = 14.0_f64;
        let margin_bot = 10.0_f64;
        let margin_x = 12.0_f64;
        let sx = (w as f64 - 2.0 * margin_x) / (x_max - x_min);
        let sy = (h as f64 - margin_top - margin_bot) / (y_max - y_min);
        let scale = sx.min(sy);
        let ox = 0.5 * w as f64 - 0.5 * (x_min + x_max) * scale;
        let oy = margin_top + (y_max * scale);

        let proj = |x_mm: f64, y_mm: f64, z_mm: f64, table_z: f64| -> (i32, i32) {
            // Subtle angled overhead elevation lift along -Y pixels so height reads clearly.
            let dz = (z_mm - table_z).max(0.0);
            let px = ox + x_mm * scale;
            let py = oy - y_mm * scale - dz * scale * 0.22;
            (px.round() as i32, py.round() as i32)
        };

        let tbl = snap.scene.table;
        let (tx0, ty0) = proj(tbl.x_min_mm, tbl.y_max_mm, tbl.z_mm, tbl.z_mm);
        let (tx1, ty1) = proj(tbl.x_max_mm, tbl.y_min_mm, tbl.z_mm, tbl.z_mm);
        c.fill_rect(tx0, ty0, tx1, ty1, [0x22, 0x26, 0x2F]);
        c.stroke_rect(tx0, ty0, tx1, ty1, [0x45, 0x4C, 0x5A]);

        // Subtle 50 mm calibration grid on tabletop.
        let mut gx = -300.0_f64;
        while gx <= 350.0 {
            let (px, _) = proj(gx, tbl.y_max_mm, tbl.z_mm, tbl.z_mm);
            c.draw_line(px, ty0 + 1, px, ty1 - 1, [0x2A, 0x2F, 0x3A]);
            gx += 50.0;
        }
        let mut gy = 250.0_f64;
        while gy <= 400.0 {
            let (_, py) = proj(tbl.x_min_mm, gy, tbl.z_mm, tbl.z_mm);
            c.draw_line(tx0 + 1, py, tx1 - 1, py, [0x2A, 0x2F, 0x3A]);
            gy += 50.0;
        }

        // Target drop bin (`bin_a`).
        let bin = &snap.scene.bin;
        let (bx0, by0) = proj(bin.x_min_mm, bin.y_max_mm, tbl.z_mm, tbl.z_mm);
        let (bx1, by1) = proj(bin.x_max_mm, bin.y_min_mm, tbl.z_mm, tbl.z_mm);
        let bin_border = if snap.scene.task_complete {
            [0x26, 0xC6, 0xBA]
        } else {
            [0xE5, 0xA9, 0x3C]
        };
        c.fill_rect(bx0, by0, bx1, by1, [0x17, 0x24, 0x2A]);
        c.stroke_rect(bx0, by0, bx1, by1, bin_border);
        c.stroke_rect(bx0 + 1, by0 + 1, bx1 - 1, by1 - 1, bin_border);
        c.draw_glyph_str(bx0 + 4, by0.saturating_sub(9), "BINA", bin_border);

        // Colored cubes (`R`, `T`, `A`) with shadow when lifted, held ring, and in-bin marker.
        for blk in &snap.scene.blocks {
            let half_px = ((blk.size_mm * 0.5 * scale).round() as i32).max(6);
            let rest_z = tbl.z_mm + blk.size_mm * 0.5;
            if blk.pos_mm[2] > rest_z + 3.0 {
                let (sx0, sy0) = proj(blk.pos_mm[0], blk.pos_mm[1], tbl.z_mm, tbl.z_mm);
                c.fill_rect(
                    sx0 - half_px + 2,
                    sy0 - half_px + 2,
                    sx0 + half_px - 2,
                    sy0 + half_px - 2,
                    [0x12, 0x14, 0x18],
                );
            }
            let (cx, cy) = proj(blk.pos_mm[0], blk.pos_mm[1], blk.pos_mm[2], tbl.z_mm);
            let col = blk.color.rgb();
            c.fill_rect(cx - half_px, cy - half_px, cx + half_px, cy + half_px, col);
            c.stroke_rect(
                cx - half_px,
                cy - half_px,
                cx + half_px,
                cy + half_px,
                [0x14, 0x15, 0x18],
            );
            if blk.held_by.is_some() {
                c.stroke_rect(
                    cx - half_px - 2,
                    cy - half_px - 2,
                    cx + half_px + 2,
                    cy + half_px + 2,
                    [0xF5, 0xF4, 0xEF],
                );
            }
            if snap.scene.locked_block.as_deref() == Some(blk.id.as_str()) {
                c.stroke_rect(
                    cx - half_px - 3,
                    cy - half_px - 3,
                    cx + half_px + 3,
                    cy + half_px + 3,
                    [0xE5, 0xA9, 0x3C],
                );
            }
            if blk.in_bin {
                c.fill_rect(
                    cx + half_px - 3,
                    cy - half_px,
                    cx + half_px,
                    cy - half_px + 3,
                    [0x26, 0xC6, 0xBA],
                );
            }
            c.draw_glyph_str(cx - 2, cy - 3, &blk.label, [0x14, 0x15, 0x18]);
        }

        // Left & right arm links + gripper crosshairs.
        for (arm, grip, col) in [
            (&snap.left_arm, &snap.left_gripper, [0x5E, 0xB1, 0xFF]),
            (&snap.right_arm, &snap.right_gripper, [0x26, 0xC6, 0xBA]),
        ] {
            // An arm without a current reading is not drawn: where it is, is not known.
            let (Some([wx, wy, wz]), Some([tx, ty, tz])) = (arm.wrist_mm, arm.tcp_mm) else {
                continue;
            };
            let (wx, wy) = proj(wx, wy, wz, tbl.z_mm);
            let (tx, ty) = proj(tx, ty, tz, tbl.z_mm);
            c.draw_line(wx, wy, tx, ty, col);
            c.draw_line(wx + 1, wy, tx + 1, ty, col);

            let jaw_col = if grip.force_n > grip.force_cap_n * 0.85 {
                [0xE0, 0x52, 0x52]
            } else if grip.force_n > 1.0 {
                [0xE5, 0xA9, 0x3C]
            } else {
                col
            };
            let jaw_half = ((grip.width_mm * 0.5 * scale).round() as i32).clamp(3, 14);
            // Crosshair + parallel gripper jaws.
            c.draw_line(tx - 6, ty, tx + 6, ty, jaw_col);
            c.draw_line(tx, ty - 6, tx, ty + 6, jaw_col);
            c.draw_line(tx - jaw_half, ty - 4, tx - jaw_half, ty + 4, jaw_col);
            c.draw_line(tx + jaw_half, ty - 4, tx + jaw_half, ty + 4, jaw_col);
        }

        // Top HUD state stripe (2 px high).
        let state_col = match snap.safety_state {
            SafetyStateName::Armed => [0x26, 0xC6, 0xBA],
            SafetyStateName::Disarmed => [0xE5, 0xA9, 0x3C],
            SafetyStateName::EStopped | SafetyStateName::Fault => [0xE0, 0x52, 0x52],
        };
        c.fill_rect(0, 0, w as i32 - 1, 2, state_col);

        c.buf
    }
}

impl FrameSource for SimCameraSource {
    fn name(&self) -> &str {
        "sim-camera"
    }

    fn capture(&mut self, snap: &RobotSnapshot) -> Result<CameraFrame, CameraError> {
        let rgb24 = self.render_rgb24(snap);
        let jpeg = encode_rgb24_jpeg(&rgb24, self.width as u16, self.height as u16, self.quality)?;
        self.seq = self.seq.saturating_add(1);
        Ok(CameraFrame {
            width: self.width,
            height: self.height,
            rgb24,
            jpeg,
            seq: self.seq,
            timestamp_ms: snap.t_us / 1000,
        })
    }
}

/// Parsed opt-in `ffmpeg` camera input specifier (`avfoundation:0`, `v4l2:/dev/video0`, etc.).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CameraSpec {
    AvFoundation(String),
    V4l2(String),
    Dshow(String),
    File(String),
}

impl CameraSpec {
    pub fn parse(raw: &str) -> Result<Self, CameraError> {
        let trimmed = raw.trim();
        if trimmed.is_empty()
            || trimmed
                .bytes()
                .any(|b| b < 0x20 || b == 0x7F || b == b'\r' || b == b'\n' || b == b'\0')
        {
            return Err(CameraError::InvalidSpec(
                "camera spec must be non-empty ASCII without control characters".to_owned(),
            ));
        }
        let Some((scheme, device)) = trimmed.split_once(':') else {
            return Err(CameraError::InvalidSpec(format!(
                "expected '<backend>:<device>' (e.g. avfoundation:0 or v4l2:/dev/video0), got '{trimmed}'"
            )));
        };
        if device.is_empty() || device.starts_with('-') {
            return Err(CameraError::InvalidSpec(format!(
                "invalid camera device '{device}'"
            )));
        }
        match scheme.to_ascii_lowercase().as_str() {
            "avfoundation" => Ok(Self::AvFoundation(device.to_owned())),
            "v4l2" => Ok(Self::V4l2(device.to_owned())),
            "dshow" => Ok(Self::Dshow(device.to_owned())),
            "file" => Ok(Self::File(device.to_owned())),
            other => Err(CameraError::InvalidSpec(format!(
                "unsupported camera backend '{other}' (supported: avfoundation, v4l2, dshow, file)"
            ))),
        }
    }

    pub fn ffmpeg_args(&self, width: usize, height: usize, fps: u32) -> Vec<String> {
        let size = format!("{width}x{height}");
        let fps_s = fps.clamp(1, 60).to_string();
        let mut args = vec![
            "-hide_banner".to_owned(),
            "-loglevel".to_owned(),
            "error".to_owned(),
        ];
        match self {
            Self::AvFoundation(dev) => {
                args.extend([
                    "-f".to_owned(),
                    "avfoundation".to_owned(),
                    "-framerate".to_owned(),
                    fps_s,
                    "-video_size".to_owned(),
                    size,
                    "-i".to_owned(),
                    dev.clone(),
                ]);
            }
            Self::V4l2(dev) => {
                args.extend([
                    "-f".to_owned(),
                    "v4l2".to_owned(),
                    "-framerate".to_owned(),
                    fps_s,
                    "-video_size".to_owned(),
                    size,
                    "-i".to_owned(),
                    dev.clone(),
                ]);
            }
            Self::Dshow(dev) => {
                args.extend([
                    "-f".to_owned(),
                    "dshow".to_owned(),
                    "-framerate".to_owned(),
                    fps_s,
                    "-video_size".to_owned(),
                    size,
                    "-i".to_owned(),
                    dev.clone(),
                ]);
            }
            Self::File(path) => {
                args.extend(["-re".to_owned(), "-i".to_owned(), path.clone()]);
            }
        }
        args.extend([
            "-f".to_owned(),
            "mjpeg".to_owned(),
            "-q:v".to_owned(),
            "6".to_owned(),
            "pipe:1".to_owned(),
        ]);
        args
    }
}

/// Streaming pure-Rust MJPEG (`FF D8 .. FF D9`) frame extractor with bounded frame memory.
#[derive(Debug, Clone)]
pub struct MjpegFrameParser {
    max_frame_bytes: usize,
    in_frame: bool,
    prev_ff: bool,
    buf: Vec<u8>,
    pub dropped_oversized: u64,
}

impl Default for MjpegFrameParser {
    fn default() -> Self {
        Self::new(MAX_MJPEG_FRAME_BYTES)
    }
}

impl MjpegFrameParser {
    pub fn new(max_frame_bytes: usize) -> Self {
        Self {
            max_frame_bytes: max_frame_bytes.max(128),
            in_frame: false,
            prev_ff: false,
            buf: Vec::new(),
            dropped_oversized: 0,
        }
    }

    /// Feed arbitrary chunk bytes and push every complete `[FF D8 .. FF D9]` JPEG into `out`.
    pub fn push_bytes(&mut self, chunk: &[u8], out: &mut Vec<Vec<u8>>) {
        for &b in chunk {
            if !self.in_frame {
                if self.prev_ff && b == 0xD8 {
                    self.in_frame = true;
                    self.prev_ff = false;
                    self.buf.clear();
                    self.buf.push(0xFF);
                    self.buf.push(0xD8);
                } else {
                    self.prev_ff = b == 0xFF;
                }
            } else {
                if self.buf.len() >= self.max_frame_bytes {
                    self.in_frame = false;
                    self.prev_ff = false;
                    self.buf.clear();
                    self.dropped_oversized += 1;
                    continue;
                }
                self.buf.push(b);
                if self.prev_ff && b == 0xD9 {
                    out.push(std::mem::take(&mut self.buf));
                    self.in_frame = false;
                    self.prev_ff = false;
                } else {
                    self.prev_ff = b == 0xFF;
                }
            }
        }
    }
}

/// Opt-in `ffmpeg` MJPEG stdout pipe camera source (zero unsafe bindings).
pub struct FfmpegCameraSource {
    spec_label: String,
    width: usize,
    height: usize,
    child: Child,
    stdout: ChildStdout,
    parser: MjpegFrameParser,
    pending: std::collections::VecDeque<Vec<u8>>,
    seq: u64,
}

impl FfmpegCameraSource {
    pub fn spawn(spec_str: &str) -> Result<Self, CameraError> {
        Self::spawn_with_program("ffmpeg", spec_str, SIM_CAM_WIDTH, SIM_CAM_HEIGHT, 15)
    }

    pub fn spawn_with_program(
        program: &str,
        spec_str: &str,
        width: usize,
        height: usize,
        fps: u32,
    ) -> Result<Self, CameraError> {
        let spec = CameraSpec::parse(spec_str)?;
        let args = spec.ffmpeg_args(width, height, fps);
        let mut child = Command::new(program)
            .args(&args)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| {
                if e.kind() == io::ErrorKind::NotFound {
                    CameraError::ProcessUnavailable(format!(
                        "'{program}' not found on PATH; install ffmpeg or omit --camera to use SimCameraSource"
                    ))
                } else {
                    CameraError::Io(e)
                }
            })?;
        let stdout = child.stdout.take().ok_or_else(|| {
            CameraError::ProcessUnavailable("ffmpeg stdout unavailable".to_owned())
        })?;
        Ok(Self {
            spec_label: format!("ffmpeg:{spec_str}"),
            width,
            height,
            child,
            stdout,
            parser: MjpegFrameParser::default(),
            pending: std::collections::VecDeque::new(),
            seq: 0,
        })
    }
}

impl FrameSource for FfmpegCameraSource {
    fn name(&self) -> &str {
        &self.spec_label
    }

    fn capture(&mut self, _snap: &RobotSnapshot) -> Result<CameraFrame, CameraError> {
        let mut read_buf = [0u8; 8192];
        while self.pending.is_empty() {
            let n = self.stdout.read(&mut read_buf)?;
            if n == 0 {
                return Err(CameraError::StreamEnded);
            }
            let mut frames = Vec::new();
            self.parser.push_bytes(&read_buf[..n], &mut frames);
            self.pending.extend(frames);
        }
        let jpeg = self.pending.pop_front().ok_or(CameraError::StreamEnded)?;
        self.seq = self.seq.saturating_add(1);
        let timestamp_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_millis() as u64);
        Ok(CameraFrame {
            width: self.width,
            height: self.height,
            rgb24: Vec::new(),
            jpeg,
            seq: self.seq,
            timestamp_ms,
        })
    }
}

impl Drop for FfmpegCameraSource {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// Tiny pure-Rust RGB24 rasterizer for [`SimCameraSource`].
struct Canvas {
    w: usize,
    h: usize,
    buf: Vec<u8>,
}

impl Canvas {
    fn new(w: usize, h: usize, bg: [u8; 3]) -> Self {
        let mut buf = vec![0u8; w * h * 3];
        for px in buf.chunks_exact_mut(3) {
            px.copy_from_slice(&bg);
        }
        Self { w, h, buf }
    }

    #[inline]
    fn set_px(&mut self, x: i32, y: i32, col: [u8; 3]) {
        if x < 0 || y < 0 || x >= self.w as i32 || y >= self.h as i32 {
            return;
        }
        let off = (y as usize * self.w + x as usize) * 3;
        self.buf[off] = col[0];
        self.buf[off + 1] = col[1];
        self.buf[off + 2] = col[2];
    }

    fn fill_rect(&mut self, x0: i32, y0: i32, x1: i32, y1: i32, col: [u8; 3]) {
        let xa = x0.min(x1).max(0);
        let xb = x0.max(x1).min(self.w as i32 - 1);
        let ya = y0.min(y1).max(0);
        let yb = y0.max(y1).min(self.h as i32 - 1);
        for y in ya..=yb {
            for x in xa..=xb {
                self.set_px(x, y, col);
            }
        }
    }

    fn stroke_rect(&mut self, x0: i32, y0: i32, x1: i32, y1: i32, col: [u8; 3]) {
        let xa = x0.min(x1);
        let xb = x0.max(x1);
        let ya = y0.min(y1);
        let yb = y0.max(y1);
        for x in xa..=xb {
            self.set_px(x, ya, col);
            self.set_px(x, yb, col);
        }
        for y in ya..=yb {
            self.set_px(xa, y, col);
            self.set_px(xb, y, col);
        }
    }

    fn draw_line(&mut self, mut x0: i32, mut y0: i32, x1: i32, y1: i32, col: [u8; 3]) {
        let dx = (x1 - x0).abs();
        let sx = if x0 < x1 { 1 } else { -1 };
        let dy = -(y1 - y0).abs();
        let sy = if y0 < y1 { 1 } else { -1 };
        let mut err = dx + dy;
        loop {
            self.set_px(x0, y0, col);
            if x0 == x1 && y0 == y1 {
                break;
            }
            let e2 = 2 * err;
            if e2 >= dy {
                err += dy;
                x0 += sx;
            }
            if e2 <= dx {
                err += dx;
                y0 += sy;
            }
        }
    }

    fn draw_glyph_str(&mut self, x0: i32, y0: i32, s: &str, col: [u8; 3]) {
        for (idx, ch) in s.chars().enumerate() {
            let gx = x0 + (idx as i32) * 6;
            let bits = glyph_5x7(ch);
            for (row, &mask) in bits.iter().enumerate() {
                for bit in 0..5 {
                    if (mask & (1 << (4 - bit))) != 0 {
                        self.set_px(gx + bit, y0 + row as i32, col);
                    }
                }
            }
        }
    }
}

fn glyph_5x7(ch: char) -> [u8; 7] {
    match ch.to_ascii_uppercase() {
        'R' => [
            0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001,
        ],
        'T' => [
            0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100,
        ],
        'A' => [
            0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001,
        ],
        'B' => [
            0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110,
        ],
        'I' => [
            0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110,
        ],
        'N' => [
            0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001,
        ],
        _ => [0; 7],
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::gate::{FrameDiffConfig, FrameDiffGate, GateDecision};
    use rwc_core::{ControlCommand, Controller, SafetyLimits, Side, SimTransport};

    #[test]
    fn sim_camera_renders_valid_jpeg_and_drives_frame_diff_gate() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        let mut cam = SimCameraSource::new();
        let snap1 = ctrl.snapshot();
        let f1 = cam.capture(&snap1).unwrap();
        assert_eq!(f1.width, SIM_CAM_WIDTH);
        assert_eq!(f1.height, SIM_CAM_HEIGHT);
        assert_eq!(f1.rgb24.len(), SIM_CAM_WIDTH * SIM_CAM_HEIGHT * 3);
        assert!(is_valid_jpeg(&f1.jpeg), "JPEG missing SOI/EOI markers");
        assert!(f1.jpeg.len() > 500 && f1.jpeg.len() < 100_000);

        let mut gate = FrameDiffGate::new(FrameDiffConfig {
            mad_threshold: 0.2,
            min_interval_ms: 100,
            max_heartbeat_ms: 5000,
            ..FrameDiffConfig::default()
        });
        assert!(gate
            .evaluate(&f1.rgb24, f1.width, f1.height, 3, 0, false)
            .should_send());
        // Identical scene dropped by FrameDiffGate.
        let f2 = cam.capture(&snap1).unwrap();
        assert!(matches!(
            gate.evaluate(&f2.rgb24, f2.width, f2.height, 3, 300, false),
            GateDecision::Drop { .. }
        ));

        // Arm & move right arm onto tabletop -> scene changes and FrameDiffGate opens.
        ctrl.handle_command(ControlCommand::Arm);
        ctrl.handle_command(ControlCommand::MoveArmPose {
            side: Side::Right,
            pose: "ready".to_owned(),
            speed_deg_s: 60.0,
        });
        for _ in 0..200 {
            ctrl.step_once(0.005).unwrap();
        }
        let f3 = cam.capture(&ctrl.snapshot()).unwrap();
        assert!(is_valid_jpeg(&f3.jpeg));
        assert!(gate
            .evaluate(&f3.rgb24, f3.width, f3.height, 3, 1000, false)
            .should_send());
    }

    #[test]
    fn mjpeg_parser_extracts_frames_across_split_chunks_and_junk() {
        let mut parser = MjpegFrameParser::new(4096);
        let frame_a = vec![0xFF, 0xD8, 0xFF, 0xE0, 0x01, 0x02, 0x03, 0xFF, 0xD9];
        let frame_b = vec![0xFF, 0xD8, 0x11, 0x22, 0xFF, 0x00, 0x33, 0xFF, 0xD9];

        let mut stream = Vec::new();
        stream.extend_from_slice(&[0x00, 0x55, 0xFF, 0x10]); // leading junk
        stream.extend_from_slice(&frame_a);
        stream.extend_from_slice(&[0xAA, 0xBB]); // inter-frame junk
        stream.extend_from_slice(&frame_b);

        // Feed 1 byte at a time to stress split FF/D8 and FF/D9 markers.
        let mut extracted = Vec::new();
        for b in &stream {
            parser.push_bytes(&[*b], &mut extracted);
        }
        assert_eq!(extracted.len(), 2);
        assert_eq!(extracted[0], frame_a);
        assert_eq!(extracted[1], frame_b);
        assert!(is_valid_jpeg(&extracted[0]));
        assert!(is_valid_jpeg(&extracted[1]));

        // Oversized frame is cleanly dropped without OOM.
        let mut tiny_parser = MjpegFrameParser::new(128);
        let mut bad = vec![0xFF, 0xD8];
        bad.extend(std::iter::repeat(0x42).take(300));
        bad.extend_from_slice(&[0xFF, 0xD9]);
        let mut out = Vec::new();
        tiny_parser.push_bytes(&bad, &mut out);
        assert!(out.is_empty());
        assert_eq!(tiny_parser.dropped_oversized, 1);
    }

    #[test]
    fn ffmpeg_spec_validation_and_missing_binary_handled_gracefully() {
        assert_eq!(
            CameraSpec::parse("avfoundation:0").unwrap(),
            CameraSpec::AvFoundation("0".to_owned())
        );
        assert_eq!(
            CameraSpec::parse("v4l2:/dev/video0").unwrap(),
            CameraSpec::V4l2("/dev/video0".to_owned())
        );
        for bad in [
            "",
            "avfoundation:",
            "avfoundation:-evil",
            "unknown:0",
            "v4l2:/dev/video0\n-bad",
        ] {
            assert!(
                CameraSpec::parse(bad).is_err(),
                "expected error for {bad:?}"
            );
        }
        let err = FfmpegCameraSource::spawn_with_program(
            "rwc-nonexistent-ffmpeg-binary-check",
            "avfoundation:0",
            320,
            240,
            15,
        )
        .err()
        .expect("missing ffmpeg should error");
        assert!(matches!(err, CameraError::ProcessUnavailable(_)));
    }
}
