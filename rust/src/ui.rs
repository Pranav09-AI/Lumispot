//! The floating Spotlight-style search bar (egui).

use std::time::Duration;

use eframe::egui;

use crate::config::MAX_RESULTS;
use crate::db::IndexDb;
use crate::filetypes::category;
use crate::hotkey;
use crate::indexer;
use crate::launcher::open_path;
use crate::settings_catalog::search_pages;
use crate::watcher::{self, Change, WatcherHandle};

pub const WINDOW_WIDTH: f32 = 640.0;
pub const COLLAPSED_HEIGHT: f32 = 60.0;
const EXPANDED_HEIGHT: f32 = 420.0;
const ROW_HEIGHT: f32 = 28.0;
const PER_GROUP: usize = 4;
const MIN_VISIBLE: usize = 3;
const HIDDEN_GROUPS: [&str; 2] = ["code", "other"];

const GROUP_TITLES: &[(&str, &str)] = &[
    ("app", "Applications"),
    ("setting", "Settings"),
    ("media", "Media"),
    ("document", "Documents"),
    ("folder", "Folders"),
    ("code", "Code"),
    ("other", "Other files"),
];

const TEXT_COLOR: egui::Color32 = egui::Color32::from_rgb(242, 242, 247);
const DIM_COLOR: egui::Color32 = egui::Color32::from_rgb(150, 150, 158);
const BG_COLOR: egui::Color32 = egui::Color32::from_rgba_premultiplied(27, 27, 30, 250);
const SELECTION_COLOR: egui::Color32 = egui::Color32::from_rgba_premultiplied(28, 47, 73, 200);

#[derive(Clone)]
struct Row {
    path: String,
    name: String,
    kind: String,
    group: &'static str,
}

enum ListItem {
    Header(&'static str),
    Row(usize), // index into rows
}

pub struct LumispotApp {
    db: IndexDb,
    query: String,
    rows: Vec<Row>,
    items: Vec<ListItem>,
    selected: usize,
    show_all_types: bool,
    _hotkeys: Option<hotkey::Hotkeys>,
    show_requested: bool,
    needs_focus: bool,
    had_focus: bool,
    started: bool,
    watcher: Option<WatcherHandle>,
    target_height: f32,
}

impl LumispotApp {
    pub fn new() -> Self {
        let mut db = IndexDb::open(&crate::db_path()).expect("cannot open index");
        init_autostart(&mut db);
        let watcher = watcher::start(&indexer::fixed_drives());
        let _hotkeys = hotkey::Hotkeys::new();
        Self {
            db,
            query: String::new(),
            rows: Vec::new(),
            items: Vec::new(),
            selected: 0,
            show_all_types: false,
            _hotkeys,
            show_requested: false,
            needs_focus: false,
            had_focus: false,
            started: false,
            watcher,
            target_height: COLLAPSED_HEIGHT,
        }
    }

    // -- window state -------------------------------------------------------
    fn hide(&mut self, ctx: &egui::Context) {
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        self.query.clear();
        self.rows.clear();
        self.items.clear();
        self.selected = 0;
        self.had_focus = false;
        self.set_height(ctx, COLLAPSED_HEIGHT);
    }

    fn show(&mut self, ctx: &egui::Context) {
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
        ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
        self.needs_focus = true;
    }

    fn set_height(&mut self, ctx: &egui::Context, height: f32) {
        if (height - self.target_height).abs() > 1.0 {
            self.target_height = height;
            ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(egui::vec2(
                WINDOW_WIDTH,
                height,
            )));
        }
    }

    // -- search -------------------------------------------------------------
    fn refresh_results(&mut self) {
        self.rows.clear();
        self.items.clear();
        self.selected = 0;
        if self.query.trim().is_empty() {
            return;
        }
        let mut rows: Vec<Row> = Vec::new();
        if let Ok(found) = self.db.search(&self.query, MAX_RESULTS) {
            rows.extend(found.into_iter().map(|(path, name, kind)| Row {
                group: category(&path, &kind),
                path,
                name,
                kind,
            }));
        }
        for (path, name, kind) in search_pages(&self.query, PER_GROUP) {
            rows.push(Row {
                group: "setting",
                path,
                name,
                kind,
            });
        }

        let query = self.query.trim().to_lowercase();
        let explicit = crate::filetypes::CODE_EXTENSIONS
            .contains(&crate::filetypes::extension(&query).as_str())
            || rows.iter().any(|row| row.name.to_lowercase() == query);
        let visible_core = rows
            .iter()
            .filter(|row| !HIDDEN_GROUPS.contains(&row.group))
            .count();
        let show_special = self.show_all_types || explicit || visible_core < MIN_VISIBLE;

        for (group, title) in GROUP_TITLES {
            let matches: Vec<usize> = rows
                .iter()
                .enumerate()
                .filter(|(_, row)| row.group == *group)
                .map(|(index, _)| index)
                .take(PER_GROUP)
                .collect();
            if matches.is_empty() || (HIDDEN_GROUPS.contains(group) && !show_special) {
                continue;
            }
            self.items.push(ListItem::Header(*title));
            for index in matches {
                self.items.push(ListItem::Row(index));
            }
        }
        self.rows = rows;
    }

