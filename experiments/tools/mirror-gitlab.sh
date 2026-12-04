#!/bin/sh
# Refresh the single-commit GitLab snapshot and push it.
#
# The corporate GitLab pre-receive hook rejects any commit without a
# "TicketNo:" / "Description:" trailer, and this fork carries 400+ upstream
# commits that cannot be rewritten without detaching it from FoloToy. The
# protected default branch also forbids force pushes, so the GitLab mirror is
# one orphan commit that holds the complete tree.
#
# Usage: sh experiments/tools/mirror-gitlab.sh [source-branch]
#   TICKET_NO   ticket number for the snapshot commit (default AR10ECEQD)
#
# Requires: a clean working tree, a "gitlab" remote, and the snapshot branch
# (created on first run). Restores your original branch on exit.
set -eu

repo_root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo_root"

source_branch=${1:-main}
snapshot_branch=gitlab-snapshot
ticket=${TICKET_NO:-AR10ECEQD}

if [ -n "$(git status --porcelain)" ]; then
    echo "error: working tree is dirty; commit or stash first" >&2
    exit 1
fi

if ! git remote get-url gitlab >/dev/null 2>&1; then
    echo "error: no 'gitlab' remote configured" >&2
    exit 1
fi

current_branch=$(git rev-parse --abbrev-ref HEAD)
restore_branch() {
    git checkout --quiet "$current_branch" >/dev/null 2>&1 || true
}
trap restore_branch EXIT INT TERM

if git show-ref --verify --quiet "refs/heads/$snapshot_branch"; then
    git checkout --quiet "$snapshot_branch"
else
    echo "creating orphan branch $snapshot_branch"
    git checkout --quiet --orphan "$snapshot_branch"
fi

# Replace the snapshot tree (and working tree) with the source branch verbatim.
git read-tree -u --reset "$source_branch"

if git diff --cached --quiet; then
    echo "snapshot already matches $source_branch; nothing to push"
    exit 0
fi

stamp=$(date -u +%Y-%m-%dT%H:%M:%SZ)
message=$(printf 'TicketNo: %s\nDescription: ai-passport snapshot of %s at %s' \
    "$ticket" "$source_branch" "$stamp")
git commit --quiet -m "$message"

echo "snapshot commit: $(git rev-parse --short HEAD) ($(git ls-tree -r --name-only HEAD | wc -l) files)"
git push gitlab "$snapshot_branch:main"
echo "pushed to gitlab:main"
