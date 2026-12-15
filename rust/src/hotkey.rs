//! Global Alt+Space hotkey via the global-hotkey crate.

use std::sync::atomic::{AtomicBool, Ordering};

use global_hotkey::hotkey::{Code, HotKey, Modifiers};
use global_hotkey::{GlobalHotKeyEvent, GlobalHotKeyManager, HotKeyState};

use eframe::egui;

static SHOW_REQUESTED: AtomicBool = AtomicBool::new(false);

pub struct Hotkeys {
    _manager: GlobalHotKeyManager,
}

impl Hotkeys {
    pub fn new() -> Option<Self> {
        let manager = GlobalHotKeyManager::new().ok()?;
        let hotkey = HotKey::new(Some(Modifiers::ALT), Code::Space);
        manager.register(hotkey).ok()?;
        Some(Self { _manager: manager })
    }
}

/// Consume hotkey events on a background thread and wake the UI.
///
/// The window is usually hidden, so without an explicit repaint request the
/// egui event loop would never notice the hotkey firing.
pub fn spawn_listener(ctx: egui::Context) {
    std::thread::spawn(move || {
        let receiver = GlobalHotKeyEvent::receiver();
        while let Ok(event) = receiver.recv() {
            if event.state == HotKeyState::Pressed {
                SHOW_REQUESTED.store(true, Ordering::SeqCst);
                ctx.request_repaint();
            }
        }
    });
}

/// True if the hotkey fired since the last call.
pub fn take_trigger() -> bool {
    SHOW_REQUESTED.swap(false, Ordering::SeqCst)
}
