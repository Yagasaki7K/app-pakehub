#!/usr/bin/env python3
"""Collect built installers and describe a (possibly partial) PakeHub release.

Expected assets are derived from the selected apps:
  - desktop: <slug>.msi (Windows), <slug>.dmg (macOS), <slug>.deb (Ubuntu)
  - Android: <slug>.apk, only for apps that entered the Android matrix

Every expected file that exists in the artifacts directory is copied to the
assets directory. Missing files do NOT fail the run: a partial release is
published with the assets that succeeded. The run only fails when zero assets
are present (an empty release must not be published).

Outputs written next to the installers:
  - SHA256SUMS: checksums of the published installers only
  - manifest.json: version, tag, commit, published assets (sha256 + size) and
    the missing list

Usage:
    python3 scripts/prepare-release-assets.py \
        --artifacts-dir artifacts \
        --assets-dir release-assets \
        --apps-json "$APPS_JSON" \
        --android-apps-json "$ANDROID_APPS_JSON" \
        --version 1.3.0 \
        --commit "$GITHUB_SHA" \
        --repo "$GITHUB_REPOSITORY" \
        --summary "$GITHUB_STEP_SUMMARY" \
        --github-output "$GITHUB_OUTPUT"
"""

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# (platform id, display label, extension) in display order.
PLATFORMS = [
    ("windows", "Windows", "msi"),
    ("macos", "macOS", "dmg"),
    ("linux", "Ubuntu (deb)", "deb"),
    ("android", "Android", "apk"),
]

DESKTOP_EXTENSIONS = ("msi", "dmg", "deb")


def parse_apps(raw, source):
    try:
        apps = json.loads(raw or "[]")
    except json.JSONDecodeError as exc:
        raise SystemExit("Invalid JSON in {}: {}".format(source, exc))
    if not isinstance(apps, list):
        raise SystemExit("{} must be a JSON list".format(source))
    for app in apps:
        if not app.get("slug") or not app.get("name"):
            raise SystemExit("App without slug/name in {}: {!r}".format(source, app))
    return apps


def expected_assets(apps, android_apps):
    expected = []
    for app in apps:
        for platform, label, ext in PLATFORMS:
            if ext not in DESKTOP_EXTENSIONS:
                continue
            expected.append({
                "app": app["name"],
                "slug": app["slug"],
                "platform": platform,
                "platform_label": label,
                "name": "{}.{}".format(app["slug"], ext),
            })
    for app in android_apps:
        expected.append({
            "app": app["name"],
            "slug": app["slug"],
            "platform": "android",
            "platform_label": "Android",
            "name": "{}.apk".format(app["slug"]),
        })
    return expected


def index_artifacts(artifacts_dir):
    by_name = {}
    if not artifacts_dir.is_dir():
        return by_name
    for path in sorted(artifacts_dir.rglob("*")):
        if path.is_file():
            by_name.setdefault(path.name, []).append(path)
    return by_name


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_summary(summary_path, published, expected, missing):
    lines = []
    lines.append("### Release: {} de {} assets publicados".format(published, expected))
    lines.append("")
    if missing:
        lines.append("**Indisponíveis nesta versão ({}):**".format(len(missing)))
        lines.append("")
        for item in missing:
            lines.append("- {} - `{}`".format(item["app"], item["name"]))
        lines.append("")
    else:
        lines.append("Todos os assets esperados foram gerados.")
        lines.append("")
    text = "\n".join(lines)
    print(text)
    if summary_path:
        with summary_path.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def write_github_output(output_path, published, expected, missing):
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8") as fh:
        fh.write("published={}\n".format(published))
        fh.write("expected={}\n".format(expected))
        fh.write("missing={}\n".format(len(missing)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-dir", default="artifacts")
    parser.add_argument("--assets-dir", default="release-assets")
    parser.add_argument("--apps-json", default="[]", help="JSON list of selected desktop apps")
    parser.add_argument("--android-apps-json", default="[]", help="JSON list of apps in the Android matrix")
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--repo", default="")
    parser.add_argument("--summary", default="", help="Markdown file to append a summary to (GITHUB_STEP_SUMMARY)")
    parser.add_argument("--github-output", default="", help="File to append step outputs to (GITHUB_OUTPUT)")
    parser.add_argument("--now", default="", help="ISO timestamp for manifest.json (tests); default: current UTC time")
    args = parser.parse_args(argv)

    apps = parse_apps(args.apps_json, "--apps-json")
    android_apps = parse_apps(args.android_apps_json, "--android-apps-json")
    expected = expected_assets(apps, android_apps)

    artifacts_dir = Path(args.artifacts_dir)
    assets_dir = Path(args.assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)

    available = index_artifacts(artifacts_dir)
    published = []
    missing = []
    copied_names = set()

    for item in expected:
        matches = available.get(item["name"], [])
        if not matches:
            missing.append(item)
            continue
        if len(matches) > 1:
            print("❌ Ambiguous artifact '{}': found {} copies: {}".format(
                item["name"], len(matches), ", ".join(str(m) for m in matches)), file=sys.stderr)
            return 1
        destination = assets_dir / item["name"]
        if item["name"] not in copied_names:
            shutil.copy2(matches[0], destination)
            copied_names.add(item["name"])
        published.append({
            "app": item["app"],
            "slug": item["slug"],
            "platform": item["platform"],
            "platform_label": item["platform_label"],
            "name": item["name"],
            "size": destination.stat().st_size,
            "sha256": sha256_file(destination),
        })

    expected_names = {item["name"] for item in expected}
    unexpected = sorted(name for name in available if name not in expected_names)
    for name in unexpected:
        print("⚠️ Ignoring unexpected artifact: {}".format(name))

    # SHA256SUMS covers only the installers that actually went into the release.
    with (assets_dir / "SHA256SUMS").open("w", encoding="utf-8") as fh:
        for asset in sorted(published, key=lambda a: a["name"]):
            fh.write("{}  {}\n".format(asset["sha256"], asset["name"]))

    manifest = {
        "version": args.version,
        "tag": "pakehub-{}".format(args.version),
        "repository": args.repo,
        "commit": args.commit,
        "generatedAt": args.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expected": len(expected),
        "published": len(published),
        "missingCount": len(missing),
        "assets": published,
        "missing": missing,
    }
    (assets_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    write_github_output(args.github_output, len(published), len(expected), missing)
    write_summary(Path(args.summary) if args.summary else None,
                  len(published), len(expected), missing)

    if not published:
        print("❌ Nenhum asset foi gerado nesta execução; a release não será publicada.", file=sys.stderr)
        return 1

    print("✅ {} de {} assets preparados ({} indisponíveis).".format(
        len(published), len(expected), len(missing)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