    fn selected_row(&self) -> Option<&Row> {
        let index = self
            .items
            .iter()
            .filter_map(|item| match item {
                ListItem::Row(index) => Some(*index),
                ListItem::Header(_) => None,
            })
            .nth(self.selected)?;
        self.rows.get(index)
    }

    fn selectable_count(&self) -> usize {
        self.items
            .iter()
            .filter(|item| matches!(item, ListItem::Row(_)))
            .count()
    }

    fn move_selection(&mut self, delta: isize) {
        let count = self.selectable_count();
        if count == 0 {
            return;
        }
        let current = self.selected as isize;
        self.selected = (current + delta).rem_euclid(count as isize) as usize;
    }

    fn open_selected(&mut self, ctx: &egui::Context) {
        if let Some(row) = self.selected_row() {
            let path = row.path.clone();
            open_path(&path);
        }
        self.hide(ctx);
    }

    // -- live index updates -------------------------------------------------
    fn drain_watcher(&mut self) {
        let Some(watcher) = &self.watcher else { return };
        let mut changes = Vec::new();
        for event in watcher.events.try_iter().take(500) {
            if let Ok(event) = event {
                changes.extend(watcher::changes_for(event));
            }
        }
        if changes.is_empty() {
            return;
        }
        let mut touched = false;
        for change in changes {
            match change {
                Change::Upsert(path) => {
                    let rows = indexer::rows_for(&path, 0);
                    if !rows.is_empty() && self.db.add_many(&rows).is_ok() {
                        touched = true;
                    }
                }
                Change::Remove(path) => {
                    if self.db.delete_paths(&[path]).is_ok() {
                        touched = true;
                    }
                }
            }
        }
        if touched && !self.query.trim().is_empty() {
            self.refresh_results();
        }
    }

    // -- drawing ------------------------------------------------------------
    fn badge_color(group: &str) -> egui::Color32 {
        match group {
            "app" => egui::Color32::from_rgb(0, 120, 212),
            "setting" => egui::Color32::from_rgb(120, 120, 128),
            "folder" => egui::Color32::from_rgb(220, 170, 60),
            "media" => egui::Color32::from_rgb(180, 90, 200),
            "document" => egui::Color32::from_rgb(200, 80, 80),
            "code" => egui::Color32::from_rgb(60, 120, 180),
            _ => egui::Color32::from_rgb(90, 90, 96),
        }
    }

    fn draw_badge(painter: &egui::Painter, center: egui::Pos2, group: &str, name: &str) {
        let rect = egui::Rect::from_center_size(center, egui::vec2(18.0, 18.0));
        painter.rect_filled(rect, egui::CornerRadius::same(5), Self::badge_color(group));
        let label = if group == "folder" {
            "◫".to_string()
        } else if group == "setting" {
            "⚙".to_string()
        } else {
            let ext = crate::filetypes::extension(name);
            if ext.is_empty() {
                name.chars().next().unwrap_or('?').to_uppercase().to_string()
            } else {
                ext.chars().take(2).collect::<String>().to_uppercase()
            }
        };
        painter.text(
            center,
            egui::Align2::CENTER_CENTER,
            label,
            egui::FontId::proportional(9.0),
            egui::Color32::WHITE,
        );
    }
}

