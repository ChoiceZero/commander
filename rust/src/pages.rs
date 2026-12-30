//! The pages, with what they share: app.json, the languages and the help. The same as bundle.py makes.
use crate::system::{base64, root};
use std::io;

/// Git on Windows can write lines that end in \r\n. The pages are the same everywhere.
pub fn read(name: &str) -> io::Result<String> {
    Ok(std::fs::read_to_string(root().join(name))?.replace("\r\n", "\n"))
}

/// Text as JSON that is safe inside a <script> element.
fn literal(text: &str) -> String {
    safe(&serde_json::Value::from(text).to_string())
}

fn safe(json: &str) -> String {
    json.replace('<', "\\u003c")
}

fn languages() -> io::Result<Vec<String>> {
    let mut names: Vec<String> = std::fs::read_dir(root().join("i18n"))?
        .filter_map(|entry| Some(entry.ok()?.file_name().to_str()?.strip_suffix(".json")?.to_string()))
        .collect();
    names.sort();
    Ok(names)
}

/// common.js, with what it needs in front.
pub fn script() -> io::Result<String> {
    let mut strings = Vec::new();
    for lang in languages()? {
        strings.push(format!("\"{lang}\": {}", read(&format!("i18n/{lang}.json"))?));
    }
    Ok(format!("const APP = {}, STRINGS = {{{}}};\n{}", safe(&read("app.json")?), safe(&strings.join(", ")), read("common.js")?))
}

/// {language: {help, tutorials, privacy}}. The English privacy policy is PRIVACY.md itself.
fn docs() -> io::Result<String> {
    let mut all = Vec::new();
    for lang in languages()? {
        let mut texts = Vec::new();
        for name in ["help", "tutorials", "privacy"] {
            let path = if (lang.as_str(), name) == ("en", "privacy") { "PRIVACY.md".into() } else { format!("docs/{lang}/{name}.md") };
            texts.push(format!("\"{name}\": {}", literal(&read(&path)?)));
        }
        all.push(format!("\"{lang}\": {{{}}}", texts.join(", ")));
    }
    Ok(format!("{{{}}}", all.join(", ")))
}

pub fn page() -> io::Result<String> {
    let icon = std::fs::read(root().join("assets/icon.svg"))?;
    let mut text = read("pages.html")?;
    for (marker, value) in [
        ("__STYLE__", read("theme.css")?.replace("url(/icon.svg)", "none")),
        ("__ICON__", format!("data:image/svg+xml;base64,{}", base64(&icon, false))),
        ("__LICENSE__", literal(&read("LICENSE")?)),
        ("__NOTICES__", literal(&read("THIRD_PARTY.txt").unwrap_or_default())), // only a release build has it
        ("__DOCS__", docs()?),
        ("__SCRIPT__", script()?),
    ] {
        text = text.replace(marker, &value);
    }
    Ok(text)
}
