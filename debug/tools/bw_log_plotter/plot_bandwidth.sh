#!/bin/bash
# -----------------------------------------------------------------------------
# Interactive helper to plot FIO logs (bandwidth / iops / latency)
# -----------------------------------------------------------------------------
set -euo pipefail
shopt -s nocasematch
trap 'shopt -u nocasematch' EXIT

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
RESULTS_ROOT="${PROJECT_ROOT}/results"
PLOTTER_SCRIPT="${SCRIPT_DIR}/bw_log_plotter.py"
PYTHON_BIN="$(command -v python3 || command -v python || true)"

# Data containers
LOG_PATHS=()
LOG_STAGE=()
LOG_STAGE_KEY=()
LOG_METRIC=()
LOG_DEVICE=()
LOG_TEST=()
LOG_TEST_LABEL=()
LOG_BLOCK=()

info()  { echo "[INFO] $1"; }
warn()  { echo "[WARN] $1"; }
error() { echo "[ERROR] $1" >&2; }

check_prereqs() {
  if [[ -z "${PYTHON_BIN}" ]]; then
    error "python3/python not found. Please install Python."
    exit 1
  fi
  if [[ ! -f "${PLOTTER_SCRIPT}" ]]; then
    error "bw_log_plotter.py is missing (expected at ${PLOTTER_SCRIPT})."
    exit 1
  fi
}

