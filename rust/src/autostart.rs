//! Start-with-Windows support via the per-user Run registry key.

use std::env;

use winreg::enums::HKEY_CURRENT_USER;
use winreg::RegKey;

const RUN_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
const VALUE_NAME: &str = "Lumispot";

fn command() -> String {
    match env::current_exe() {
        Ok(exe) => format!("\"{}\"", exe.display()),
        Err(_) => String::new(),
    }
}

pub fn is_enabled() -> bool {
    RegKey::predef(HKEY_CURRENT_USER)
        .open_subkey(RUN_KEY)
        .and_then(|key| key.get_value::<String, _>(VALUE_NAME))
        .map(|value| !value.is_empty())
        .unwrap_or(false)
}

pub fn enable() -> bool {
    let command = command();
    if command.is_empty() {
        return false;
    }
    RegKey::predef(HKEY_CURRENT_USER)
        .create_subkey(RUN_KEY)
        .and_then(|(key, _)| key.set_value(VALUE_NAME, &command))
        .is_ok()
}

pub fn disable() -> bool {
    match RegKey::predef(HKEY_CURRENT_USER).open_subkey_with_flags(
        RUN_KEY,
        winreg::enums::KEY_SET_VALUE,
    ) {
        Ok(key) => key.delete_value(VALUE_NAME).is_ok(),
        Err(_) => true,
    }
}
