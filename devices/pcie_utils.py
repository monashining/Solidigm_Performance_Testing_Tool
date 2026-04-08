import re
import os
import subprocess
import logging
import json
from datetime import datetime
from utils.os_utils import get_current_os_id, get_os_info

# 動態獲取專案根目錄
def get_project_root():
    """動態獲取專案根目錄（相對於當前文件位置）"""
    current_file = os.path.abspath(__file__)
    # 從 devices/pcie_utils.py 回到專案根目錄
    project_root = os.path.dirname(os.path.dirname(current_file))
    return project_root


def get_cpu_vendor():
    try:
        with open('/proc/cpuinfo') as f:
            for line in f:
                if 'vendor_id' in line:
                    if 'GenuineIntel' in line:
                        return 'intel'
                    elif 'AuthenticAMD' in line:
                        return 'amd'
    except Exception:
        pass
    return 'default'

def get_bdf_method_config(config_path, os_id, cpu_vendor):
    with open(config_path) as f:
        config = json.load(f)
    key = f"{cpu_vendor}_{os_id}"
    if key in config:
        return config[key]
    elif os_id in config:
        return config[os_id]
    else:
        return config["default"]


def get_pcie_bdf(devices, config_path=None):
    """獲取 NVMe 裝置的 PCIe BDF"""
    device_bdf_map = {}
    
    for device in devices:
        # 只處理 NVMe 設備，SATA 設備沒有 PCIe BDF，靜默跳過
        if not device.startswith('nvme'):
            logging.debug(f"Skipping {device} (not NVMe, no PCIe BDF)")
            continue
            
        try:
            # 嘗試多個可能的 BDF 路徑
            possible_paths = [
                f"/sys/block/{device}/device/address",
                f"/sys/block/{device}/device/pci_address",
                f"/sys/block/{device}/device/pci_address_short",
                f"/sys/block/{device}/device/pci_address_long"
            ]
            
            bdf_found = False
            for path in possible_paths:
                if os.path.exists(path):
                    with open(path, 'r') as f:
                        bdf = f.read().strip()
                        if bdf:
                            device_bdf_map[device] = bdf
                            logging.info(f"✅ Found BDF for {device} at {path}: {bdf}")
                            bdf_found = True
                            break
            
            # 如果找不到 BDF 檔案，嘗試使用 nvme list 命令
            if not bdf_found:
                # 嘗試不同的 nvme list 命令格式
                commands = [
                    "nvme list -o json",
                    "nvme list --output-format=json",
                    "nvme list"
                ]
                
                for cmd in commands:
                    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                    if result.returncode == 0:
                        try:
                            if cmd.endswith('json'):
                                devices_info = json.loads(result.stdout)
                                for dev_info in devices_info.get('Devices', []):
                                    if dev_info.get('DevicePath') == f"/dev/{device}":
                                        bdf = dev_info.get('PCIAddress', '')
                                        if bdf:
                                            device_bdf_map[device] = bdf
                                            logging.info(f"✅ Found BDF for {device} using nvme list: {bdf}")
                                            bdf_found = True
                                            break
                            else:
                                # 解析純文字輸出
                                for line in result.stdout.split('\n'):
                                    if f"/dev/{device}" in line:
                                        # 嘗試從輸出中提取 BDF
                                        import re
                                        bdf_match = re.search(r'([0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F])', line)
                                        if bdf_match:
                                            bdf = bdf_match.group(1)
                                            device_bdf_map[device] = bdf
                                            logging.info(f"✅ Found BDF for {device} using nvme list text: {bdf}")
                                            bdf_found = True
                                            break
                        except (json.JSONDecodeError, Exception) as e:
                            logging.debug(f"Failed to parse nvme list output: {e}")
                            continue
                    
                    if bdf_found:
                        break
            
            # 如果還是找不到 BDF，嘗試使用 lspci
            if not bdf_found:
                result = subprocess.run("lspci -v", shell=True, capture_output=True, text=True)
                if result.returncode == 0:
                    for line in result.stdout.split('\n'):
                        if "Non-Volatile memory controller" in line:
                            bdf = line.split()[0]
                            device_bdf_map[device] = bdf
                            logging.info(f"✅ Found BDF for {device} using lspci: {bdf}")
                            bdf_found = True
                            break
            
            if not bdf_found:
                logging.warning(f"⚠️ 找不到 {device} 的 BDF 路徑，使用預設值")
                device_bdf_map[device] = "BDF_NOT_FOUND"
                
        except Exception as e:
            logging.error(f"❌ Error getting BDF for {device}: {e}")
            device_bdf_map[device] = "BDF_NOT_FOUND"
    
    return device_bdf_map

