#!/usr/bin/env python3
"""Generate grouped PakeHub release notes with direct download links.

Reads apps.json (name, url, category), checks which installer files exist in
the assets directory, and writes Markdown grouped by category. Each app gets
one line with a direct download link per platform that was actually built:

    - **Cerberus — P2P Screen Sharing** — [Windows](.../cerberus-p2p-screen-sharing.msi) · [macOS](.../cerberus-p2p-screen-sharing.dmg) · [Ubuntu (deb)](.../cerberus-p2p-screen-sharing.deb)

Usage:
    python3 scripts/generate-release-notes.py \
        --version 1.2.2 \
        --repo Yagasaki7K/app-pakehub \
        --pake-version 3.22.0 \
        --assets-dir release-assets \
        --output release_notes.md
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import OrderedDict
from pathlib import Path
from urllib.parse import quote

# Display order and headings for known categories. Categories present in
# apps.json but not listed here are appended afterwards, in order of first
# appearance, under their own name.
CATEGORY_HEADINGS = OrderedDict([
    ("IA", "🤖 IA"),
    ("Comunicação", "💬 Comunicação"),
    ("Redes Sociais", "📱 Redes Sociais"),
    ("Streaming & Música", "🎬 Streaming & Música"),
    ("Anime & Mangá", "📚 Anime & Mangá"),
    ("Jogos", "🎮 Jogos"),
    ("Compras & Serviços", "🛒 Compras & Serviços"),
    ("Produtividade & Ferramentas", "🧰 Produtividade & Ferramentas"),
    ("Desenvolvimento", "💻 Desenvolvimento"),
    ("Projetos Próprios", "🌟 Projetos Próprios"),
])

# (platform label, file extension) in display order.
PLATFORMS = [
    ("Windows", "msi"),
    ("macOS", "dmg"),
    ("Ubuntu (deb)", "deb"),
]


def slugify(name):
    """Same slug rules as the orchestrator validation step."""
    try:
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    except Exception:
        pass
    slug = re.sub(r"-+", "-", re.sub(r"[^a-z0-9]", "-", name.lower())).strip("-")
    return slug if slug else "app"


def github_anchor(heading_text):
    """GitHub heading anchor: lowercase, drop emoji/punctuation (keeping
    spaces and hyphens), then turn every space into a hyphen. Note this
    intentionally keeps artifacts like the leading hyphen left by a
    leading emoji ("🤖 IA" -> "#-ia") and the double hyphen left by "&"
    ("Streaming & Música" -> "#-streaming--música"), matching GitHub."""
    text = heading_text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


def category_anchor(category):
    return github_anchor(CATEGORY_HEADINGS.get(category, category))


def group_apps(apps):
    grouped = OrderedDict()
    for category in CATEGORY_HEADINGS:
        grouped[category] = []
    for app in apps:
        category = (app.get("category") or "").strip() or "Outros"
        grouped.setdefault(category, [])
        grouped[category].append(app)
    for category in list(grouped):
        grouped[category].sort(key=lambda a: a["name"].casefold())
        if not grouped[category]:
            del grouped[category]
    return grouped


def app_line(app, assets_dir, base_url):
    slug = slugify(app["name"])
    links = []
    for label, ext in PLATFORMS:
        filename = "{}.{}".format(slug, ext)
        if (assets_dir / filename).is_file():
            links.append("[{}]({}/{})".format(label, base_url, quote(filename)))
    if links:
        return "- **{}** — {}".format(app["name"], " · ".join(links))
    return "- **{}**".format(app["name"])


def build_notes(apps, assets_dir, version, repo, pake_version):
    grouped = group_apps(apps)
    tag = "pakehub-{}".format(version)
    base_url = "https://github.com/{}/releases/download/{}".format(repo, tag)

    lines = []
    lines.append("## 📦 PakeHub v{}".format(version))
    lines.append("")
    lines.append(
        "Aplicativos gerados com [Pake](https://github.com/tw93/Pake) "
        "[v{}](https://github.com/tw93/Pake/releases/tag/V{}). "
        "{} aplicativos em {} categorias — clique no sistema para baixar "
        "diretamente, sem procurar na lista de assets.".format(
            pake_version, pake_version, len(apps), len(grouped)
        )
    )
    lines.append("")
    lines.append("**Categorias:** " + " · ".join(
        "[{}](#{})".format(cat, category_anchor(cat)) for cat in grouped
    ))
    lines.append("")

    for category, cat_apps in grouped.items():
        heading = CATEGORY_HEADINGS.get(category, category)
        lines.append("### {}".format(heading))
        lines.append("")
        for app in cat_apps:
            lines.append(app_line(app, assets_dir, base_url))
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "- Windows: `*.msi` · macOS: `*.dmg` · Ubuntu: `*.deb` (`sudo apt install ./arquivo.deb`)"
    )
    lines.append(
        "- Os instaladores não são assinados (sem certificado Microsoft/Apple); "
        "o sistema pode exibir um aviso. Baixe apenas deste repositório."
    )
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apps", default="apps.json", help="Path to apps.json")
    parser.add_argument("--assets-dir", default="release-assets", help="Directory with built installers")
    parser.add_argument("--version", required=True, help="PakeHub version, e.g. 1.2.2")
    parser.add_argument("--repo", default="Yagasaki7K/app-pakehub", help="owner/repo for download URLs")
    parser.add_argument("--pake-version", default="3.22.0", help="Pake CLI version used in the build")
    parser.add_argument("--output", default="release_notes.md", help="Output Markdown file")
    args = parser.parse_args(argv)

    apps_path = Path(args.apps)
    if not apps_path.is_file():
        print("❌ apps.json not found at {}".format(apps_path), file=sys.stderr)
        return 1

    with apps_path.open(encoding="utf-8") as fh:
        apps = json.load(fh).get("apps", [])
    if not apps:
        print("❌ apps.json has no apps", file=sys.stderr)
        return 1

    for idx, app in enumerate(apps):
        if not app.get("name") or not app.get("url"):
            print("❌ App at index {} missing 'name' or 'url'".format(idx), file=sys.stderr)
            return 1
        if not (app.get("category") or "").strip():
            print("❌ App '{}' missing 'category'".format(app["name"]), file=sys.stderr)
            return 1

    assets_dir = Path(args.assets_dir)
    notes = build_notes(apps, assets_dir, args.version, args.repo, args.pake_version)

    output_path = Path(args.output)
    output_path.write_text(notes, encoding="utf-8")
    print("✅ Release notes written to {} ({} apps, assets in {})".format(
        output_path, len(apps), assets_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
