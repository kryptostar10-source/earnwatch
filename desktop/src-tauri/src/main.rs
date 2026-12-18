// EarnWatch Desktop: ein schlankes Fenster für dein eigenes EarnWatch.
// Sicherheit:
//  * Die geladene EarnWatch-Seite bekommt keinen Zugriff auf die App (kein IPC für fremde Adressen,
//    und jeder Befehl prüft zusätzlich, dass er von der eingebauten Einrichtungsseite kommt).
//  * Im Fenster bleibt nur deine EarnWatch-Adresse; jeder andere Link öffnet sich im normalen Browser.
//  * Gespeichert wird nur die Adresse (kein Passwort) – die Anmeldung läuft wie im Browser über EarnWatch.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs,
    net::{TcpStream, ToSocketAddrs},
    path::{Path, PathBuf},
    sync::Mutex,
    time::Duration,
};
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem, Submenu},
    webview::DownloadEvent,
    AppHandle, Manager, Url, Webview, WebviewUrl, WebviewWindowBuilder,
};
use tauri_plugin_opener::OpenerExt;

struct Server(Mutex<Option<Url>>);

fn conf_file(app: &AppHandle) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|d| d.join("server.txt"))
}

/// Nur http/https, mit Host, ohne Benutzername/Passwort in der Adresse; Pfad bleibt erhalten (z. B. Umbrel-Unterpfad).
fn clean_url(raw: &str) -> Result<Url, String> {
    let mut s = raw.trim().to_string();
    if s.is_empty() {
        return Err("Bitte eine Adresse eingeben.".into());
    }
    if !s.contains("://") {
        s = format!("http://{s}");
    }
    let mut u = Url::parse(&s).map_err(|_| "Das ist keine gültige Adresse.".to_string())?;
    if u.scheme() != "http" && u.scheme() != "https" {
        return Err("Die Adresse muss mit http:// oder https:// beginnen.".into());
    }
    if u.host_str().map_or(true, |h| h.is_empty()) {
        return Err("In der Adresse fehlt der Rechnername oder die IP.".into());
    }
    if !u.username().is_empty() || u.password().is_some() {
        return Err("Bitte keine Zugangsdaten in die Adresse schreiben.".into());
    }
    u.set_query(None);
    u.set_fragment(None);
    Ok(u)
}

/// Antwortet unter der Adresse überhaupt ein Server? (nur TCP-Verbindung, es wird nichts gesendet)
fn reachable(u: &Url) -> bool {
    let (Some(host), Some(port)) = (u.host_str(), u.port_or_known_default()) else { return false };
    let host = host.trim_start_matches('[').trim_end_matches(']');
    let Ok(addrs) = (host, port).to_socket_addrs() else { return false };
    addrs.take(4).any(|a| TcpStream::connect_timeout(&a, Duration::from_secs(4)).is_ok())
}

/// Dateiname für Downloads: nur der letzte Teil (kein Pfad), sonst ein Standardname; vorhandene Dateien nicht überschreiben.
fn download_target(dir: &Path, suggested: &Path, url: &Url) -> PathBuf {
    let from_url = url.path_segments().and_then(|mut s| s.next_back().map(str::to_string)).unwrap_or_default();
    let name = suggested
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .filter(|n| !n.is_empty())
        .or_else(|| Path::new(&from_url).file_name().map(|n| n.to_string_lossy().to_string()))
        .filter(|n| !n.is_empty() && n != "." && n != "..")
        .unwrap_or_else(|| "earnwatch-download".into());
    let first = dir.join(&name);
    if !first.exists() {
        return first;
    }
    let p = Path::new(&name);
    let stem = p.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_else(|| name.clone());
    let ext = p.extension().map(|x| format!(".{}", x.to_string_lossy())).unwrap_or_default();
    (1..1000).map(|i| dir.join(format!("{stem} ({i}){ext}"))).find(|c| !c.exists()).unwrap_or(first)
}

// Links mit target="_blank" würden sonst ein ungeschütztes Zusatzfenster öffnen (oder gar nichts tun):
// stattdessen normal navigieren – fremde Seiten landen so über on_navigation im normalen Browser.
const LINK_SCRIPT: &str = r#"(function(){document.addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a[href]'):null;if(!a||a.hasAttribute('download'))return;var t=(a.getAttribute('target')||'').toLowerCase();if(t&&t!=='_self'&&t!=='_top'&&t!=='_parent'){e.preventDefault();location.href=a.href;}},true);window.open=function(u){if(u){location.href=new URL(u,location.href).href;}return null;};})();"#;

fn same_origin(a: &Url, b: &Url) -> bool {
    a.scheme() == b.scheme() && a.host_str() == b.host_str() && a.port_or_known_default() == b.port_or_known_default()
}

fn is_app_page(u: &Url) -> bool {
    u.scheme() == "tauri" || u.host_str() == Some("tauri.localhost") || u.scheme() == "about"
}

fn setup_url(change: bool) -> Url {
    #[cfg(windows)]
    let base = "http://tauri.localhost/index.html";
    #[cfg(not(windows))]
    let base = "tauri://localhost/index.html";
    let s = if change { format!("{base}?change=1") } else { base.to_string() };
    Url::parse(&s).unwrap_or_else(|_| Url::parse(base).unwrap())
}