#裝置設定
# **設定 PCIe 參數**
def setpci_for_devices(devices, config_path=None):
    """
    根據 OS 與 JSON 設定，對 NVMe 裝置套用 PCIe power limit 與 ASPM 設定
    """
    # 如果未提供 config_path，使用動態獲取的專案根目錄
    if config_path is None:
        project_root = get_project_root()
        config_path = os.path.join(project_root, "provisioning", "setpci_config.json")
    
    os_id = get_current_os_id()
    os_info = get_os_info()
    logging.info(f"🧠 Detected OS: {os_info.get('PRETTY_NAME', os_id)}")
    logging.info(f"📦 Loading PCIe config from: {config_path}")

    try:
        with open(config_path, "r") as f:
            config = json.load(f)
    except Exception as e:
        logging.error(f"❌ 無法載入 PCIe 設定檔：{e}")
        return

    os_config = config.get(os_id)
    if not os_config:
        logging.warning(f"⚠️ 找不到 {os_id} 的 PCIe 設定，請確認 JSON 設定檔")
        return

    power_cmd_tpl = os_config.get("power_limit_cmd")
    aspm_cmd_tpl = os_config.get("aspm_cmd")

    if not power_cmd_tpl or not aspm_cmd_tpl:
        logging.warning(f"⚠️ {os_id} 缺少 power 或 aspm 指令模板，跳過設定")
        return

    for device in devices:
        # 只處理 NVMe 設備，SATA 設備沒有 PCIe BDF，靜默跳過
        if not device.startswith('nvme'):
            logging.debug(f"Skipping {device} (not NVMe, no PCIe configuration needed)")
            continue
            
        try:
            bdf_path = f"/sys/block/{device}/device/address"
            if not os.path.exists(bdf_path):
                logging.warning(f"⚠️ {device} 的 BDF 路徑不存在，跳過")
                continue

            with open(bdf_path, "r") as f:
                bdf = f.read().strip()

            if not bdf:
                logging.warning(f"⚠️ 無法取得 {device} 的 BDF，跳過")
                continue

            power_cmd = power_cmd_tpl.replace("{bdf}", bdf)
            aspm_cmd = aspm_cmd_tpl.replace("{bdf}", bdf)

            subprocess.run(power_cmd, shell=True, check=True)
            subprocess.run(aspm_cmd, shell=True, check=True)

            logging.info(f"✅ SetPCI done for {device} ({bdf}) using OS config [{os_id}]")

        except subprocess.CalledProcessError as e:
            logging.error(f"❌ 執行 setpci 指令錯誤 for {device} ({bdf}): {e}")
        except Exception as e:
            logging.error(f"❌ 處理 {device} 發生例外錯誤：{e}")




def get_lspci_command_template(config_path=None):
    """
    根據 CPU vendor 與 OS 回傳對應的 lspci 命令模板
    """
    # 如果未提供 config_path，使用動態獲取的專案根目錄
    if config_path is None:
        project_root = get_project_root()
        config_path = os.path.join(project_root, "provisioning", "lspci_config.json")
    
    os_id = get_current_os_id()
    cpu_vendor = get_cpu_vendor()
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
        # 先用 CPU vendor 判斷
        if cpu_vendor in config:
            return config[cpu_vendor]["lspci_cmd"]
        # 再用 OS 名稱
        if os_id in config:
            return config[os_id]["lspci_cmd"]
        # fallback 預設
        return config["default"]["lspci_cmd"]
    except Exception as e:
        logging.warning(f"⚠️ 無法讀取 lspci 設定檔，使用預設指令。錯誤：{e}")
        return "lspci -vvvs {bdf}"

         
#裝置設定
def save_before_lspci_output(devices, output_dir="./lspci_outputs"):
    os.makedirs(output_dir, exist_ok=True)
    lspci_cmd_tpl = get_lspci_command_template()

    for device in devices:
        # 只處理 NVMe 設備，SATA 設備沒有 PCIe BDF，靜默跳過
        if not device.startswith('nvme'):
            logging.debug(f"Skipping {device} (not NVMe, no PCIe status to save)")
            continue
            
        try:
            bdf_path = f"/sys/block/{device}/device/address"
            if not os.path.exists(bdf_path):
                logging.error(f"⚠️ 找不到 {bdf_path}，跳過 {device}")
                continue

            with open(bdf_path, "r") as f:
                bdf = f.read().strip()

            if not bdf:
                logging.error(f"❌ {device} 的 BDF 為空，跳過")
                continue

            cmd = lspci_cmd_tpl.replace("{bdf}", bdf)
            logging.info(f"🔧 Executing: {cmd}")
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=True)

            output_file = os.path.join(output_dir, f"{device}_before.txt")
            with open(output_file, "w") as f:
                f.write(result.stdout)

            logging.info(f"✅ lspci for {device} ({bdf}) 儲存於 {output_file}")

        except Exception as e:
            logging.error(f"❌ {device} lspci 錯誤：{e}")


         
#裝置設定
def save_after_lspci_output(device_bdf_map, output_dir="./lspci_outputs"):
    """
    根據 device_bdf_map 執行 lspci 並輸出結果到檔案（支援多 OS）
    """
    os.makedirs(output_dir, exist_ok=True)
    lspci_cmd_tpl = get_lspci_command_template()

    for device, bdf in device_bdf_map.items():
        try:
            if not bdf:
                logging.warning(f"⚠️ BDF 為空，跳過 {device}")
                continue

            cmd = lspci_cmd_tpl.replace("{bdf}", bdf)
            logging.info(f"🔧 Executing: {cmd}")
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=True)

            output_file = os.path.join(output_dir, f"{device}_after.txt")
            with open(output_file, "w") as f:
                f.write(result.stdout)

            logging.info(f"✅ lspci output saved for {device} ({bdf}) to {output_file}")

        except subprocess.CalledProcessError as e:
            logging.error(f"❌ Failed to run lspci for {device} ({bdf}): {e}")
        except Exception as e:
            logging.error(f"❌ Unexpected error for {device} ({bdf}): {e}")


#裝置設定  
# 設定 Interrupt Coalescing (適用於 Intel 平台)

