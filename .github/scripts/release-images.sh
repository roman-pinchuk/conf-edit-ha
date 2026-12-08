#!/usr/bin/env bash
# Shared registry checks for versioned release images and stable aliases.
set -euo pipefail

readonly REVISION_LABEL="org.opencontainers.image.revision"

usage() {
  echo "Usage: $0 {check-architecture|check-manifest|verify-manifest|promote-latest} ..." >&2
  exit 2
}

write_output() {
  local name="$1"
  local value="$2"

  if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    echo "$name=$value" >> "$GITHUB_OUTPUT"
  else
    echo "$name=$value"
  fi
}

missing_registry_tag() {
  grep -Eqi 'not found|manifest unknown|name unknown' "$1"
}

platform_name() {
  case "$1" in
    amd64) echo "amd64" ;;
    aarch64|arm64) echo "arm64" ;;
    *) echo "Unsupported Home Assistant architecture: $1" >&2; return 2 ;;
  esac
}

arch_image_name() {
  local owner="$1"
  local image_name="$2"
  local docker_arch="$3"

  if [[ "$docker_arch" == "arm64" ]]; then
    docker_arch="aarch64"
  fi
  echo "ghcr.io/${owner}/${docker_arch}-${image_name}"
}

generic_image_name() {
  echo "ghcr.io/$1/$2"
}

platform_digest() {
  local manifest_file="$1"
  local architecture="$2"

  jq -er --arg arch "$architecture" \
    '[.manifests[] | select(.platform.os == "linux" and .platform.architecture == $arch) | .digest] |
      if length == 1 then .[0] else error("architecture missing or ambiguous") end' \
    "$manifest_file"
}

manifest_for() {
  local image="$1"
  local version="$2"
  local output_file="$3"

  docker buildx imagetools inspect --raw "${image}:${version}" > "$output_file"
}

verify_architecture_revision() {
  local image="$1"
  local version="$2"
  local docker_arch="$3"
  local expected_revision="$4"
  local actual_revision

  docker pull --platform "linux/${docker_arch}" "${image}:${version}"
  actual_revision=$(docker image inspect \
    --format "{{ index .Config.Labels \"${REVISION_LABEL}\" }}" \
    "${image}:${version}")
  if [[ "$actual_revision" != "$expected_revision" ]]; then
    echo "Image ${image}:${version} has unexpected source revision '${actual_revision}'" >&2
    return 1
  fi
}

check_architecture_image() {
  local image="$1"
  local version="$2"
  local architecture="$3"
  local expected_revision="$4"
  local docker_arch
  local inspect_error

  docker_arch=$(platform_name "$architecture")
  inspect_error=$(mktemp)
  if docker buildx imagetools inspect "${image}:${version}" >/dev/null 2>"$inspect_error"; then
    verify_architecture_revision "$image" "$version" "$docker_arch" "$expected_revision"
    write_output build false
  elif missing_registry_tag "$inspect_error"; then
    write_output build true
  else
    cat "$inspect_error" >&2
    rm -f "$inspect_error"
    echo "Could not determine whether the versioned image exists" >&2
    return 1
  fi
  rm -f "$inspect_error"
}

check_versioned_manifest() {
  local owner="$1"
  local image_name="$2"
  local version="$3"
  local generic_image
  local inspect_error
  local generic_manifest
  local arch_manifest
  local expected_digest
  local actual_digest
  local architecture
  local docker_arch

  generic_image=$(generic_image_name "$owner" "$image_name")
  inspect_error=$(mktemp)
  generic_manifest=$(mktemp)
  if ! docker buildx imagetools inspect --raw "${generic_image}:${version}" \
    >"$generic_manifest" 2>"$inspect_error"; then
    if missing_registry_tag "$inspect_error"; then
      write_output publish true
      rm -f "$inspect_error" "$generic_manifest"
      return 0
    fi
    cat "$inspect_error" >&2
    rm -f "$inspect_error" "$generic_manifest"
    echo "Could not determine whether the versioned manifest exists" >&2
    return 1
  fi

  for architecture in amd64 arm64; do
    docker_arch=$(platform_name "$architecture")
    arch_manifest=$(mktemp)
    manifest_for "$(arch_image_name "$owner" "$image_name" "$architecture")" \
      "$version" "$arch_manifest"
    expected_digest=$(platform_digest "$arch_manifest" "$architecture")
    actual_digest=$(platform_digest "$generic_manifest" "$architecture")
    rm -f "$arch_manifest"
    if [[ "$actual_digest" != "$expected_digest" ]]; then
      rm -f "$inspect_error" "$generic_manifest"
      echo "Existing ${generic_image}:${version} does not match the verified linux/${architecture} image" >&2
      return 1
    fi
  done

  write_output publish false
  rm -f "$inspect_error" "$generic_manifest"
}

