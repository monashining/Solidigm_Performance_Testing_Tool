import os
import subprocess
import logging
from datetime import datetime


def _run_cmd(cmd: str):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def _run_logged(cmd: str, logf):
    print(f"[CMD] {cmd}")
    try:
        logf.write(f"CMD: {cmd}\n")
    except Exception:
        pass
    res = _run_cmd(cmd)
    try:
        if res.stdout:
            logf.write("STDOUT:\n")
            logf.write((res.stdout or '') + "\n")
        if res.stderr:
            logf.write("STDERR:\n")
            logf.write((res.stderr or '') + "\n")
    except Exception:
        pass
    return res


def _extract_max_freq(freq_info_stdout: str) -> str:
    """
    Parse cpupower frequency-info output and return the upper bound frequency string.
    Example line: "  hardware limits: 1.20 GHz - 3.50 GHz"
    Returns: "3.50 GHz" (original unit string preserved)
    """
    for line in (freq_info_stdout or "").splitlines():
        if "hardware limits" in line:
            try:
                parts = line.split(":", 1)[1].strip()
                if "-" in parts:
                    upper = parts.split("-")[-1].strip()
                    return upper
            except Exception:
                continue
    return ""


def set_cpupower_performance(test_folder_path: str = None):
    """
    Interactively configure cpupower governor to 'performance' and lock max frequency.
    Steps:
      1) Ask user whether to configure
      2) Show current policy
      3) Set governor=performance
      4) Detect max frequency and set -u and -d to that value
      5) Verify policy

    Returns a summary dict for Excel/summary use.
    """
    output_file = "cpu_power_settings.txt"
    if test_folder_path:
        os.makedirs(test_folder_path, exist_ok=True)
        output_path = os.path.join(test_folder_path, output_file)
    else:
        output_path = os.path.join(os.getcwd(), output_file)

    summary = {
        "configured": False,
        "governor_before": "",
        "governor_after": "",
        "max_freq": "",
        "policy_after": "",
        "errors": []
    }

    with open(output_path, "a", encoding="utf-8") as logf:
        logf.write(f"\n{'='*80}\n")
        logf.write("CPU Power Configuration Session\n")
        logf.write(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        logf.write(f"Log path: {output_path}\n")
        logf.write(f"{'='*80}\n")

        info_res = _run_logged("cpupower frequency-info", logf)
        if info_res.returncode == 0:
            current_policy_line = ""
            for line in (info_res.stdout or "").splitlines():
                if "current policy" in line:
                    current_policy_line = line.strip()
                    break
            print(current_policy_line or "(cpupower frequency-info succeeded)")
            if current_policy_line:
                logf.write(f"Current policy: {current_policy_line}\n")
            else:
                print("Unable to determine current policy")
                logf.write("Unable to determine current policy\n")
            summary["governor_before"] = current_policy_line
        else:
            err = (info_res.stderr or "Unknown error").strip()
            msg = f"Failed to read cpupower frequency-info: {err}"
            print(msg)
            logf.write(msg + "\n")

        ans = input("Do you want to configure CPU governor to 'performance' and lock max frequency? (y/n): ").strip().lower()
        logf.write(f"User decision: {ans}\n")
        if not ans.startswith("y"):
            logf.write("Result: Skipped by user\n")
            logf.write(f"{'='*80}\n")
            return summary

        set_gov = _run_logged("sudo cpupower frequency-set -g performance", logf)
        if set_gov.returncode != 0:
            err = (set_gov.stderr or "Unknown error").strip()
            summary["errors"].append(f"set-governor failed: {err}")
            logf.write(f"set-governor failed: {err}\n")

        info_res2 = _run_logged("cpupower frequency-info", logf)
        if info_res2.returncode == 0:
            for line in (info_res2.stdout or "").splitlines():
                if "current policy" in line:
                    summary["governor_after"] = line.strip()
                    break
            logf.write("frequency-info (after governor) captured\n")
        else:
            logf.write("Failed to read frequency-info after governor\n")

        freqinfo = info_res2.stdout if info_res2.returncode == 0 else info_res.stdout
        max_freq = _extract_max_freq(freqinfo or "")
        summary["max_freq"] = max_freq
        print(f"Detected max frequency: {max_freq}")
        logf.write(f"Detected max frequency: {max_freq}\n")

        if max_freq:
            set_limits = _run_logged(f"sudo cpupower frequency-set -u '{max_freq}' -d '{max_freq}'", logf)
            if set_limits.returncode != 0:
                err = (set_limits.stderr or "Unknown error").strip()
                summary["errors"].append(f"set-limits failed: {err}")
                logf.write(f"set-limits failed: {err}\n")

        verify = _run_logged("cpupower frequency-info", logf)
        if verify.returncode == 0:
            for line in (verify.stdout or "").splitlines():
                if "current policy" in line:
                    summary["policy_after"] = line.strip()
                    break
            logf.write(f"Verify current policy: {summary['policy_after']}\n")
        else:
            err = (verify.stderr or "Unknown error").strip()
            summary["errors"].append(f"verify failed: {err}")
            logf.write(f"verify failed: {err}\n")

        summary["configured"] = True
        logf.write("Result: Configured\n")
        logf.write(f"{'='*80}\n")

    return summary