def set_interrupt_Coalescing(devices, output_file="interrupt_coalescing.txt", test_folder_path=None):
    # 如果提供了測試資料夾路徑，則將日誌檔案存放在該資料夾內
    if test_folder_path:
        output_path = os.path.join(test_folder_path, output_file)
        # 確保測試資料夾存在
        os.makedirs(test_folder_path, exist_ok=True)
    else:
        # 否則使用當前工作目錄
        output_path = os.path.join(os.getcwd(), output_file)
    # 顯示日誌檔案存放位置
    print(f"Interrupt Coalescing log will be saved to: {output_path}")
    
    # 過濾出 NVMe 裝置，排除 SATA
    nvme_devices = []
    for device in devices:
        device = device.strip()
        if device.startswith("nvme"):
            nvme_devices.append(device)
        else:
            logging.info(f"Skipping {device} (not NVMe)")

    # 若沒有 NVMe 裝置，則不執行設定
    if not nvme_devices:
        print("No NVMe devices found. Skipping Interrupt Coalescing configuration.")
        return

    # 先顯示目前各裝置的 IC 設定值
    print("\nCurrent Interrupt Coalescing (feature-id 0x08) for selected devices:")
    print("=" * 60)
    with open(output_path, "a") as log_file:
        log_file.write("\n" + "="*80 + "\n")
        log_file.write("Interrupt Coalescing Status Session\n")
        log_file.write("Selected NVMe devices: " + ", ".join([d for d in devices if str(d).startswith("nvme")]) + "\n")
        log_file.write("-"*80 + "\n")
        for device in nvme_devices:
            try:
                match = re.match(r"^(nvme\d+)", device)
                device_base = match.group(1) if match else device
                get_cmd = f"nvme get-feature /dev/{device_base} -feature-id 0x08"
                res = subprocess.run(get_cmd, shell=True, capture_output=True, text=True)
                if res.returncode == 0:
                    out = (res.stdout or "").strip()
                    print(f"  {device_base}: {out}")
                    log_file.write(f"{device_base}: {out}\n")
                else:
                    err = (res.stderr or "Unknown error").strip()
                    print(f"  {device_base}: Failed to read (" + err + ")")
                    log_file.write(f"{device_base}: Failed to read ({err})\n")
            except Exception as e:
                print(f"  {device}: Error reading IC: {e}")
                log_file.write(f"{device}: Error reading IC: {e}\n")
        log_file.write("-"*80 + "\n")
    print("=" * 60)

    # 詢問是否進行設定
    configure_ic = input("\nDo you want to configure Interrupt Coalescing? (y/n): ").strip().lower()
    if not configure_ic.startswith('y'):
        print("Skipping Interrupt Coalescing configuration.")
        with open(output_path, "a") as log_file:
            log_file.write("Result: Skipped by user\n")
            log_file.write("="*80 + "\n")
        return

    # 根據系統內的 NVMe 數量建議 threshold 值
    num_nvme = len(nvme_devices)
    if num_nvme == 8:
        recommended_threshold = 3
    elif num_nvme in [12, 16]:
        recommended_threshold = 5  # 或者 9，讓使用者選擇
    else:
        recommended_threshold = 9  # 超過這個數值可能不會帶來效益
    
    print(f"System detected {num_nvme} NVMe devices.")
    # 新增更清楚的建議對照說明，方便客戶選擇
    print("IC threshold recommendations (based on total NVMe count):")
    print("- 1–7 drives or other counts: 9")
    print("- 8 drives: 3")
    print("- 12 or 16 drives: 5 (or 9)")
    print(f"Recommended threshold value: {recommended_threshold}")
    
    # 讓使用者選擇 threshold 值（提示包含建議）
    threshold = input(f"Enter threshold value (default={recommended_threshold}): ").strip()
    if not threshold.isdigit():
        threshold = recommended_threshold  # 使用推薦值
    else:
        threshold = int(threshold)
    
    with open(output_path, "a") as log_file:
        for device in nvme_devices:
            try:
                # 確保裝置名稱正確（僅處理 nvmeX）
                match = re.match(r"^(nvme\d+)", device)
                if match:
                    device_base = match.group(1)
                else:
                    logging.error(f"Failed to extract NVMe base name from: {device}")
                    continue
                
                # 設定 Interrupt Coalescing 參數
                set_feature_Interrupt_Coalescing = (
                    f"nvme set-feature /dev/{device_base} -feature-id 0x08 --value 0x01{threshold:02X}"
                )
                
                # 取得設定值來確認是否正確
                get_feature_Interrupt_Coalescing = (
                    f"nvme get-feature /dev/{device_base} -feature-id 0x08"
                )
                
                logging.info(f"Setting interrupt coalescing for /dev/{device_base} with threshold={threshold}")
                subprocess.run(set_feature_Interrupt_Coalescing, shell=True, capture_output=True, text=True, check=True)
                result = subprocess.run(get_feature_Interrupt_Coalescing, shell=True, capture_output=True, text=True, check=True)
                
                final_setting = result.stdout.strip()
                
                # 記錄結果到日誌與檔案
                logging.info(f"Interrupt coalescing set successfully for /dev/{device_base}: {final_setting}")
                log_file.write(f"{device_base}: {final_setting}\n")
                print(f"{device_base} interrupt coalescing setting: {final_setting}")
                
            except subprocess.CalledProcessError as e:
                logging.error(f"Failed to set interrupt coalescing for /dev/{device_base}: {e}")
                log_file.write(f"{device_base}: Failed to set interrupt coalescing\n")


