#!/usr/bin/env bash
set -euo pipefail

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_ROOT="${SKILL_ROOT}/assets/official-validator"
RUNTIME_DIR="${INSTALL_ROOT}/runtime"
SRC_DIR="${INSTALL_ROOT}/build-src"
WRAPPER_PATH="${INSTALL_ROOT}/validate-sysml"

DEFAULT_REPO_URL="https://github.com/LnYo-Cly/sysmlv2-validator"
DEFAULT_REPO_REF="1138118afd771d566723c4cd5706a686a6b027fc"
REPO_URL="${SYSML_V2_VALIDATOR_REPO:-${DEFAULT_REPO_URL}}"
REPO_REF="${SYSML_V2_VALIDATOR_REF:-${DEFAULT_REPO_REF}}"
BACKUP_KEEP="${SYSML_V2_VALIDATOR_BACKUP_KEEP:-1}"
KEEP_BUILD_SRC="${SYSML_V2_KEEP_BUILD_SRC:-0}"

if ! [[ "${BACKUP_KEEP}" =~ ^[0-9]+$ ]]; then
  echo "Warning: SYSML_V2_VALIDATOR_BACKUP_KEEP='${BACKUP_KEEP}' is invalid. Falling back to 1." >&2
  BACKUP_KEEP=1
fi

if ! [[ "${KEEP_BUILD_SRC}" =~ ^[01]$ ]]; then
  echo "Warning: SYSML_V2_KEEP_BUILD_SRC='${KEEP_BUILD_SRC}' is invalid. Falling back to 0." >&2
  KEEP_BUILD_SRC=0
fi

if ! command -v git >/dev/null 2>&1; then
  echo "Error: git is required." >&2
  exit 1
fi

resolve_java() {
  if [[ -n "${JAVA_HOME:-}" && -x "${JAVA_HOME}/bin/java" ]]; then
    printf '%s\n' "${JAVA_HOME}/bin/java"
    return 0
  fi
  if command -v java >/dev/null 2>&1; then
    command -v java
    return 0
  fi
  if [[ -x "${HOME}/.local/tools/jdk-21/bin/java" ]]; then
    printf '%s\n' "${HOME}/.local/tools/jdk-21/bin/java"
    return 0
  fi
  return 1
}

resolve_maven() {
  if command -v mvn >/dev/null 2>&1; then
    command -v mvn
    return 0
  fi
  if [[ -x "${HOME}/.local/tools/apache-maven-3.9.9/bin/mvn" ]]; then
    printf '%s\n' "${HOME}/.local/tools/apache-maven-3.9.9/bin/mvn"
    return 0
  fi
  return 1
}

prune_backups() {
  local parent_dir="$1"
  local name_prefix="$2"
  local -a backups=()

  mapfile -t backups < <(find "${parent_dir}" -mindepth 1 -maxdepth 1 -type d -name "${name_prefix}.bak.*" -printf '%f\n' | sort -r)

  if [[ "${#backups[@]}" -eq 0 ]]; then
    return 0
  fi

  if [[ "${BACKUP_KEEP}" -eq 0 ]]; then
    for backup in "${backups[@]}"; do
      rm -rf "${parent_dir}/${backup}"
    done
    return 0
  fi

  local idx=0
  for backup in "${backups[@]}"; do
    idx=$((idx + 1))
    if [[ "${idx}" -gt "${BACKUP_KEEP}" ]]; then
      rm -rf "${parent_dir}/${backup}"
    fi
  done
}

backup_dir_if_exists() {
  local target_dir="$1"
  if [[ -d "${target_dir}" ]]; then
    mv "${target_dir}" "${target_dir}.bak.$(date +%s)"
    prune_backups "$(dirname "${target_dir}")" "$(basename "${target_dir}")"
  fi
}

cleanup_build_source_if_needed() {
  if [[ "${KEEP_BUILD_SRC}" -eq 1 ]]; then
    return 0
  fi

  if [[ -d "${SRC_DIR}" ]]; then
    if ! rm -rf "${SRC_DIR}"; then
      echo "Warning: failed to remove build source directory: ${SRC_DIR}" >&2
    fi
  fi
}

fetch_source_ref() {
  if ! git -C "${SRC_DIR}" fetch --depth 1 origin "${REPO_REF}"; then
    git -C "${SRC_DIR}" fetch origin "${REPO_REF}"
  fi

  git -C "${SRC_DIR}" checkout --detach FETCH_HEAD
  git -C "${SRC_DIR}" reset --hard FETCH_HEAD
}

if ! JAVA_BIN="$(resolve_java)"; then
  echo "Error: Java 21+ is required for runtime refresh." >&2
  exit 1
fi

JAVA_MAJOR="$(${JAVA_BIN} -version 2>&1 | awk -F'[".]' '/version/ {print $2; exit}')"
if [[ -z "${JAVA_MAJOR}" || ! "${JAVA_MAJOR}" =~ ^[0-9]+$ || "${JAVA_MAJOR}" -lt 21 ]]; then
  echo "Error: Java 21+ is required; found '${JAVA_MAJOR:-unknown}'." >&2
  exit 1
