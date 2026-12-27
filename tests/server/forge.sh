#!/usr/bin/env bash
# The machine's stand-in for GitHub, run as root inside the machine. It serves one repository
# over the Git protocol on 127.0.0.1 (git daemon, as its own user), so that the server clones and
# fetches over the network as it does from GitHub, and holds the releases made by releases.sh in
# a separate repository until they are published.
#
#   forge.sh setup BUNDLE    create both repositories and start the service
#   forge.sh publish NAME [REPOSITORY]
#                            publish a release of releases.sh (r1n, r2, ...) as the pipeline
#                            does: main moves to the commit and the release job's planner
#                            (ops/cave_ops/commands/_releases.py, of the commit under test)
#                            names its tag; prints the tag. In cave_system.git, or in
#                            REPOSITORY (published.git, below)
#   forge.sh published TAG COMMIT
#                            a second served repository, published.git, whose main is COMMIT
#                            with the tag TAG: a release published on GitHub, an ancestor of
#                            the commit under test (so its objects are in the bundle), for the
#                            parts from-release and from-older-release, which install it and
#                            update from it; it replaces an earlier published.git
#
# The URL to clone is git://127.0.0.1/cave_system.git (or git://127.0.0.1/published.git).

set -euo pipefail

FORGE=/srv/forge
SERVED=${FORGE}/cave_system.git
PUBLISHED=${FORGE}/published.git
STAGING=${FORGE}/staging.git
PLANNER=${FORGE}/planner

as_forge() {
  runuser -u forge -- "$@"
}

# serve REPOSITORY...: (re)start the service with these repositories, and wait until each answers.
serve() {
  local repository
  cat > /etc/systemd/system/forge.service << UNIT
[Unit]
Description=The rehearsal's stand-in for GitHub: $* over git://127.0.0.1
After=network.target

[Service]
User=forge
ExecStart=/usr/bin/git daemon --reuseaddr --export-all --listen=127.0.0.1 --base-path=${FORGE} $*

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable --quiet forge.service
  systemctl restart forge.service
  for repository in "$@"; do
    for _ in $(seq 50); do
      git ls-remote "git://127.0.0.1/${repository##*/}" > /dev/null 2>&1 && continue 2
      sleep 0.2
    done
    echo "the forge does not answer for ${repository}" >&2
    exit 1
  done
}

case $1 in
  setup)
    id -u forge > /dev/null 2>&1 ||
      useradd --system --home-dir "${FORGE}" --create-home --shell /usr/sbin/nologin forge
    install -m 0644 "$2" "${FORGE}/releases.bundle"
    as_forge git init --quiet --bare --initial-branch=main "${SERVED}"
    as_forge git init --quiet --bare --initial-branch=main "${STAGING}"
    as_forge git -C "${STAGING}" fetch --quiet "${FORGE}/releases.bundle" \
      'refs/rehearsal/*:refs/rehearsal/*'
    as_forge mkdir -p "${PLANNER}"
    as_forge git -C "${STAGING}" archive refs/rehearsal/r1 ops | as_forge tar -x -C "${PLANNER}"
    serve "${SERVED}"
    ;;
  publish)
    repository=${FORGE}/${3:-cave_system.git}
    commit=$(as_forge git -C "${STAGING}" rev-parse --verify "refs/rehearsal/$2^{commit}")
    as_forge git -C "${STAGING}" push --quiet "${repository}" "${commit}:refs/heads/main"
    plan=$(cd "${repository}" && as_forge env PYTHONPATH="${PLANNER}/ops" python3 -m \
      cave_ops.commands._releases plan --head "${commit}" --date "$(date -u +%F)")
    tag=$(sed -n 's/^tag=//p' <<< "${plan}")
    if [ -z "${tag}" ]; then
      echo "the planner creates no release: ${plan}" >&2
      exit 1
    fi
    as_forge git -C "${repository}" tag "${tag}" "${commit}"
    echo "${tag}"
    ;;
  published)
    tag=$2
    commit=$(as_forge git -C "${STAGING}" rev-parse --verify "$3^{commit}")
    # Anew each time: a second release may be older than the first, which a push would refuse.
    rm -rf "${PUBLISHED}"
    as_forge git init --quiet --bare --initial-branch=main "${PUBLISHED}"
    as_forge git -C "${STAGING}" push --quiet "${PUBLISHED}" "${commit}:refs/heads/main"
    as_forge git -C "${PUBLISHED}" tag "${tag}" "${commit}"
    serve "${SERVED}" "${PUBLISHED}"
    ;;
  *)
    echo "usage: forge.sh setup BUNDLE | publish NAME [REPOSITORY] | published TAG COMMIT" >&2
    exit 2
    ;;
esac
