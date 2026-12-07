#!/usr/bin/env bash
# Fails unless every container that runs, and every image the job pulled or built, is built for
# the processor of the machine itself. The e2e job runs it while each stack runs, on x86-64 and on
# ARM64 (work package 20). Usage, from anywhere:
#
#   tests/e2e/check-processor.sh [IMAGES_BEFORE]
#
# IMAGES_BEFORE is a file with the IDs of the images the machine had before the job began
# (`docker image ls --quiet --no-trunc`). They are listed but not checked: GitHub's runner images
# bring images of their own, among them some for another processor than the runner's.
#
# A line in the log is not enough: Docker pulls an image of another processor with only a
# warning, and runs it emulated if the machine has an emulator registered. So two things are
# asked for every running container: the processor its image says it is built for, and what
# `uname -m` says inside it, which is the emulated processor when it runs emulated. Images are
# asked too, because a one-off container (`docker compose run`, `docker run --rm`) is gone by now,
# while its image is still there. A container whose image has no `uname` fails the check, as one
# that "runs as unknown": none of today's images lacks it, and a correct image without it would
# need another way to look inside, not a pass.
set -euo pipefail

before=${1:-/dev/null}

machine=$(uname -m)
case "${machine}" in
  x86_64) expected=amd64 ;;
  aarch64) expected=arm64 ;;
  *)
    echo "::error::this script knows no image processor for the machine ${machine}"
    exit 1
    ;;
esac
echo "The machine: ${machine}, so every image must be ${expected}."

failed=0

containers=$(docker ps --quiet)
if [ -z "${containers}" ]; then
  echo "No container is running."
fi
for id in ${containers}; do
  name=$(docker inspect --format '{{.Name}}' "${id}")
  name=${name#/}
  image=$(docker inspect --format '{{.Config.Image}}' "${id}")
  built_for=$(docker image inspect --format '{{.Architecture}}' "$(docker inspect --format '{{.Image}}' "${id}")")
  inside=$(docker exec "${id}" uname -m 2>&1) || inside="unknown (uname -m failed: ${inside})"
  printf 'container %-28s image %-60s built for %-7s runs as %s\n' "${name}" "${image}" "${built_for}" "${inside}"
  if [ "${built_for}" != "${expected}" ]; then
    echo "::error::container ${name} runs ${image}, which is built for ${built_for}, not ${expected}"
    failed=1
  fi
  if [ "${inside}" != "${machine}" ]; then
    echo "::error::container ${name} runs as ${inside}, not ${machine}: it is emulated or does not run"
    failed=1
  fi
done

images=$(docker image ls --quiet --no-trunc | sort -u)
if [ -z "${images}" ]; then
  echo "::error::there is no image on the machine; this check would pass without looking"
  exit 1
fi
checked=0
for id in ${images}; do
  built_for=$(docker image inspect --format '{{.Architecture}}' "${id}")
  names=$(docker image inspect --format '{{join .RepoTags ", "}}{{if not .RepoTags}}{{join .RepoDigests ", "}}{{end}}' "${id}")
  if grep -qxF "${id}" "${before}"; then
    printf 'image %-80s built for %-7s (the runner had it before the job: not checked)\n' "${names:-${id}}" "${built_for}"
    continue
  fi
  checked=$((checked + 1))
  printf 'image %-80s built for %s\n' "${names:-${id}}" "${built_for}"
  if [ "${built_for}" != "${expected}" ]; then
    echo "::error::image ${names:-${id}} is built for ${built_for}, not ${expected}"
    failed=1
  fi
done

if [ "${checked}" -eq 0 ]; then
  echo "::error::no image of this job is on the machine; this check would pass without looking"
  exit 1
fi
if [ "${failed}" -ne 0 ]; then
  exit 1
fi
echo "Every running container and every image of this job is ${expected}."
