//! Opening files, folders, apps and URIs via the Windows shell.

use std::ffi::OsStr;
use std::os::windows::ffi::OsStrExt;

use windows_sys::Win32::UI::Shell::ShellExecuteW;
use windows_sys::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

fn wide(text: &str) -> Vec<u16> {
    OsStr::new(text).encode_wide().chain(std::iter::once(0)).collect()
}

/// Open a path / launch an app / follow a URI. Returns success.
pub fn open_path(target: &str) -> bool {
    if target.starts_with("shell:AppsFolder\\") {
        return std::process::Command::new("explorer.exe")
            .arg(target)
            .spawn()
            .is_ok();
    }
    let operation = wide("open");
    let file = wide(target);
    let result = unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            operation.as_ptr(),
            file.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            SW_SHOWNORMAL,
        )
    };
    result as isize > 32
}