verify_versioned_manifest() {
  local owner="$1"
  local image_name="$2"
  local version="$3"
  local expected_revision="$4"
  local generic_image
  local generic_manifest
  local arch_manifest
  local expected_digest
  local actual_digest
  local architecture
  local docker_arch
  local source_image

  generic_image=$(generic_image_name "$owner" "$image_name")
  generic_manifest=$(mktemp)
  manifest_for "$generic_image" "$version" "$generic_manifest"

  for architecture in amd64 arm64; do
    docker_arch=$(platform_name "$architecture")
    source_image=$(arch_image_name "$owner" "$image_name" "$architecture")
    arch_manifest=$(mktemp)
    manifest_for "$source_image" "$version" "$arch_manifest"
    expected_digest=$(platform_digest "$arch_manifest" "$architecture")
    actual_digest=$(platform_digest "$generic_manifest" "$architecture")
    rm -f "$arch_manifest"
    if [[ "$actual_digest" != "$expected_digest" ]]; then
      rm -f "$generic_manifest"
      echo "Manifest digest mismatch for linux/${architecture}" >&2
      return 1
    fi
    verify_architecture_revision "$source_image" "$version" "$docker_arch" "$expected_revision"
  done
  rm -f "$generic_manifest"
}

promote_stable_latest() {
  local owner="$1"
  local image_name="$2"
  local version="$3"
  local expected_revision="$4"
  local generic_image
  local amd64_image
  local arm64_image
  local arch
  local source_image
  local version_manifest
  local latest_manifest

  generic_image=$(generic_image_name "$owner" "$image_name")
  amd64_image=$(arch_image_name "$owner" "$image_name" amd64)
  arm64_image=$(arch_image_name "$owner" "$image_name" arm64)

  docker buildx imagetools create --tag "${amd64_image}:latest" "${amd64_image}:${version}"
  verify_architecture_revision "$amd64_image" latest amd64 "$expected_revision"
  docker buildx imagetools create --tag "${arm64_image}:latest" "${arm64_image}:${version}"
  verify_architecture_revision "$arm64_image" latest arm64 "$expected_revision"
  docker buildx imagetools create --tag "${generic_image}:latest" \
    "${amd64_image}:${version}" "${arm64_image}:${version}"

  version_manifest=$(mktemp)
  latest_manifest=$(mktemp)
  manifest_for "$generic_image" "$version" "$version_manifest"
  manifest_for "$generic_image" latest "$latest_manifest"
  for arch in amd64 arm64; do
    if [[ "$(platform_digest "$version_manifest" "$arch")" != "$(platform_digest "$latest_manifest" "$arch")" ]]; then
      rm -f "$version_manifest" "$latest_manifest"
      echo "Promoted generic latest does not match verified linux/${arch}" >&2
      return 1
    fi
  done
  rm -f "$version_manifest" "$latest_manifest"
}

main() {
  local operation="${1:-}"
  shift || true

  case "$operation" in
    check-architecture) check_architecture_image "$@" ;;
    check-manifest) check_versioned_manifest "$@" ;;
    verify-manifest) verify_versioned_manifest "$@" ;;
    promote-latest) promote_stable_latest "$@" ;;
    *) usage ;;
  esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