fn from_setup_page(webview: &Webview) -> bool {
    webview.url().map(|u| is_app_page(&u)).unwrap_or(false)
}

#[tauri::command]
fn get_server(webview: Webview, state: tauri::State<Server>) -> Option<String> {
    if !from_setup_page(&webview) {
        return None;
    }
    state.0.lock().ok()?.as_ref().map(|u| u.to_string())
}

#[tauri::command]
async fn set_server(app: AppHandle, webview: Webview, url: String) -> Result<(), String> {
    if !from_setup_page(&webview) {
        return Err("nicht erlaubt".into());
    }
    let u = clean_url(&url)?;
    let probe = u.clone();
    let ok = tauri::async_runtime::spawn_blocking(move || reachable(&probe)).await.unwrap_or(false);
    if !ok {
        return Err("Unter dieser Adresse antwortet nichts. Stimmt die Adresse, läuft EarnWatch, und bist du im selben Netz bzw. in Tailscale angemeldet?".into());
    }
    if let Some(f) = conf_file(&app) {
        if let Some(dir) = f.parent() {
            let _ = fs::create_dir_all(dir);
        }
        fs::write(&f, u.as_str()).map_err(|_| "Konnte die Adresse nicht speichern.".to_string())?;
    }
    *app.state::<Server>().0.lock().map_err(|_| "intern")? = Some(u.clone());
    if let Some(w) = app.get_webview_window("main") {
        w.navigate(u).map_err(|_| "Konnte die Seite nicht öffnen.".to_string())?;
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        // Zweiter Start: vorhandenes Fenster nach vorne holen statt ein zweites zu öffnen
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .plugin(tauri_plugin_opener::init())
        .manage(Server(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![get_server, set_server])
        .setup(|app| {
            let handle = app.handle().clone();
            let saved = conf_file(&handle)
                .and_then(|f| fs::read_to_string(f).ok())
                .and_then(|s| clean_url(&s).ok());
            *app.state::<Server>().0.lock().unwrap() = saved.clone();

            let start = match &saved {
                Some(u) => WebviewUrl::External(u.clone()),
                None => WebviewUrl::App("index.html".into()),
            };
            let nav = handle.clone();
            let dl = handle.clone();
            WebviewWindowBuilder::new(app, "main", start)
                .title("EarnWatch")
                .inner_size(1280.0, 860.0)
                .min_inner_size(380.0, 560.0)
                .initialization_script(LINK_SCRIPT)
                .on_download(move |_wv, event| match event {
                    // Downloads (z. B. Agent-Installer, CSV-Export) landen im Downloads-Ordner
                    DownloadEvent::Requested { url, destination } => {
                        if let Ok(dir) = dl.path().download_dir() {
                            let target = download_target(&dir, destination, &url);
                            *destination = target;
                        }
                        true
                    }
                    DownloadEvent::Finished { path, success, .. } => {
                        if success {
                            if let Some(p) = path {
                                let _ = dl.opener().reveal_item_in_dir(p);
                            }
                        }
                        true
                    }
                    _ => true,
                })
                .on_navigation(move |url| {
                    if is_app_page(url) {
                        return true;
                    }
                    let allowed = nav
                        .state::<Server>()
                        .0
                        .lock()
                        .ok()
                        .and_then(|g| g.as_ref().map(|s| same_origin(s, url)))
                        .unwrap_or(false);
                    if allowed {
                        return true;
                    }
                    if url.scheme() == "http" || url.scheme() == "https" || url.scheme() == "mailto" {
                        let _ = nav.opener().open_url(url.as_str(), None::<&str>);
                    }
                    false
                })
                .build()?;

            // Menü: Adresse ändern, Neu laden (+ auf dem Mac die üblichen Menüs für Kopieren/Einfügen)
            let change = MenuItem::with_id(app, "server", "Adresse ändern …", true, Some("CmdOrCtrl+Shift+A"))?;
            let reload = MenuItem::with_id(app, "reload", "Neu laden", true, Some("CmdOrCtrl+R"))?;
            let sep = PredefinedMenuItem::separator(app)?;
            let quit = PredefinedMenuItem::quit(app, Some("Beenden"))?;
            #[cfg(target_os = "macos")]
            let menu = {
                let m = Menu::default(&handle)?;
                m.append(&Submenu::with_items(app, "EarnWatch", true, &[&reload, &change])?)?;
                m
            };
            #[cfg(not(target_os = "macos"))]
            let menu = Menu::with_items(app, &[&Submenu::with_items(app, "EarnWatch", true, &[&reload, &change, &sep, &quit])?])?;
            let _ = (&sep, &quit);
            app.set_menu(menu)?;
            app.on_menu_event(|app, ev| {
                let Some(w) = app.get_webview_window("main") else { return };
                match ev.id().as_ref() {
                    "reload" => {
                        let _ = w.eval("location.reload()");
                    }
                    "server" => {
                        let _ = w.navigate(setup_url(true));
                    }
                    _ => {}
                }
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("EarnWatch konnte nicht starten");
}
