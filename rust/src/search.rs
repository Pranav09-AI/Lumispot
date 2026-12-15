//! Query tokenizing, fuzzy scoring and result ranking helpers.

use strsim::{jaro_winkler, normalized_levenshtein};

pub const FUZZY_THRESHOLD: f64 = 62.0;

pub fn tokens(text: &str) -> Vec<String> {
    text.split(|c: char| !(c.is_alphanumeric() || c == '_'))
        .filter(|token| !token.is_empty())
        .map(|token| token.to_string())
        .collect()
}

pub fn kind_rank(kind: &str) -> u8 {
    match kind {
        "app" => 0,
        "folder" => 1,
        _ => 2,
    }
}

fn is_subsequence(needle: &str, haystack: &str) -> bool {
    let mut chars = haystack.chars();
    needle.chars().all(|c| chars.any(|h| h == c))
}

/// 0-100 similarity between what was typed and a file/app name.
pub fn fuzzy_score(query: &str, name: &str) -> Option<f64> {
    if name == query {
        return Some(100.0);
    }
    let mut score = (normalized_levenshtein(query, name) * 100.0)
        .max(jaro_winkler(query, name) * 100.0 * 0.95);
    if name.starts_with(query) {
        score = score.max(82.0);
    } else if query.chars().count() >= 2 && is_subsequence(query, name) {
        let gap = name.len().saturating_sub(query.len()).min(20) as f64;
        score = score.max(75.0 - gap * 0.5);
    }
    if score >= FUZZY_THRESHOLD {
        Some(score)
    } else {
        None
    }
}
