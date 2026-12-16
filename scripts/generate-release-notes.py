#!/usr/bin/env python3
"""Generate grouped PakeHub release notes with direct download links.

Reads apps.json (name, url, category) and the release manifest produced by
scripts/prepare-release-assets.py, then writes Markdown grouped by category.
Each app gets one line with a direct download link per platform that actually
went into the release:

    - **Cerberus - P2P Screen Sharing** - [Windows](.../cerberus-p2p-screen-sharing.msi) · [macOS](.../cerberus-p2p-screen-sharing.dmg)

Apps/platforms that failed to build get no link and are listed under
"Indisponíveis nesta versão". When Android was skipped (missing signing
secrets), the notes say so and show no APK link.

Usage:
    python3 scripts/generate-release-notes.py \
        --apps apps.json \
        --assets-dir release-assets \
        --manifest release-assets/manifest.json \
        --version 1.3.0 \
        --repo Yagasaki7K/app-pakehub \
        --pake-version 3.22.0 \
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
    ("IA", "IA"),
    ("Comunicação", "Comunicação"),
    ("Redes Sociais", "Redes Sociais"),
    ("Streaming & Música", "Streaming & Música"),
    ("Anime & Mangá", "Anime & Mangá"),
    ("Jogos", "Jogos"),
    ("Compras & Serviços", "Compras & Serviços"),
    ("Produtividade & Ferramentas", "Produtividade & Ferramentas"),
    ("Desenvolvimento", "Desenvolvimento"),
    ("Projetos Próprios", "Projetos Próprios"),
])

# (platform id, platform label, file extension) in display order.
PLATFORMS = [
    ("windows", "Windows", "msi"),
    ("macos", "macOS", "dmg"),
    ("linux", "Ubuntu (deb)", "deb"),
    ("android", "Android", "apk"),
]

MISSING_HEADING = "Indisponíveis nesta versão"


def slugify(name):
    """Same slug rules as the orchestrator validation step."""
    try:
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    except Exception:
        pass
    slug = re.sub(r"-+", "-", re.sub(r"[^a-z0-9]", "-", name.lower())).strip("-")
    return slug if slug else "app"


def github_anchor(heading_text):
    """GitHub heading anchor: lowercase, drop punctuation (keeping spaces
    and hyphens), then turn every space into a hyphen. Note this
    intentionally keeps the double hyphen left by "&"
    ("Streaming & Música" -> "#streaming--música"), matching GitHub."""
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


def load_manifest(path):
    with Path(path).open(encoding="utf-8") as fh:
        return json.load(fh)


def collect_release_state(apps, assets_dir, manifest):
    """Return (present, missing, published, expected).

    present: slug -> {platform: filename} for files that are in the manifest
    AND exist on disk. A manifest entry whose file disappeared is demoted to
    missing so the notes can never link to a nonexistent download.
    """
    present = OrderedDict()
    missing = []
    expected = None

    if manifest is not None:
        expected = manifest.get("expected")
        for asset in manifest.get("assets", []):
            filename = asset["name"]
            if not (assets_dir / filename).is_file():
                missing.append({
                    "app": asset.get("app", asset.get("slug", "?")),
                    "platform_label": asset.get("platform_label", asset.get("platform", "?")),
                    "name": filename,
                })
                continue
            present.setdefault(asset["slug"], {})[asset["platform"]] = filename
        missing.extend(manifest.get("missing", []))
    else:
        for app in apps:
            slug = slugify(app["name"])
            for platform, _label, ext in PLATFORMS:
                filename = "{}.{}".format(slug, ext)
                if (assets_dir / filename).is_file():
                    present.setdefault(slug, {})[platform] = filename

    published = sum(len(platforms) for platforms in present.values())
    if expected is None:
        expected = published + len(missing)
    return present, missing, published, expected


def app_line(app, present_for_app, base_url):
    links = []
    for platform, label, _ext in PLATFORMS:
        filename = present_for_app.get(platform)
        if filename:
            links.append("[{}]({}/{})".format(label, base_url, quote(filename)))
    if links:
        return "- **{}** - {}".format(app["name"], " · ".join(links))
    return "- **{}**".format(app["name"])


def missing_section(missing, android_skipped):
    grouped = OrderedDict()
    for item in missing:
        grouped.setdefault(item["app"], [])
        label = item.get("platform_label", "?")
        if label not in grouped[item["app"]]:
            grouped[item["app"]].append(label)

    lines = []
    if grouped or android_skipped:
        lines.append("### {}".format(MISSING_HEADING))
        lines.append("")
    for app, platforms in grouped.items():
        lines.append("- **{}** - {}".format(app, ", ".join(platforms)))
    if android_skipped:
        lines.append("- Android não está nesta versão: os secrets de assinatura ainda não foram configurados.")
    if lines:
        lines.append("")
    return lines


def build_notes(apps, assets_dir, version, repo, pake_version, manifest=None,
                android_skipped=False, milestone_note=""):
    grouped = group_apps(apps)
    present, missing, published, expected = collect_release_state(apps, assets_dir, manifest)
    tag = "pakehub-{}".format(version)
    base_url = "https://github.com/{}/releases/download/{}".format(repo, tag)

    lines = []
    lines.append("## PakeHub v{}".format(version))
    lines.append("")
    lines.append(
        "Aplicativos gerados com [Pake](https://github.com/tw93/Pake) "
        "[v{}](https://github.com/tw93/Pake/releases/tag/V{}). "
        "{} aplicativos em {} categorias - clique no sistema para baixar "
        "diretamente, sem procurar na lista de assets.".format(
            pake_version, pake_version, len(apps), len(grouped)
        )
    )
    lines.append("")
    if milestone_note:
        lines.append("> {}".format(milestone_note))
        lines.append("")
    if missing:
        lines.append(
            "**Assets: {} de {} publicados.** {} indisponível(is) - veja "
            "[{}](#{}).".format(
                published, expected, len(missing),
                MISSING_HEADING, github_anchor(MISSING_HEADING),
            )
        )
    else:
        lines.append("**Assets: {} de {} publicados.**".format(published, expected))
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
            lines.append(app_line(app, present.get(slugify(app["name"]), {}), base_url))
        lines.append("")

    lines.extend(missing_section(missing, android_skipped))

    lines.append("---")
    lines.append("")
    lines.append(
        "- Windows: `*.msi` · macOS: `*.dmg` · Ubuntu: `*.deb` (`sudo apt install ./arquivo.deb`) · Android: `*.apk`"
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
    parser.add_argument("--manifest", default="", help="manifest.json from prepare-release-assets.py")
    parser.add_argument("--version", required=True, help="PakeHub version, e.g. 1.3.0")
    parser.add_argument("--repo", default="Yagasaki7K/app-pakehub", help="owner/repo for download URLs")
    parser.add_argument("--pake-version", default="3.22.0", help="Pake CLI version used in the build")
    parser.add_argument("--android-skipped", action="store_true",
                        help="Android was skipped because signing secrets are missing")
    parser.add_argument("--milestone-note", default="", help="Short note about a version milestone")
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

    manifest = None
    if args.manifest:
        manifest_path = Path(args.manifest)
        if not manifest_path.is_file():
            print("❌ manifest.json not found at {}".format(manifest_path), file=sys.stderr)
            return 1
        manifest = load_manifest(manifest_path)

    assets_dir = Path(args.assets_dir)
    notes = build_notes(apps, assets_dir, args.version, args.repo, args.pake_version,
                        manifest=manifest, android_skipped=args.android_skipped,
                        milestone_note=args.milestone_note)

    output_path = Path(args.output)
    output_path.write_text(notes, encoding="utf-8")
    print("✅ Release notes written to {} ({} apps, assets in {})".format(
        output_path, len(apps), assets_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