# 裝置設定
# 設定 IRQ Disable (停止並禁用 irqbalance 服務)
def set_irq_disable(devices, output_file="irq_disable_settings.txt", test_folder_path=None, disable_irq=False):
    """
    禁用或啟用 irqbalance 服務
    
    :param devices: 設備列表（此參數保留以保持接口一致性，但實際不使用）
    :param output_file: 輸出日誌文件名
    :param test_folder_path: 測試資料夾路徑
    :param disable_irq: 是否禁用 IRQ (True=禁用, False=啟用)
    :return: 操作結果
    """
    # 如果提供了測試資料夾路徑，則將日誌檔案存放在該資料夾內
    if test_folder_path:
        output_path = os.path.join(test_folder_path, output_file)
        # 確保測試資料夾存在
        os.makedirs(test_folder_path, exist_ok=True)
    else:
        # 否則使用當前工作目錄
        output_path = os.path.join(os.getcwd(), output_file)
    
    # 顯示日誌檔案存放位置
    print(f"IRQ disable log will be saved to: {output_path}")
    
    action = "disable" if disable_irq else "enable"
    print(f"\nIRQ {action} configuration:")
    print("=" * 60)
    
    with open(output_path, "a", encoding='utf-8') as log_file:
        log_file.write(f"\n{'='*60}\n")
        log_file.write(f"IRQ {action.upper()} Session - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        log_file.write(f"{'='*60}\n")
        
        if disable_irq:
            # 禁用 IRQ: 停止並禁用 irqbalance 服務
            commands = [
                ("sudo systemctl stop irqbalance", "Stop irqbalance service"),
                ("sudo systemctl disable irqbalance", "Disable irqbalance service")
            ]
        else:
            # 啟用 IRQ: 啟用並啟動 irqbalance 服務
            commands = [
                ("sudo systemctl enable irqbalance", "Enable irqbalance service"),
                ("sudo systemctl start irqbalance", "Start irqbalance service")
            ]
        
        for cmd, description in commands:
            print(f"\n{description}:")
            print(f"Command: {cmd}")
            
            log_file.write(f"\n{description}\n")
            log_file.write(f"Command: {cmd}\n")
            
            try:
                result = subprocess.run(
                    cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    check=True
                )
                
                # 顯示命令輸出
                if result.stdout:
                    print(f"Output: {result.stdout.strip()}")
                    log_file.write(f"Output: {result.stdout.strip()}\n")
                
                status = f"{description} completed successfully"
                print(f"Result: {status}")
                
                log_file.write(f"Result: {status}\n")
                logging.info(f"IRQ {action}: {status}")
                
            except subprocess.CalledProcessError as e:
                error_msg = f"Failed to {description.lower()}: {e.stderr if e.stderr else str(e)}"
                print(f"Error: {error_msg}")
                if e.stdout:
                    print(f"Output: {e.stdout.strip()}")
                log_file.write(f"Error: {error_msg}\n")
                if e.stdout:
                    log_file.write(f"Output: {e.stdout.strip()}\n")
                logging.error(f"IRQ {action} failed: {error_msg}")
        
        # 檢查 irqbalance 服務狀態
        try:
            status_cmd = "systemctl is-active irqbalance"
            status_result = subprocess.run(
                status_cmd,
                shell=True,
                capture_output=True,
                text=True
            )
            service_status = status_result.stdout.strip() if status_result.returncode == 0 else "unknown"
            
            enabled_cmd = "systemctl is-enabled irqbalance"
            enabled_result = subprocess.run(
                enabled_cmd,
                shell=True,
                capture_output=True,
                text=True
            )
            service_enabled = enabled_result.stdout.strip() if enabled_result.returncode == 0 else "unknown"
            
            print(f"\nCurrent irqbalance service status:")
            print(f"  Active: {service_status}")
            print(f"  Enabled: {service_enabled}")
            
            log_file.write(f"\nCurrent irqbalance service status:\n")
            log_file.write(f"  Active: {service_status}\n")
            log_file.write(f"  Enabled: {service_enabled}\n")
            
        except Exception as e:
            logging.warning(f"Unable to check irqbalance service status: {e}")
        
        log_file.write(f"\nIRQ {action.upper()} Session completed\n")
        log_file.write(f"{'='*60}\n\n")
    
    print(f"\nIRQ {action} configuration completed. Log saved to: {output_path}")


# 裝置設定
# 設定 MRRS (Max Read Request Size)
def set_mrrs(devices, output_file="mrrs_settings.txt", test_folder_path=None):
    # 準備輸出檔案路徑
    if test_folder_path:
        os.makedirs(test_folder_path, exist_ok=True)
        output_path = os.path.join(test_folder_path, output_file)
    else:
        output_path = os.path.join(os.getcwd(), output_file)

    # 過濾出 NVMe 裝置
    nvme_devices = []
    for device in devices:
        device = str(device).strip()
        if device.startswith("nvme"):
            nvme_devices.append(device)
        else:
            logging.info(f"Skipping {device} (not NVMe)")

    if not nvme_devices:
        print("No NVMe devices found. Skipping MRRS configuration.")
        return

    # 顯示此次要處理的裝置清單與目前 MRRS 狀態標題
    try:
        print("Selected devices for MRRS: " + ", ".join(nvme_devices))
    except Exception:
        pass

    print("\nCurrent MRRS (Max Read Request Size) for selected devices:")
    print("=" * 60)
    try:
        with open(output_path, "a") as logf:
            logf.write("\n" + "="*80 + "\n")
            logf.write("MRRS Status Session\n")
            logf.write("Devices: " + ", ".join(nvme_devices) + "\n")
            logf.write("-"*80 + "\n")
    except Exception:
        pass

    # 詢問是否要設定 MRRS
    raw_answer = input("Do you want to configure MRRS (Max Read Request Size)? (y/n): ")
    answer = (raw_answer or "").strip().lower()
    logging.debug(f"MRRS input received: '{raw_answer}' parsed='{answer}'")
    if not answer.startswith('y'):
        print("Skipping MRRS configuration.")
        return

    # 先顯示目前各裝置的 MRRS 值
    def decode_mrrs(code: int):
        mapping = {0: 128, 1: 256, 2: 512, 3: 1024, 4: 2048, 5: 4096}
        return mapping.get(code)

    per_device_state = {}
    current_values = []
    for device in nvme_devices:
        try:
            bdf_path = f"/sys/block/{device}/device/address"
            if not os.path.exists(bdf_path):
                print(f"{device}: BDF path not found, skip reading current MRRS")
                continue
            with open(bdf_path, "r") as f:
                bdf = f.read().strip()
            if not bdf:
                print(f"{device}: empty BDF, skip reading current MRRS")
                continue
            read_cmd = f"setpci -s {bdf} CAP_EXP+8.W"
            res = subprocess.run(read_cmd, shell=True, capture_output=True, text=True, check=True)
            before_hex = res.stdout.strip()
            before_val = int(before_hex, 16)
            code = (before_val >> 12) & 0x7
            current_mrrs = decode_mrrs(code)
            per_device_state[device] = {"bdf": bdf, "before_hex": before_hex, "before_val": before_val, "current_mrrs": current_mrrs}
            if current_mrrs:
                current_values.append(current_mrrs)
            print(f"{device} ({bdf}) current MRRS: {current_mrrs if current_mrrs else 'Unknown'} (raw {before_hex})")
            try:
                with open(output_path, "a") as logf:
                    logf.write(f"{device} ({bdf}) current MRRS: {current_mrrs if current_mrrs else 'Unknown'} (raw {before_hex})\n")
            except Exception:
                pass
        except Exception as e:
            print(f"{device}: failed to read current MRRS: {e}")
            try:
                with open(output_path, "a") as logf:
                    logf.write(f"{device}: failed to read current MRRS: {e}\n")
            except Exception:
                pass

    print("=" * 60)
    try:
        with open(output_path, "a") as logf:
            logf.write("-"*80 + "\n")
    except Exception:
        pass

    # 根據目前值決定預設 MRRS：若一致則採用，否則 4096
    mrrs_options = [128, 256, 512, 1024, 2048, 4096]
    default_mrrs = 4096
    unique_vals = set(current_values)
    if len(unique_vals) == 1:
        default_mrrs = next(iter(unique_vals))

    print("Select MRRS value (bytes):")
    print("Options: 128, 256, 512, 1024, 2048, 4096")
    print("Press Enter to keep current values (no change).")
    value_input = input(f"Enter MRRS (default {default_mrrs}): ").strip()
    if value_input == "":
        print("Keep current MRRS for all devices. Skipping changes.")
        return

    try:
        selected_mrrs = int(value_input) if value_input else default_mrrs
    except Exception:
        selected_mrrs = default_mrrs
    if selected_mrrs not in mrrs_options:
        print(f"Invalid MRRS, fallback to {default_mrrs}")
        selected_mrrs = default_mrrs

    # bits 14:12 對應的編碼
    mrrs_code_map = {128: 0, 256: 1, 512: 2, 1024: 3, 2048: 4, 4096: 5}
    mrrs_code = mrrs_code_map[selected_mrrs]

    with open(output_path, "a") as logf:
        for device in nvme_devices:
            try:
                # 取得 BDF 與先前讀值（若前面已讀則重用）
                state = per_device_state.get(device)
                if state:
                    bdf = state["bdf"]
                    before_hex = state["before_hex"]
                    before_val = state["before_val"]
                    read_cmd = f"setpci -s {bdf} CAP_EXP+8.W"
                else:
                    bdf_path = f"/sys/block/{device}/device/address"
                    if not os.path.exists(bdf_path):
                        print(f"{device}: BDF path not found, skip")
                        logf.write(f"{device}: BDF path not found\n")
                        continue
                    with open(bdf_path, "r") as f:
                        bdf = f.read().strip()
                    if not bdf:
                        print(f"{device}: empty BDF, skip")
                        logf.write(f"{device}: empty BDF\n")
                        continue
                    read_cmd = f"setpci -s {bdf} CAP_EXP+8.W"
                    res = subprocess.run(read_cmd, shell=True, capture_output=True, text=True, check=True)
                    before_hex = res.stdout.strip()
                    before_val = int(before_hex, 16)

                # 清除 MRRS bits 14:12 並設定新值
                new_val = (before_val & ~(0x7 << 12)) | ((mrrs_code & 0x7) << 12)
                new_hex = f"{new_val:04x}"

                # 寫回 Device Control
                write_cmd = f"setpci -s {bdf} CAP_EXP+8.W={new_hex}"
                subprocess.run(write_cmd, shell=True, check=True)

                # 驗證並解碼最終 MRRS
                res2 = subprocess.run(read_cmd, shell=True, capture_output=True, text=True, check=True)
                after_hex = res2.stdout.strip()
                after_val = int(after_hex, 16)
                after_code = (after_val >> 12) & 0x7
                after_mrrs = {0: 128, 1: 256, 2: 512, 3: 1024, 4: 2048, 5: 4096}.get(after_code, None)

                final_mrrs_str = f"{after_mrrs} bytes" if after_mrrs else "Unknown"
                print(f"{device} ({bdf}) MRRS final: {final_mrrs_str} (raw {before_hex} -> {after_hex})")
                logging.info(f"{device} ({bdf}) MRRS final: {final_mrrs_str} (raw {before_hex} -> {after_hex})")
                logf.write(f"{device} ({bdf}) MRRS final: {final_mrrs_str} (raw {before_hex} -> {after_hex})\n")

            except subprocess.CalledProcessError as e:
                logging.error(f"{device}: setpci error: {e}")
                print(f"{device}: setpci error: {e}")
                logf.write(f"{device}: setpci error\n")
            except Exception as e:
                logging.error(f"{device}: error: {e}")
                print(f"{device}: error: {e}")
                logf.write(f"{device}: error: {e}\n")


# 裝置設定
# 設定 I/O Polling
def set_io_polling(devices, output_file="io_polling_settings.txt", test_folder_path=None):
    """
    檢查並啟用 I/O Polling 功能
    查詢設備是否支援 I/O polling，並允許使用者選擇是否啟用
    """
    # 準備輸出檔案路徑
    if test_folder_path:
        os.makedirs(test_folder_path, exist_ok=True)
        output_path = os.path.join(test_folder_path, output_file)
    else:
        output_path = os.path.join(os.getcwd(), output_file)

    # 過濾出 NVMe 裝置
    nvme_devices = []
    for device in devices:
        device = str(device).strip()
        if device.startswith("nvme"):
            nvme_devices.append(device)
        else:
            logging.info(f"Skipping {device} (not NVMe, I/O polling only for NVMe devices)")

    if not nvme_devices:
        print("No NVMe devices found. Skipping I/O Polling configuration.")
        return

    # 開始日誌記錄
    log_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    with open(output_path, "a") as log_file:
        log_file.write(f"\n{'='*80}\n")
        log_file.write(f"I/O Polling Configuration Session\n")
        log_file.write(f"Timestamp: {log_timestamp}\n")
        log_file.write(f"Selected NVMe devices: {', '.join(nvme_devices)}\n")
        log_file.write(f"{'='*80}\n\n")
    
    # 先檢查並顯示所有設備的當前 I/O polling 狀態
    print("\nCurrent I/O Polling status for selected devices:")
    print("=" * 60)
    logging.info("Checking I/O Polling status for all selected devices")
    
    device_status_map = {}
    
    with open(output_path, "a") as log_file:
        log_file.write("Initial I/O Polling Status Check:\n")
        log_file.write("-" * 80 + "\n")
    
    for device in nvme_devices:
        try:
            io_poll_path = f"/sys/block/{device}/queue/io_poll"
            
            # 檢查 I/O polling 檔案是否存在
            if not os.path.exists(io_poll_path):
                status = "Not Supported"
                device_status_map[device] = {"status": status, "path": io_poll_path, "supported": False}
                print(f"  {device}: {status} (file not found)")
                logging.warning(f"{device}: I/O polling not supported (file not found: {io_poll_path})")
                with open(output_path, "a") as log_file:
                    log_file.write(f"  {device}: {status} (file not found: {io_poll_path})\n")
                continue
            
            # 讀取目前的 I/O polling 狀態
            try:
                with open(io_poll_path, "r") as f:
                    current_value = f.read().strip()
                if current_value == "1":
                    status = "Enabled"
                elif current_value == "0":
                    status = "Disabled"
                else:
                    status = f"Unknown ({current_value})"
                
                device_status_map[device] = {
                    "status": status,
                    "value": current_value,
                    "path": io_poll_path,
                    "supported": True
                }
                print(f"  {device}: {status} (current value: {current_value})")
                logging.info(f"{device}: I/O polling status = {status} (value: {current_value})")
                with open(output_path, "a") as log_file:
                    log_file.write(f"  {device}: {status} (current value: {current_value}, path: {io_poll_path})\n")
            except Exception as e:
                status = "Unknown (read error)"
                device_status_map[device] = {"status": status, "path": io_poll_path, "supported": True, "error": str(e)}
                print(f"  {device}: {status}")
                logging.warning(f"{device}: Failed to read I/O polling value: {e}")
                with open(output_path, "a") as log_file:
                    log_file.write(f"  {device}: {status} (error: {e})\n")
        
        except Exception as e:
            logging.warning(f"{device}: Error checking I/O polling status: {e}")
            device_status_map[device] = {"status": "Error", "supported": False, "error": str(e)}
            print(f"  {device}: Error checking status")
            with open(output_path, "a") as log_file:
                log_file.write(f"  {device}: Error checking status (error: {e})\n")
    
    with open(output_path, "a") as log_file:
        log_file.write("-" * 80 + "\n\n")
    
    print("=" * 60)
    
    # 詢問使用者是否要設定 I/O Polling
    configure_io_poll = input("\nDo you want to configure I/O Polling? (y/n): ").strip().lower()
    logging.info(f"User input - Configure I/O Polling: {configure_io_poll}")
    
    with open(output_path, "a") as log_file:
        log_file.write(f"User decision - Configure I/O Polling: {configure_io_poll}\n")
    
    if not configure_io_poll.startswith('y'):
        print("Skipping I/O Polling configuration.")
        logging.info("I/O Polling configuration skipped by user")
        with open(output_path, "a") as log_file:
            log_file.write("Result: Configuration skipped by user\n")
            log_file.write(f"{'='*80}\n\n")
        return
    
    # 詢問使用者要啟用還是禁用
    print("\nI/O Polling configuration options:")
    print("  1. Enable I/O Polling")
    print("  2. Disable I/O Polling")
    action_choice = input("Select option (1/2): ").strip()
    
    with open(output_path, "a") as log_file:
        log_file.write(f"User selected option: {action_choice}\n")
        log_file.write("Starting I/O Polling configuration operations:\n")
        log_file.write("-" * 80 + "\n")
    
    if action_choice == "1":
        target_value = "1"
        action_name = "enable"
        logging.info("User selected: Enable I/O Polling")
    elif action_choice == "2":
        target_value = "0"
        action_name = "disable"
        logging.info("User selected: Disable I/O Polling")
    else:
        print("Invalid option. Skipping I/O Polling configuration.")
        logging.warning(f"Invalid option selected: {action_choice}")
        with open(output_path, "a") as log_file:
            log_file.write(f"Error: Invalid option selected ({action_choice}), configuration aborted\n")
            log_file.write(f"{'='*80}\n\n")
        return
    
    # 顯示日誌檔案存放位置
    print(f"\nI/O Polling configuration will be logged to: {output_path}")
    logging.info(f"I/O Polling configuration log file: {output_path}")

    with open(output_path, "a") as log_file:
        for device in nvme_devices:
            try:
                device_info = device_status_map.get(device, {})
                
                # 檢查是否支援
                if not device_info.get("supported", False):
                    logging.warning(f"{device}: I/O polling not supported")
                    log_file.write(f"  [{device}] Result: NOT SUPPORTED (skipped)\n")
                    print(f"{device}: I/O polling not supported, skipping")
                    continue
                
                io_poll_path = device_info.get("path", f"/sys/block/{device}/queue/io_poll")
                current_value = device_info.get("value", "Unknown")
                
                log_file.write(f"  [{device}] Operation: {action_name.upper()} I/O Polling\n")
                log_file.write(f"  [{device}] Current state: {current_value}\n")
                log_file.write(f"  [{device}] Target state: {target_value}\n")
                
                # 如果已經是目標狀態，詢問是否要重新設定
                if current_value == target_value:
                    print(f"{device}: I/O polling is already {action_name}d")
                    user_input = input(f"Do you want to re-{action_name} I/O polling for {device}? (y/n, default: n): ").strip().lower()
                    logging.info(f"{device}: User decision for re-{action_name}: {user_input}")
                    log_file.write(f"  [{device}] Already {action_name}d, user decision: {user_input}\n")
                    if not user_input.startswith('y'):
                        logging.info(f"{device}: Skipping I/O polling re-{action_name} (already {action_name}d)")
                        log_file.write(f"  [{device}] Result: SKIPPED (already {action_name}d, user chose not to re-{action_name})\n")
                        continue

                # 設定 I/O polling
                set_cmd = f"echo {target_value} | sudo tee {io_poll_path}"
                logging.info(f"{action_name.capitalize()}ing I/O polling for {device}: {set_cmd}")
                log_file.write(f"  [{device}] Command: {set_cmd}\n")
                result = subprocess.run(set_cmd, shell=True, capture_output=True, text=True)
                
                if result.returncode == 0:
                    log_file.write(f"  [{device}] Command executed successfully (return code: {result.returncode})\n")
                    # 驗證設定是否成功
                    try:
                        with open(io_poll_path, "r") as f:
                            new_value = f.read().strip()
                        
                        log_file.write(f"  [{device}] Verification read value: {new_value}\n")
                        
                        if new_value == target_value:
                            logging.info(f"{device}: I/O polling {action_name}d successfully (value: {new_value})")
                            log_file.write(f"  [{device}] Result: SUCCESS - {action_name.upper()}D (before: {current_value}, after: {new_value})\n")
                            print(f"{device}: I/O polling {action_name}d successfully (value: {new_value})")
                        else:
                            logging.warning(f"{device}: I/O polling setting may have failed (expected {target_value}, got {new_value})")
                            log_file.write(f"  [{device}] Result: WARNING - Setting may have failed (expected {target_value}, got {new_value})\n")
                            print(f"{device}: I/O polling setting may have failed (expected {target_value}, got {new_value})")
                    except Exception as e:
                        logging.error(f"{device}: Failed to verify I/O polling value: {e}")
                        log_file.write(f"  [{device}] Result: ERROR - Failed to verify value (error: {e})\n")
                        print(f"{device}: Failed to verify I/O polling value")
                else:
                    error_msg = result.stderr.strip() if result.stderr else "Unknown error"
                    logging.error(f"{device}: Failed to {action_name} I/O polling: {error_msg}")
                    log_file.write(f"  [{device}] Result: FAILED - Command execution failed (return code: {result.returncode}, error: {error_msg})\n")
                    if result.stdout:
                        log_file.write(f"  [{device}] Command stdout: {result.stdout}\n")
                    print(f"{device}: Failed to {action_name} I/O polling: {error_msg}")

            except Exception as e:
                logging.error(f"{device}: Error setting I/O polling: {e}")
                log_file.write(f"  [{device}] Result: ERROR - Exception occurred: {e}\n")
                print(f"{device}: Error setting I/O polling: {e}")
        
        # 寫入操作摘要
        log_file.write("-" * 80 + "\n")
        log_file.write(f"Configuration session completed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        log_file.write(f"{'='*80}\n\n")


# 設定 mpstat 監控
def enable_mpstat_monitoring(test_folder_path=None):
    """
    詢問用戶是否啟用 mpstat 監控功能
    
    Args:
        test_folder_path: 測試資料夾路徑，用於記錄日誌
    
    Returns:
        bool: True 表示啟用，False 表示不啟用
    """
    print("\n" + "=" * 60)
    print("mpstat Monitoring Configuration")
    print("=" * 60)
    print("mpstat will monitor CPU usage during FIO tests.")
    print("If enabled, mpstat will run in background for each FIO test.")
    print("Note: This feature is for NVMe devices. If you are not using NVMe, please select 'n'.")
    
    user_input = input("\nDo you want to enable mpstat monitoring? (y/n, default: n): ").strip().lower()
    
    enable_mpstat = user_input.startswith('y') if user_input else False
    monitor_all_cpus = False
    
    if enable_mpstat:
        monitor_input = input("Monitor all CPU cores (ALL) even when NUMA binding is enabled? (y/n, default: n): ").strip().lower()
        monitor_all_cpus = monitor_input.startswith('y') if monitor_input else False
        status_msg = "mpstat monitoring enabled"
        if monitor_all_cpus:
            status_msg += " (monitoring ALL CPUs)"
        print(f"[OK] {status_msg}")
        logging.info(status_msg)
    else:
        print("[SKIP] mpstat monitoring disabled")
        logging.info("mpstat monitoring disabled by user")
    
    # expose selection to callers
    enable_mpstat_monitoring.monitor_all_cpus = monitor_all_cpus
    
    # 記錄到日誌文件
    if test_folder_path:
        mpstat_log_path = os.path.join(test_folder_path, "mpstat_settings.txt")
        os.makedirs(test_folder_path, exist_ok=True)
        
        with open(mpstat_log_path, "w") as log_file:
            log_file.write(f"mpstat Monitoring Configuration\n")
            log_file.write(f"{'='*80}\n")
            log_file.write(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            log_file.write(f"Status: {'Enabled' if enable_mpstat else 'Disabled'}\n")
            if enable_mpstat:
                log_file.write(f"Command Template: mpstat -P <CPU_LIST> 2 > mpstat_<device>_<test_name>_<stage>.txt\n")
                log_file.write(f"Note: CPU_LIST will be set based on NUMA binding or taskset_cpulist\n")
                if monitor_all_cpus:
                    log_file.write(f"      User preference: monitor ALL CPUs regardless of NUMA binding\n")
                else:
                    log_file.write(f"      If NUMA binding is enabled, CPU_LIST will use the bound CPUs\n")
                    log_file.write(f"      Otherwise, CPU_LIST will be 'ALL' to monitor all CPUs\n")
            else:
                enable_mpstat_monitoring.monitor_all_cpus = False
            log_file.write(f"{'='*80}\n\n")
        
        logging.info(f"mpstat configuration log saved to: {mpstat_log_path}")
    
    return enable_mpstat


# 設定 iostat 監控
def enable_iostat_monitoring(test_folder_path=None):
    """
    詢問用戶是否啟用 iostat 監控功能
    
    Args:
        test_folder_path: 測試資料夾路徑，用於記錄日誌
    
    Returns:
        bool: True 表示啟用，False 表示不啟用
    """
    print("\n" + "=" * 60)
    print("iostat Monitoring Configuration")
    print("=" * 60)
    print("iostat will monitor I/O statistics for the selected device during FIO tests.")
    print("If enabled, iostat will run in background for each FIO test.")
    print("Command: iostat -x -d -m 1 /dev/<DEVICE>")
    
    user_input = input("\nDo you want to enable iostat monitoring? (y/n, default: n): ").strip().lower()
    
    enable_iostat = user_input.startswith('y') if user_input else False
    
    if enable_iostat:
        status_msg = "iostat monitoring enabled"
        print(f"[OK] {status_msg}")
        logging.info(status_msg)
    else:
        print("[SKIP] iostat monitoring disabled")
        logging.info("iostat monitoring disabled by user")
    
    # 記錄到日誌文件
    if test_folder_path:
        iostat_log_path = os.path.join(test_folder_path, "iostat_settings.txt")
        os.makedirs(test_folder_path, exist_ok=True)
        
        with open(iostat_log_path, "w") as log_file:
            log_file.write(f"iostat Monitoring Configuration\n")
            log_file.write(f"{'='*80}\n")
            log_file.write(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            log_file.write(f"Status: {'Enabled' if enable_iostat else 'Disabled'}\n")
            if enable_iostat:
                log_file.write(f"Command Template: iostat -x -d -m 1 /dev/<DEVICE> > iostat_<device>_<test_name>_<stage>.txt\n")
                log_file.write(f"Note: DEVICE will be set to the selected SSD device\n")
                log_file.write(f"      -x: Extended statistics\n")
                log_file.write(f"      -d: Device statistics\n")
                log_file.write(f"      -m: Display statistics in MB/s\n")
                log_file.write(f"      1: Update interval (1 second)\n")
            log_file.write(f"{'='*80}\n\n")
        
        logging.info(f"iostat configuration log saved to: {iostat_log_path}")
    
    return enable_iostat
