#!/usr/bin/env bash
set -euo pipefail

# Usage: scripts/next-version.sh [patch|minor|major]
# Returns the next version for prefix "pakehub" (default bump: patch).
# The current release line has a floor of 1.3.0: even with the last tag
# pakehub-1.2.2, the next version is 1.3.0. After pakehub-1.3.0 exists,
# patch -> 1.3.1, minor -> 1.4.0 and major -> 2.0.0.

PREFIX="pakehub"
MIN_MAJOR=1
MIN_MINOR=3
MIN_PATCH=0

BUMP="${1:-patch}"
case "$BUMP" in
  patch|minor|major) ;;
  *)
    echo "Invalid bump type: '$BUMP' (expected patch, minor or major)" >&2
    exit 1
    ;;
esac

# Fetch tags once (best effort: local tests may have no remote).
git fetch --tags origin --force >/dev/null 2>&1 || true

LATEST_TAG=$(git tag -l "${PREFIX}-[0-9]*" --sort=v:refname | tail -1 || echo "")

if [ -z "$LATEST_TAG" ]; then
  echo "${MIN_MAJOR}.${MIN_MINOR}.${MIN_PATCH}"
else
  VERSION=${LATEST_TAG#${PREFIX}-}
  IFS='.' read -r major minor patch <<< "$VERSION"
  if [ -z "$patch" ]; then patch=0; fi
  case "$BUMP" in
    major)
      major=$((major + 1))
      minor=0
      patch=0
      ;;
    minor)
      minor=$((minor + 1))
      patch=0
      ;;
    patch)
      patch=$((patch + 1))
      ;;
  esac
  if (( major < MIN_MAJOR || (major == MIN_MAJOR && minor < MIN_MINOR) )); then
    echo "${MIN_MAJOR}.${MIN_MINOR}.${MIN_PATCH}"
  else
    echo "${major}.${minor}.${patch}"
  fi
fi
