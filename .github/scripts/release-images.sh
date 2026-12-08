#!/usr/bin/env bash
# Shared registry checks for versioned release images and stable aliases.
set -euo pipefail

readonly REVISION_LABEL="org.opencontainers.image.revision"
TEMP_FILES=()

new_temp_file() {
  TEMP_FILE=$(mktemp)
  TEMP_FILES+=("$TEMP_FILE")
}

cleanup_temp_files() {
  if ((${#TEMP_FILES[@]})); then
    rm -f -- "${TEMP_FILES[@]}"
  fi
}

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
    '[.manifest.manifests[] | select(.platform.os == "linux" and .platform.architecture == $arch) | .digest] |
      if length == 1 then .[0] else error("architecture missing or ambiguous") end' \
    "$manifest_file"
}

manifest_for() {
  local image="$1"
  local version="$2"
  local output_file="$3"

  docker buildx imagetools inspect --format '{{json .}}' \
    "${image}:${version}" > "$output_file"
}

image_digest() {
  local manifest_file="$1"
  local digest

  digest=$(jq -er '.manifest.digest' "$manifest_file")
  if [[ ! "$digest" =~ ^sha256:[a-f0-9]{64}$ ]]; then
    echo "Invalid image index digest: ${digest}" >&2
    return 1
  fi
  printf '%s\n' "$digest"
}

verify_image_revision() {
  local image_ref="$1"
  local docker_arch="$2"
  local expected_revision="$3"
  local actual_revision

  docker pull --platform "linux/${docker_arch}" "$image_ref"
  actual_revision=$(docker image inspect \
    --format "{{ index .Config.Labels \"${REVISION_LABEL}\" }}" \
    "$image_ref")
  if [[ "$actual_revision" != "$expected_revision" ]]; then
    echo "Image ${image_ref} has unexpected source revision '${actual_revision}'" >&2
    return 1
  fi
}

compare_manifest_architecture() {
  local generic_manifest="$1"
  local source_manifest="$2"
  local architecture="$3"
  local context="$4"
  local expected_digest
  local actual_digest

  expected_digest=$(platform_digest "$source_manifest" "$architecture")
  actual_digest=$(platform_digest "$generic_manifest" "$architecture")
  if [[ "$actual_digest" != "$expected_digest" ]]; then
    echo "$context does not match the verified linux/${architecture} image" >&2
    return 1
  fi
  printf '%s\n' "$expected_digest"
}

promote_architecture_alias() {
  local image="$1"
  local digest="$2"
  local architecture="$3"
  local expected_revision="$4"
  local source_manifest
  local latest_manifest
  local source_layout
  local latest_layout

  new_temp_file
  source_manifest=$TEMP_FILE
  docker buildx imagetools inspect --format '{{json .}}' \
    "${image}@${digest}" > "$source_manifest"
  if [[ "$(image_digest "$source_manifest")" != "$digest" ]]; then
    echo "Could not resolve verified ${image} index by digest" >&2
    return 1
  fi

  docker buildx imagetools create --tag "${image}:latest" "${image}@${digest}"
  verify_image_revision "${image}@${digest}" "$architecture" "$expected_revision"
  new_temp_file
  latest_manifest=$TEMP_FILE
  manifest_for "$image" latest "$latest_manifest"
  source_layout=$(jq -cS '.manifest | del(.digest, .size)' "$source_manifest")
  latest_layout=$(jq -cS '.manifest | del(.digest, .size)' "$latest_manifest")
  if [[ "$latest_layout" != "$source_layout" ]]; then
    echo "Promoted ${image}:latest does not preserve verified index descriptors and annotations" >&2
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
  new_temp_file
  inspect_error=$TEMP_FILE
  if docker buildx imagetools inspect "${image}:${version}" >/dev/null 2>"$inspect_error"; then
    verify_image_revision "${image}:${version}" "$docker_arch" "$expected_revision"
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
  local architecture

  generic_image=$(generic_image_name "$owner" "$image_name")
  new_temp_file
  inspect_error=$TEMP_FILE
  new_temp_file
  generic_manifest=$TEMP_FILE
  if ! docker buildx imagetools inspect --format '{{json .}}' \
    "${generic_image}:${version}" >"$generic_manifest" 2>"$inspect_error"; then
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
    new_temp_file
    arch_manifest=$TEMP_FILE
    manifest_for "$(arch_image_name "$owner" "$image_name" "$architecture")" \
      "$version" "$arch_manifest"
    compare_manifest_architecture "$generic_manifest" "$arch_manifest" \
      "$architecture" "Existing ${generic_image}:${version}" >/dev/null
    rm -f "$arch_manifest"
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
  local architecture
  local docker_arch
  local source_image
  local source_index_digest
  local generic_index_digest

  generic_image=$(generic_image_name "$owner" "$image_name")
  new_temp_file
  generic_manifest=$TEMP_FILE
  manifest_for "$generic_image" "$version" "$generic_manifest"
  generic_index_digest=$(image_digest "$generic_manifest")

  for architecture in amd64 arm64; do
    docker_arch=$(platform_name "$architecture")
    source_image=$(arch_image_name "$owner" "$image_name" "$architecture")
    new_temp_file
    arch_manifest=$TEMP_FILE
    manifest_for "$source_image" "$version" "$arch_manifest"
    source_index_digest=$(image_digest "$arch_manifest")
    expected_digest=$(compare_manifest_architecture "$generic_manifest" "$arch_manifest" \
      "$architecture" "Versioned ${generic_image}:${version}")
    rm -f "$arch_manifest"
    verify_image_revision "${source_image}@${expected_digest}" "$docker_arch" "$expected_revision"
    write_output "${architecture}_digest" "$source_index_digest"
  done
  write_output index_digest "$generic_index_digest"
  rm -f "$generic_manifest"
}

promote_stable_latest() {
  local owner="$1"
  local image_name="$2"
  local expected_revision="$3"
  local amd64_digest="$4"
  local arm64_digest="$5"
  local index_digest="$6"
  local generic_image
  local amd64_image
  local arm64_image
  local expected_digest
  local verified_manifest
  local latest_manifest
  local verified_layout
  local latest_layout

  generic_image=$(generic_image_name "$owner" "$image_name")
  amd64_image=$(arch_image_name "$owner" "$image_name" amd64)
  arm64_image=$(arch_image_name "$owner" "$image_name" arm64)
  for expected_digest in "$amd64_digest" "$arm64_digest" "$index_digest"; do
    if [[ ! "$expected_digest" =~ ^sha256:[a-f0-9]{64}$ ]]; then
      echo "Invalid verified image digest: ${expected_digest}" >&2
      return 1
    fi
  done

  new_temp_file
  verified_manifest=$TEMP_FILE
  docker buildx imagetools inspect --format '{{json .}}' \
    "${generic_image}@${index_digest}" > "$verified_manifest"
  if [[ "$(image_digest "$verified_manifest")" != "$index_digest" ]]; then
    echo "Could not resolve the verified generic image index by digest" >&2
    return 1
  fi

  promote_architecture_alias "$amd64_image" "$amd64_digest" amd64 "$expected_revision"
  promote_architecture_alias "$arm64_image" "$arm64_digest" arm64 "$expected_revision"
  docker buildx imagetools create --tag "${generic_image}:latest" \
    "${generic_image}@${index_digest}"
  new_temp_file
  latest_manifest=$TEMP_FILE
  manifest_for "$generic_image" latest "$latest_manifest"
  verified_layout=$(jq -cS '.manifest | del(.digest, .size)' "$verified_manifest")
  latest_layout=$(jq -cS '.manifest | del(.digest, .size)' "$latest_manifest")
  if [[ "$latest_layout" != "$verified_layout" ]]; then
    echo "Promoted generic latest does not preserve the verified index descriptors and annotations" >&2
    return 1
  fi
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
  trap cleanup_temp_files EXIT
  main "$@"
fi