pick_result_folder() {
  info "Scanning ${RESULTS_ROOT} for Bandwidth_TestResults..."
  mapfile -t RESULT_DIRS < <(find "${RESULTS_ROOT}" -type d -name '*Bandwidth_TestResults' | sort)

  if [[ ${#RESULT_DIRS[@]} -eq 0 ]]; then
    error "No Bandwidth_TestResults directory found under ${RESULTS_ROOT}."
    exit 1
  fi

  echo -e "\n================ Available Result Folders ================"
  local idx
  for idx in "${!RESULT_DIRS[@]}"; do
    printf "[%2d] %s\n" "${idx}" "${RESULT_DIRS[idx]}"
  done
  echo "[ m] Manual path"

  while true; do
    read -rp "Select folder: " choice
    if [[ "${choice}" == "m" ]]; then
      read -rp "Enter full Bandwidth_TestResults path: " manual
      if [[ -d "${manual}" ]]; then
        TARGET_RESULT_DIR="${manual}"
        break
      else
        warn "Path does not exist. Please try again."
      fi
      continue
    fi
    if [[ "${choice}" =~ ^[0-9]+$ ]] && [[ ${choice} -lt ${#RESULT_DIRS[@]} ]]; then
      TARGET_RESULT_DIR="${RESULT_DIRS[choice]}"
      break
    fi
    warn "Invalid option."
  done

  info "Selected: ${TARGET_RESULT_DIR}"
}

extract_block_size() {
  local test_name="$1"
  IFS='_' read -ra parts <<<"${test_name}"
  local part
  for part in "${parts[@]}"; do
    if [[ ${part} =~ ^[0-9]+(KB|MB|GB)$ ]]; then
      echo "${part}"
      return
    fi
  done
  echo "Unknown"
}

collect_logs() {
  LOG_PATHS=()
  LOG_STAGE=()
  LOG_STAGE_KEY=()
  LOG_METRIC=()
  LOG_DEVICE=()
  LOG_TEST=()
  LOG_TEST_LABEL=()
  LOG_BLOCK=()

  local stage_patterns=(
    "2loop_Sequential_Write"
    "Sequential_Prefill"
    "Random_Prefill"
    "Formal_FIO"
    "Prefill"
  )

  # First, let's see what files actually exist for debugging
  info "Searching for log files in: ${TARGET_RESULT_DIR}"
  
  # Show directory structure
  info "Directory structure (first level):"
  if [[ -d "${TARGET_RESULT_DIR}" ]]; then
    ls -la "${TARGET_RESULT_DIR}" 2>/dev/null | head -20 | while IFS= read -r line; do
      echo "  ${line}"
    done
  fi
  
  # Find all .log files recursively
  local found_files
  found_files=$(find "${TARGET_RESULT_DIR}" -type f -name "*.log" 2>/dev/null)
  local log_count=$(echo "${found_files}" | grep -c . || echo "0")
  info "Found ${log_count} .log file(s) in total"
  
  if [[ -n "${found_files}" ]] && [[ "${log_count}" -gt 0 ]]; then
    info "Sample log files found (first 20):"
    echo "${found_files}" | head -20 | while IFS= read -r sample_file; do
      if [[ -n "${sample_file}" ]]; then
        echo "  - ${sample_file}"
      fi
    done
  else
    warn "No .log files found. Searching for any files..."
    find "${TARGET_RESULT_DIR}" -type f 2>/dev/null | head -20 | while IFS= read -r any_file; do
      if [[ -n "${any_file}" ]]; then
        echo "  - ${any_file}"
      fi
    done
  fi

  while IFS= read -r file; do
    local filename base metric stage_key stage_label base_without_stage
    filename="$(basename "${file}")"
    base="${filename%%.*}"
    
    # Try multiple patterns to extract metric (bw, iops, lat)
    # Pattern 1: *_bw.1.log, *_iops.1.log, *_lat.1.log (most common format)
    if [[ "${filename}" =~ _(bw|iops|lat)\.[0-9]+\.log$ ]]; then
      metric="${BASH_REMATCH[1]}"
    # Pattern 2: *.bw.1.log, *.iops.1.log, *.lat.1.log
    elif [[ "${filename}" =~ \.(bw|iops|lat)\.[0-9]+\.log$ ]]; then
      metric="${BASH_REMATCH[1]}"
    # Pattern 3: *.write_bw.1.log, *.write_iops.1.log, *.write_lat.1.log
    elif [[ "${filename}" =~ \.(write_)?(bw|iops|lat)\.[0-9]+\.log$ ]]; then
      metric="${BASH_REMATCH[2]}"
    # Pattern 4: *_bw.log, *_iops.log, *_lat.log
    elif [[ "${filename}" =~ _(bw|iops|lat)\.log$ ]]; then
      metric="${BASH_REMATCH[1]}"
    # Pattern 5: *.bw.log, *.iops.log, *.lat.log
    elif [[ "${filename}" =~ \.(bw|iops|lat)\.log$ ]]; then
      metric="${BASH_REMATCH[1]}"
    # Pattern 6: Try sed extraction as fallback
    else
      metric="$(echo "${filename}" | sed -E 's/.*[._](bw|iops|lat)\.[0-9]+\.log/\1/' | grep -E '^(bw|iops|lat)$' || echo '')"
      if [[ -z "${metric}" ]]; then
        metric="$(echo "${filename}" | sed -E 's/.*[._](bw|iops|lat)\.log/\1/' | grep -E '^(bw|iops|lat)$' || echo '')"
      fi
    fi
    
    [[ -z "${metric}" ]] && continue

    # Remove metric from base (e.g., remove _bw from base)
    base="${base%_${metric}}"
    base="${base%.${metric}}"

    stage_key="Other"
    base_without_stage="${base}"
    for candidate in "${stage_patterns[@]}"; do
      if [[ ${base,,} =~ ${candidate,,} ]]; then
        stage_key="${candidate}"
        base_without_stage="${base%_${candidate}}"
        break
      fi
    done
    stage_label="${stage_key//_/ }"

    local device test_name test_label block_size
    device="${base_without_stage%%_*}"
    test_name="${base_without_stage#${device}_}"
    test_label="${test_name//_/ }"
    block_size="$(extract_block_size "${test_name}")"

    LOG_PATHS+=("${file}")
    LOG_STAGE+=("${stage_label}")
    LOG_STAGE_KEY+=("${stage_key}")
    LOG_METRIC+=("${metric}")
    LOG_DEVICE+=("${device}")
    LOG_TEST+=("${test_name}")
    LOG_TEST_LABEL+=("${test_label}")
    LOG_BLOCK+=("${block_size}")
  done < <(find "${TARGET_RESULT_DIR}" -type f \( \
    -name '*_bw*.log' -o \
    -name '*_iops*.log' -o \
    -name '*_lat*.log' -o \
    -name '*.bw.log' -o \
    -name '*.iops.log' -o \
    -name '*.lat.log' -o \
    -name '*.bw.*.log' -o \
    -name '*.iops.*.log' -o \
    -name '*.lat.*.log' -o \
    -name '*.write_bw*.log' -o \
    -name '*.write_iops*.log' -o \
    -name '*.write_lat*.log' \
  \) 2>/dev/null)

  if [[ ${#LOG_PATHS[@]} -eq 0 ]]; then
    error "No bw/iops/lat log files found in ${TARGET_RESULT_DIR}."
    exit 1
  fi
  
  info "Found ${#LOG_PATHS[@]} log file(s) to process"
  
  # Debug: show sample of parsed data
  if [[ ${#LOG_PATHS[@]} -gt 0 ]]; then
    info "Sample parsed data (first 5 files):"
    for i in {0..4}; do
      if [[ $i -lt ${#LOG_PATHS[@]} ]]; then
        echo "  [$i] Stage: '${LOG_STAGE[i]}', Metric: '${LOG_METRIC[i]}', Test: '${LOG_TEST[i]}'"
      fi
    done
  fi
}

build_initial_indices() {
  CURRENT_INDICES=()
  local idx
  for idx in "${!LOG_PATHS[@]}"; do
    CURRENT_INDICES+=("${idx}")
  done
}

prompt_stage_selection() {
  local unique_stages
  readarray -t unique_stages < <(
    for idx in "${CURRENT_INDICES[@]}"; do
      echo "${LOG_STAGE[idx]}"
    done | sort -u
  )

  if [[ ${#unique_stages[@]} -eq 0 ]]; then
    warn "No stages found. Using default (all stages)."
    SELECTED_STAGES=()
    return
  fi

  echo -e "\n================ Stage Selection ================="
  local i stage count
  for i in "${!unique_stages[@]}"; do
    stage="${unique_stages[i]}"
    count=0
    for idx in "${CURRENT_INDICES[@]}"; do
      [[ "${LOG_STAGE[idx]}" == "${stage}" ]] && ((count++))
    done
    printf "[%2d] %-25s (%d files)\n" "${i}" "${stage}" "${count}"
  done
  echo "[ a] All stages"
  
  if [[ ${#unique_stages[@]} -eq 1 ]]; then
    echo ""
    info "Only one stage available: ${unique_stages[0]}"
    info "Auto-selecting this stage. Press Enter to continue or type 'a' to select all..."
    read -t 3 -rp "Your choice (Enter to continue, 'a' for all): " stage_choice || stage_choice=""
    if [[ "${stage_choice}" == "a" ]]; then
      SELECTED_STAGES=()
      info "Selected: All stages"
    else
      SELECTED_STAGES=("${unique_stages[0]}")
      info "Selected: ${unique_stages[0]}"
    fi
    return
  fi

  read -rp "Choose stage(s) (e.g. 0,2 or a): " stage_choice
  if [[ -z "${stage_choice}" || "${stage_choice}" == "a" ]]; then
    SELECTED_STAGES=()
  else
    SELECTED_STAGES=()
    IFS=',' read -ra selected_idx <<<"${stage_choice}"
    local valid=true
    for item in "${selected_idx[@]}"; do
      if [[ "${item}" =~ ^[0-9]+$ ]] && [[ ${item} -lt ${#unique_stages[@]} ]]; then
        SELECTED_STAGES+=("${unique_stages[item]}")
      else
        warn "Invalid stage index ${item}."
        valid=false
      fi
    done
    if ! ${valid} || [[ ${#SELECTED_STAGES[@]} -eq 0 ]]; then
      warn "Falling back to all stages."
      SELECTED_STAGES=()
    fi
  fi

  if [[ ${#SELECTED_STAGES[@]} -gt 0 ]]; then
    local new_indices=()
    for idx in "${CURRENT_INDICES[@]}"; do
      for stage in "${SELECTED_STAGES[@]}"; do
        if [[ "${LOG_STAGE[idx]}" == "${stage}" ]]; then
          new_indices+=("${idx}")
          break
        fi
      done
    done
    CURRENT_INDICES=("${new_indices[@]}")
    info "Filtered by stage: ${SELECTED_STAGES[*]}"
  else
    info "Using all stages."
  fi
}

recommend_metric_for_idx() {
  local idx="$1"
  local stage_key="${LOG_STAGE_KEY[idx],,}"
  local test_name="${LOG_TEST[idx],,}"

  if [[ ${stage_key} == *"random"* ]] || [[ ${test_name} == *"rand"* ]]; then
    echo "iops"
  else
    echo "bw"
  fi
}

prompt_metric_selection() {
  local unique_metrics
  readarray -t unique_metrics < <(
    for idx in "${CURRENT_INDICES[@]}"; do
      echo "${LOG_METRIC[idx]}"
    done | tr '[:lower:]' '[:upper:]' | sort -u
  )

  # Check if we have any metrics
  if [[ ${#unique_metrics[@]} -eq 0 ]]; then
    error "No metrics found in the selected logs. This might indicate a problem with log file parsing."
    error "Found ${#CURRENT_INDICES[@]} log files, but could not extract metrics."
    exit 1
  fi

  # Determine recommended metrics based on test/stage
  local recommended_metrics=()
  declare -A recommended_seen=()
  local idx recommended metric_available
  for idx in "${CURRENT_INDICES[@]}"; do
    recommended="$(recommend_metric_for_idx "${idx}")"
    metric_available="${LOG_METRIC[idx],,}"
    if [[ -n "${recommended}" ]] && [[ "${recommended}" == "${metric_available}" ]]; then
      if [[ -z "${recommended_seen[${recommended}]}" ]]; then
        recommended_metrics+=("${recommended}")
        recommended_seen["${recommended}"]=1
      fi
    fi
  done

  echo -e "\n================ Metric Selection ================="
  local i metric count
  for i in "${!unique_metrics[@]}"; do
    metric="${unique_metrics[i]}"
    count=0
    for idx in "${CURRENT_INDICES[@]}"; do
      if [[ "${LOG_METRIC[idx],,}" == "${metric,,}" ]]; then
        ((count++))
      fi
    done
    printf "[%2d] %-10s (%d files)\n" "${i}" "${metric}" "${count}"
  done
  echo "[ a] All metrics"
  if [[ ${#recommended_metrics[@]} -gt 0 ]]; then
    local disp=""
    for metric in "${recommended_metrics[@]}"; do
      disp+="${metric^^}, "
    done
    disp="${disp%, }"
    echo "Recommended default: ${disp}"
  else
    echo "Recommended default: All"
  fi
  echo ""

  read -rp "Choose metric(s) (e.g. 0,2 or press Enter for default): " metric_choice
  if [[ -z "${metric_choice}" ]]; then
    if [[ ${#recommended_metrics[@]} -gt 0 ]]; then
      SELECTED_METRICS=()
      for metric in "${recommended_metrics[@]}"; do
        SELECTED_METRICS+=("${metric,,}")
      done
    else
      SELECTED_METRICS=()
    fi
  elif [[ "${metric_choice}" == "a" ]]; then
    SELECTED_METRICS=()
  else
    SELECTED_METRICS=()
    IFS=',' read -ra selected_idx <<<"${metric_choice}"
    local valid=true
    for item in "${selected_idx[@]}"; do
      if [[ "${item}" =~ ^[0-9]+$ ]] && [[ ${item} -lt ${#unique_metrics[@]} ]]; then
        SELECTED_METRICS+=("${unique_metrics[item],,}")
      else
        warn "Invalid metric index ${item}."
        valid=false
      fi
    done
    if ! ${valid} || [[ ${#SELECTED_METRICS[@]} -eq 0 ]]; then
      warn "Falling back to all metrics."
      SELECTED_METRICS=()
    fi
  fi

  if [[ ${#SELECTED_METRICS[@]} -gt 0 ]]; then
    local new_indices=()
    for idx in "${CURRENT_INDICES[@]}"; do
      for metric in "${SELECTED_METRICS[@]}"; do
        if [[ "${LOG_METRIC[idx],,}" == "${metric}" ]]; then
          new_indices+=("${idx}")
          break
        fi
      done
    done
    CURRENT_INDICES=("${new_indices[@]}")
    info "Filtered by metric: ${SELECTED_METRICS[*]}"
  else
    info "Using all metrics."
  fi
}

prompt_block_selection() {
  local unique_blocks
  readarray -t unique_blocks < <(
    for idx in "${CURRENT_INDICES[@]}"; do
      echo "${LOG_BLOCK[idx]}"
    done | sort -u
  )

  if [[ ${#unique_blocks[@]} -le 1 ]]; then
    info "Block size selection skipped."
    return
  fi

  echo -e "\n================ Block Size Selection ================="
  local i block count
  for i in "${!unique_blocks[@]}"; do
    block="${unique_blocks[i]}"
    count=0
    for idx in "${CURRENT_INDICES[@]}"; do
      [[ "${LOG_BLOCK[idx]}" == "${block}" ]] && ((count++))
    done
    printf "[%2d] %-10s (%d files)\n" "${i}" "${block}" "${count}"
  done
  echo "[ a] All block sizes"

  read -rp "Choose block size(s) (e.g. 0,1 or a): " block_choice
  if [[ -z "${block_choice}" || "${block_choice}" == "a" ]]; then
    info "Using all block sizes."
    return
  fi

  local selected_blocks=()
  IFS=',' read -ra selected_idx <<<"${block_choice}"
  local valid=true
  for item in "${selected_idx[@]}"; do
    if [[ "${item}" =~ ^[0-9]+$ ]] && [[ ${item} -lt ${#unique_blocks[@]} ]]; then
      selected_blocks+=("${unique_blocks[item]}")
    else
      warn "Invalid block index ${item}."
      valid=false
    fi
  done
  if ! ${valid} || [[ ${#selected_blocks[@]} -eq 0 ]]; then
    warn "Falling back to all block sizes."
    return
  fi

  local new_indices=()
  for idx in "${CURRENT_INDICES[@]}"; do
    for block in "${selected_blocks[@]}"; do
      if [[ "${LOG_BLOCK[idx]}" == "${block}" ]]; then
        new_indices+=("${idx}")
        break
      fi
    done
  done
  CURRENT_INDICES=("${new_indices[@]}")
  info "Filtered by block size: ${selected_blocks[*]}"
}

prompt_test_selection() {
  local unique_tests
  readarray -t unique_tests < <(
    for idx in "${CURRENT_INDICES[@]}"; do
      echo "${LOG_TEST_LABEL[idx]}"
    done | sort -u
  )

  if [[ ${#unique_tests[@]} -le 1 ]]; then
    info "Test selection skipped."
    return
  fi

  echo -e "\n================ Test Selection ================="
  local i test count
  for i in "${!unique_tests[@]}"; do
    test="${unique_tests[i]}"
    count=0
    for idx in "${CURRENT_INDICES[@]}"; do
      [[ "${LOG_TEST_LABEL[idx]}" == "${test}" ]] && ((count++))
    done
    printf "[%2d] %s (%d files)\n" "${i}" "${test}" "${count}"
  done
  echo "[ a] All tests"

  read -rp "Choose test(s) (e.g. 0,3 or a): " test_choice
  if [[ -z "${test_choice}" || "${test_choice}" == "a" ]]; then
    info "Using all tests."
    return
  fi

  local selected_tests=()
  IFS=',' read -ra selected_idx <<<"${test_choice}"
  local valid=true
  for item in "${selected_idx[@]}"; do
    if [[ "${item}" =~ ^[0-9]+$ ]] && [[ ${item} -lt ${#unique_tests[@]} ]]; then
      selected_tests+=("${unique_tests[item]}")
    else
      warn "Invalid test index ${item}."
      valid=false
    fi
  done
  if ! ${valid} || [[ ${#selected_tests[@]} -eq 0 ]]; then
    warn "Falling back to all tests."
    return
  fi

  local new_indices=()
  for idx in "${CURRENT_INDICES[@]}"; do
    for test in "${selected_tests[@]}"; do
      if [[ "${LOG_TEST_LABEL[idx]}" == "${test}" ]]; then
        new_indices+=("${idx}")
        break
      fi
    done
  done
  CURRENT_INDICES=("${new_indices[@]}")
  info "Filtered by test: ${selected_tests[*]}"
}

prompt_log_selection() {
  echo -e "\n================ Available Logs ================="
  local i idx metric stage block test path
  for i in "${!CURRENT_INDICES[@]}"; do
    idx="${CURRENT_INDICES[i]}"
    metric="${LOG_METRIC[idx]}"
    stage="${LOG_STAGE[idx]}"
    block="${LOG_BLOCK[idx]}"
    test="${LOG_TEST_LABEL[idx]}"
    path="${LOG_PATHS[idx]}"
    printf "[%2d] %-6s | %-20s | %-8s | %s\n" "${i}" "${metric^^}" "${stage}" "${block}" "${test}"
    printf "      %s\n" "${path}"
  done
  echo "[ a] All listed logs"

  read -rp "Select logs to plot (indices like 0,1 or a): " log_choice
  if [[ -z "${log_choice}" || "${log_choice}" == "a" ]]; then
    FINAL_INDICES=("${CURRENT_INDICES[@]}")
    return
  fi

  FINAL_INDICES=()
  IFS=',' read -ra selected_idx <<<"${log_choice}"
  local valid=true
  for item in "${selected_idx[@]}"; do
    if [[ "${item}" =~ ^[0-9]+$ ]] && [[ ${item} -lt ${#CURRENT_INDICES[@]} ]]; then
      FINAL_INDICES+=("${CURRENT_INDICES[item]}")
    else
      warn "Invalid selection ${item}."
      valid=false
    fi
  done
  if ! ${valid} || [[ ${#FINAL_INDICES[@]} -eq 0 ]]; then
    warn "Falling back to all listed logs."
    FINAL_INDICES=("${CURRENT_INDICES[@]}")
  fi
}

plot_logs() {
  if [[ ${#FINAL_INDICES[@]} -eq 0 ]]; then
    warn "Nothing to plot."
    return
  fi

  local idx log_file metric stage device test label block out_dir output_base output_file title metric_dir metric_disp
  for idx in "${FINAL_INDICES[@]}"; do
    log_file="${LOG_PATHS[idx]}"
    metric="${LOG_METRIC[idx]}"
    stage="${LOG_STAGE[idx]}"
    device="${LOG_DEVICE[idx]}"
    test="${LOG_TEST_LABEL[idx]}"
    block="${LOG_BLOCK[idx]}"

    metric_dir="${TARGET_RESULT_DIR}/plots/${metric,,}"
    mkdir -p "${metric_dir}"

    output_base="$(basename "${log_file%.*}")"
    output_base="${output_base%.*}"
    output_file="${metric_dir}/${output_base}_plot.png"

    metric_disp="${metric^^}"
    title="${device} | ${test} | ${stage} (${metric_disp})"

    info "Plotting ${log_file} -> ${output_file}"
    "${PYTHON_BIN}" "${PLOTTER_SCRIPT}" \
      -i "${log_file}" \
      -o "${output_file}" \
      -t "${title}"
  done

  info "Done. Generated ${#FINAL_INDICES[@]} plot(s)."
}

check_prereqs
pick_result_folder
collect_logs
build_initial_indices
prompt_stage_selection
prompt_metric_selection
prompt_block_selection
prompt_test_selection
prompt_log_selection
plot_logs