impl eframe::App for LumispotApp {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        [0.0, 0.0, 0.0, 0.0] // transparent window: only the pill is drawn
    }

    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        ctx.request_repaint_after(Duration::from_millis(100));

        if !self.started {
            self.started = true;
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            hotkey::spawn_listener(ctx.clone());
        }

        if hotkey::take_trigger() {
            self.show_requested = true;
        }
        if self.show_requested {
            self.show_requested = false;
            self.show(&ctx);
        }

        let focused = ctx.input(|i| i.viewport().focused);        match focused {
            Some(true) => self.had_focus = true,
            Some(false) if self.had_focus => {
                self.hide(&ctx);
                return;
            }
            _ => {}
        }

        self.drain_watcher();

        let (escape, enter, down, up) = ctx.input(|i| {
            (
                i.key_pressed(egui::Key::Escape),
                i.key_pressed(egui::Key::Enter),
                i.key_pressed(egui::Key::ArrowDown),
                i.key_pressed(egui::Key::ArrowUp),
            )
        });
        if down {
            self.move_selection(1);
        }
        if up {
            self.move_selection(-1);
        }
        if escape {
            self.hide(&ctx);
        }
        if ctx.input(|i| i.modifiers.ctrl && i.key_pressed(egui::Key::Q)) {
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
        if enter && !self.rows.is_empty() {
            self.open_selected(&ctx);
        }

        // The pill background fills the whole window.
        let pill = ui.max_rect();
        ui.painter()
            .rect_filled(pill, egui::CornerRadius::same(30), BG_COLOR);
        let mut ui = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(pill.shrink2(egui::vec2(18.0, 8.0)))
                .layout(egui::Layout::top_down(egui::Align::Min)),
        );
        ui.visuals_mut().override_text_color = Some(TEXT_COLOR);

        let edit = egui::TextEdit::singleline(&mut self.query)
            .hint_text("Lumispot search…")
            .font(egui::FontId::proportional(19.0))
            .text_color(TEXT_COLOR)
            .desired_width(f32::INFINITY)
            .frame(egui::Frame::NONE)
            .margin(egui::Margin::symmetric(4, 8));
        let response = ui.add(edit);
        if self.needs_focus {
            response.request_focus();
            self.needs_focus = false;
        }
        if response.changed() {
            self.refresh_results();
        }

        if let Some(row) = self.selected_row() {
            ui.add_space(2.0);
            ui.label(
                egui::RichText::new(row.path.as_str())
                    .size(10.0)
                    .color(DIM_COLOR),
            );
        }
        ui.add_space(4.0);

        let mut clicked: Option<usize> = None;
        for item in &self.items {
            match item {
                ListItem::Header(title) => {
                    ui.add_space(4.0);
                    ui.label(
                        egui::RichText::new(title.to_uppercase())
                            .size(9.0)
                            .strong()
                            .color(DIM_COLOR),
                    );
                }
                ListItem::Row(index) => {
                    let row = &self.rows[*index];
                    let is_selected = self
                        .items
                        .iter()
                        .filter_map(|i| match i {
                            ListItem::Row(n) => Some(*n),
                            ListItem::Header(_) => None,
                        })
                        .nth(self.selected)
                        == Some(*index);
                    let (rect, response) = ui.allocate_exact_size(
                        egui::vec2(ui.available_width(), ROW_HEIGHT),
                        egui::Sense::click(),
                    );
                    if is_selected {
                        ui.painter().rect_filled(
                            rect,
                            egui::CornerRadius::same(8),
                            SELECTION_COLOR,
                        );
                    }
                    Self::draw_badge(
                        ui.painter(),
                        rect.left_center() + egui::vec2(12.0, 0.0),
                        row.group,
                        &row.name,
                    );
                    ui.painter().text(
                        rect.left_center() + egui::vec2(30.0, 0.0),
                        egui::Align2::LEFT_CENTER,
                        &row.name,
                        egui::FontId::proportional(14.0),
                        TEXT_COLOR,
                    );
                    if response.clicked() {
                        clicked = Some(*index);
                    }
                }
            }
        }
        if let Some(index) = clicked {
            if let Some(row) = self.rows.get(index) {
                let path = row.path.clone();
                open_path(&path);
            }
            self.hide(&ctx);
        }

        let height = if self.rows.is_empty() {
            COLLAPSED_HEIGHT
        } else {
            let rows = self.items.len() as f32;
            (COLLAPSED_HEIGHT + rows * (ROW_HEIGHT + 8.0) + 24.0).min(EXPANDED_HEIGHT)
        };
        self.set_height(&ctx, height);
    }
}

fn init_autostart(db: &mut IndexDb) {
    match db.get_meta("autostart").as_deref() {
        None => {
            crate::autostart::enable();
            db.set_meta("autostart", "1").ok();
        }
        Some("1") => {
            crate::autostart::enable(); // refresh the path in case the exe moved
        }
        _ => {
            crate::autostart::disable();
        }
    }
}
