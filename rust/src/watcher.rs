//! Live index updates from Windows file system notifications.

use std::path::Path;
use std::sync::mpsc::{channel, Receiver};

use notify::event::{EventKind, ModifyKind, RenameMode};
use notify::{Event, RecommendedWatcher, RecursiveMode, Watcher};

use crate::config::EXCLUDED_DIR_NAMES;

pub struct WatcherHandle {
    _watcher: RecommendedWatcher,
    pub events: Receiver<notify::Result<Event>>,
}

/// Start watching the given roots recursively.
pub fn start(roots: &[String]) -> Option<WatcherHandle> {
    let (tx, rx) = channel();
    let mut watcher = notify::recommended_watcher(move |result| {
        let _ = tx.send(result);
    })
    .ok()?;
    for root in roots {
        watcher.watch(Path::new(root), RecursiveMode::Recursive).ok()?;
    }
    Some(WatcherHandle {
        _watcher: watcher,
        events: rx,
    })
}

pub fn is_excluded(path: &str) -> bool {
    path.split(['\\', '/'])
        .skip(1)
        .any(|part| EXCLUDED_DIR_NAMES.contains(&part.to_lowercase().as_str()))
}

pub enum Change {
    Upsert(String),
    Remove(String),
}

/// Translate a raw notify event into index changes.
pub fn changes_for(event: Event) -> Vec<Change> {
    let mut changes = Vec::new();
    let path_of = |p: &std::path::PathBuf| p.to_string_lossy().to_string();
    match event.kind {
        EventKind::Create(_) | EventKind::Modify(ModifyKind::Data(_)) => {
            for path in event.paths {
                let path = path_of(&path);
                if !is_excluded(&path) {
                    changes.push(Change::Upsert(path));
                }
            }
        }
        EventKind::Remove(_) => {
            for path in event.paths {
                let path = path_of(&path);
                if !is_excluded(&path) {
                    changes.push(Change::Remove(path));
                }
            }
        }
        EventKind::Modify(ModifyKind::Name(mode)) => {
            if event.paths.len() == 2 {
                let from = path_of(&event.paths[0]);
                let to = path_of(&event.paths[1]);
                if !is_excluded(&from) {
                    changes.push(Change::Remove(from));
                }
                if !is_excluded(&to) {
                    changes.push(Change::Upsert(to));
                }
            } else if matches!(mode, RenameMode::Any) {
                for path in event.paths {
                    let path = path_of(&path);
                    if !is_excluded(&path) {
                        changes.push(Change::Upsert(path));
                    }
                }
            }
        }
        _ => {}
    }
    changes
}