fi

if ! MVN_BIN="$(resolve_maven)"; then
  echo "Error: Maven is required for runtime refresh." >&2
  exit 1
fi

export JAVA_HOME="$(cd "$(dirname "${JAVA_BIN}")/.." && pwd)"
export PATH="$(dirname "${MVN_BIN}"):${JAVA_HOME}/bin:${PATH}"

mkdir -p "${INSTALL_ROOT}" "${RUNTIME_DIR}"

echo "Refreshing source from ${REPO_URL} @ ${REPO_REF}"
if [[ -d "${SRC_DIR}/.git" ]]; then
  git -C "${SRC_DIR}" remote set-url origin "${REPO_URL}"
  fetch_source_ref
else
  if [[ -e "${SRC_DIR}" ]]; then
    backup_dir_if_exists "${SRC_DIR}"
  fi
  git clone --depth 1 "${REPO_URL}" "${SRC_DIR}"
  fetch_source_ref
fi

echo "Building validator runtime..."
(
  cd "${SRC_DIR}"
  "${MVN_BIN}" -U -q initialize
  "${MVN_BIN}" -U -q package
)

JAR_SRC="$(find "${SRC_DIR}/target" -maxdepth 1 -type f -name 'sysmlv2-validator*.jar' ! -name 'original-*' | sort | tail -n1)"
LIB_SRC="${SRC_DIR}/target/sysml-download/sysml/sysml.library"

if [[ -z "${JAR_SRC}" || ! -f "${JAR_SRC}" ]]; then
  echo "Error: built jar not found under ${SRC_DIR}/target" >&2
  exit 1
fi

if [[ ! -d "${LIB_SRC}" ]]; then
  echo "Error: built sysml.library not found at ${LIB_SRC}" >&2
  exit 1
fi

install -m 0644 "${JAR_SRC}" "${RUNTIME_DIR}/sysmlv2-validator.jar"
backup_dir_if_exists "${RUNTIME_DIR}/sysml.library"
cp -a "${LIB_SRC}" "${RUNTIME_DIR}/sysml.library"

cat > "${WRAPPER_PATH}" <<'WRAP'
#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="${SCRIPT_DIR}/runtime"
JAR="${RUNTIME_DIR}/sysmlv2-validator.jar"
SYSML_LIBRARY="${RUNTIME_DIR}/sysml.library"

if [[ ! -f "${JAR}" ]]; then
  echo "Error: validator jar not found: ${JAR}" >&2
  exit 1
fi

if [[ ! -d "${SYSML_LIBRARY}" ]]; then
  echo "Error: sysml library not found: ${SYSML_LIBRARY}" >&2
  exit 1
fi

if [[ -n "${JAVA_HOME:-}" && -x "${JAVA_HOME}/bin/java" ]]; then
  JAVA_BIN="${JAVA_HOME}/bin/java"
elif command -v java >/dev/null 2>&1; then
  JAVA_BIN="$(command -v java)"
elif [[ -x "${HOME}/.local/tools/jdk-21/bin/java" ]]; then
  JAVA_BIN="${HOME}/.local/tools/jdk-21/bin/java"
else
  echo "Error: Java 21+ is required to run validator." >&2
  exit 1
fi

JAVA_MAJOR="$(${JAVA_BIN} -version 2>&1 | awk -F'[".]' '/version/ {print $2; exit}')"
if [[ -z "${JAVA_MAJOR}" || ! "${JAVA_MAJOR}" =~ ^[0-9]+$ || "${JAVA_MAJOR}" -lt 21 ]]; then
  echo "Error: Java 21+ is required; found '${JAVA_MAJOR:-unknown}'." >&2
  exit 1
fi

exec "${JAVA_BIN}" -Dsysml.library="${SYSML_LIBRARY}" -jar "${JAR}" "$@"
WRAP
chmod +x "${WRAPPER_PATH}"

cleanup_build_source_if_needed

echo "Runtime refreshed."
echo "Command: ${WRAPPER_PATH}"
echo "Jar: ${RUNTIME_DIR}/sysmlv2-validator.jar"
echo "Library: ${RUNTIME_DIR}/sysml.library"
echo "Pinned source default: ${DEFAULT_REPO_URL} @ ${DEFAULT_REPO_REF}"
echo "Override repo/ref: SYSML_V2_VALIDATOR_REPO / SYSML_V2_VALIDATOR_REF"
echo "Backup retention: SYSML_V2_VALIDATOR_BACKUP_KEEP=${BACKUP_KEEP}"
echo "Keep build source: SYSML_V2_KEEP_BUILD_SRC=${KEEP_BUILD_SRC}"
echo "Optional override: export SYSML_V2_VALIDATE_CMD='${WRAPPER_PATH}'"
