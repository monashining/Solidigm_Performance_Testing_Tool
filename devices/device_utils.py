import os
import subprocess
import logging
import re
import sys
from utils.os_utils import get_current_os_id 

#初始化
def get_drives():
    """獲取所有可用的儲存裝置（排除系統磁碟）"""
    drive_list = []
    
    # 抓取所有的 disk 裝置（包含 NVMe 和 SATA）
    lsblk_list = os.popen("lsblk -d -n -o NAME,TYPE | awk '$2 == \"disk\"'").read()
    lines = [x.strip().split()[0] for x in lsblk_list.strip().split("\n") if x.strip()]
    
    for drive in lines:
        # 過濾掉 OS 使用的磁碟
        os_drive = os.popen(f'lsblk /dev/{drive}').read()
        if 'root' in os_drive or 'home' in os_drive:
            continue
        
        drive_list.append(drive)

    return list(set(drive_list))

def get_device_info():
    """獲取所有儲存裝置的詳細資訊，包含型號和大小"""
    try:
        # 🔍 取得所有儲存裝置資訊
        result = subprocess.run(
            "lsblk -d -n -o NAME,SIZE,TYPE,MOUNTPOINT",
            shell=True, capture_output=True, text=True, check=True
        )
        device_lines = result.stdout.strip().split("\n")
        if not device_lines:
            print("⚠️ No storage devices found!")
            return []

        all_devices = []
        for line in device_lines:
            parts = line.split()
            name = parts[0]
            size = parts[1] if len(parts) > 1 else "Unknown"
            mountpoint = parts[3] if len(parts) > 3 else ""

            # ❌ 避免列出系統磁碟
            if mountpoint in ["/", "/boot", "/home", "[SWAP]"]:
                continue

            # 取得裝置型號
            model = "Unknown"
            model_path = f"/sys/block/{name}/device/model"
            if os.path.exists(model_path):
                try:
                    with open(model_path, "r") as f:
                        model = f.read().strip()
                except Exception:
                    pass
            elif name.startswith("nvme"):
                try:
                    nvme_res = subprocess.run(
                        f"nvme id-ctrl /dev/{name} | grep 'mn'",
                        shell=True, capture_output=True, text=True
                    )
                    if nvme_res.returncode == 0:
                        model_line = nvme_res.stdout.strip()
                        model = model_line.split(":")[-1].strip()
                except Exception:
                    pass

            all_devices.append({"name": name, "size": size, "model": model})

        return all_devices

    except subprocess.CalledProcessError as e:
        print(f"❌ Error executing lsblk: {e}")
        return []

def display_devices_with_info():
    """顯示所有可用裝置的詳細資訊"""
    devices = get_device_info()
    
    if not devices:
        print("❌ No valid devices found (Boot Drive excluded).")
        return []
    
    print("\n📂 可用裝置列表：")
    for i, device in enumerate(devices, 1):
        print(f"{i}. {device['name']} | SIZE: {device['size']} | MODEL: {device['model']}")
    
    return devices

def select_devices_interactive():
    """互動式選擇設備"""
    devices = display_devices_with_info()
    
    if not devices:
        return []
    
    # 直接讓用戶選擇設備
    print("\n🔍 請輸入要測試的裝置編號（用逗號分隔，例如：1,3，或輸入 'all' 測試所有設備）:")
    try:
        user_input = input("您的選擇: ").strip().lower()
        
        if user_input == 'all':
            selected_devices = [device['name'] for device in devices]
            print(f"✅ 將測試所有設備: {selected_devices}")
            return selected_devices
        
        indices = [int(idx.strip()) for idx in user_input.split(",")]
        
        selected_devices = []
        for idx in indices:
            if 1 <= idx <= len(devices):
                selected_devices.append(devices[idx - 1]['name'])
            else:
                print(f"⚠️ 編號 {idx} 超出範圍，已跳過。")
        
        if not selected_devices:
            print("❌ 沒有選擇有效的設備。")
            return []
        
        print(f"✅ 選擇測試設備: {selected_devices}")
        return selected_devices
        
    except ValueError:
        print("❌ 輸入格式錯誤，請使用數字和逗號，或輸入 'all'。")
        return []

#裝置設定
# **列出所有 NVMe & SATA裝置（排除 Boot Drive）**
def list_all_devices():
    """列出所有 NVMe 和 SATA 裝置，並排除 Boot Drive，同時顯示型號"""
    try:
        # 🔍 取得所有儲存裝置資訊
        result = subprocess.run(
            "lsblk -d -n -o NAME,SIZE,TYPE,MOUNTPOINT",
            shell=True, capture_output=True, text=True, check=True
        )
        device_lines = result.stdout.strip().split("\n")
        if not device_lines:
            print("⚠️ No storage devices found! Exiting.")
            sys.exit(1)

        all_devices = []
        display_idx = 0
        for line in device_lines:
            parts = line.split()
            name = parts[0]
            size = parts[1] if len(parts) > 1 else "Unknown"
            mountpoint = parts[3] if len(parts) > 3 else ""

            # ❌ 避免列出系統磁碟
            if mountpoint in ["/", "/boot", "/home", "[SWAP]"]:
                print(f"⛔ Skipping {name} (mounted as {mountpoint}) - Boot/System Drive")
                continue

            # 取得裝置型號
            model = "Unknown"
            model_path = f"/sys/block/{name}/device/model"
            if os.path.exists(model_path):
                try:
                    with open(model_path, "r") as f:
                        model = f.read().strip()
                except Exception:
                    pass
            elif name.startswith("nvme"):
                try:
                    nvme_res = subprocess.run(
                        f"nvme id-ctrl /dev/{name} | grep 'mn'",
                        shell=True, capture_output=True, text=True
                    )
                    if nvme_res.returncode == 0:
                        model_line = nvme_res.stdout.strip()
                        model = model_line.split(":")[-1].strip()
                except Exception:
                    pass

            all_devices.append({"name": name, "size": size})
            print(f"[{display_idx}] {name} | SIZE: {size} | MODEL: {model}")
            display_idx += 1

        if not all_devices:
            print("❌ No valid devices found (Boot Drive excluded). Exiting.")
            sys.exit(1)

        return all_devices

    except subprocess.CalledProcessError as e:
        print(f"❌ Error executing lsblk: {e}")
        sys.exit(1)

#裝置設定
# **讓使用者手動選擇 NVMe & SATA 裝置**
def select_storage_devices(devices):
    print("\n🔍 Enter the indices of the devices to test (comma-separated, e.g., 0,2):")
    indices = input("Your selection: ").split(",")

    selected_devices = []
    try:
        for idx in indices:
            idx = int(idx.strip())
            if 0 <= idx < len(devices):
                selected_devices.append(devices[idx]["name"])
            else:
                print(f"⚠️ Index {idx} is out of range. Skipping.")

        if not selected_devices:
            print("❌ No valid devices selected. Exiting.")
            sys.exit(1)

        return selected_devices

    except ValueError:
        print("❌ Invalid input. Exiting.")
        sys.exit(1)

#裝置設定        
# **裝置設定**
def run_security_erase(selected_devices):
    """執行安全清除（根據裝置類型區分 NVMe 和 SATA）
    返回: True 表示執行了格式化，False 表示跳過了格式化
    """
    # 詢問使用者是否要執行 Security Erase
    enable_security_erase = input("Do you want to execute Security Erase (format SSD)? (y/n, default:y): ").strip().lower()
    if not enable_security_erase.startswith('y') and enable_security_erase != '':
        print("Skipping Security Erase configuration.")
        logging.info("Skipping Security Erase configuration.")
        return False  # 返回 False 表示跳過了格式化
    
    print("Executing Security Erase on selected devices...")
    logging.info("Executing Security Erase on selected devices...")
    
    for device in selected_devices:
        device_path = f"/dev/{device}"

        is_nvme = device.startswith("nvme")

        if is_nvme:
            logging.info(f"🔍 Checking device {device}: NVMe SSD")
            try:
                logging.info(f"🔹 Running nvme format on {device}...")
                subprocess.run(f"nvme format {device_path} -s 1 -n 1", shell=True, check=True)
                logging.info(f"✅ nvme format completed on {device}.")
            except subprocess.CalledProcessError:
                logging.error(f"❌ nvme format failed for {device}, trying blkdiscard...")
                try:
                    subprocess.run(f"blkdiscard {device_path}", shell=True, check=True)
                    logging.info(f"✅ blkdiscard completed on {device}.")
                except subprocess.CalledProcessError as e:
                    logging.error(f"❌ blkdiscard also failed for {device}: {e}")

        else:
            try:
                result = subprocess.run(f"lsblk -no ROTA {device_path}", shell=True, capture_output=True, text=True)
                is_rotational = result.stdout.strip()

                if is_rotational == "0":
                    logging.info(f"🔍 Checking device {device}: SATA SSD")
                    try:
                        logging.info(f"🔹 Running hdparm secure erase on {device}...")
                        subprocess.run(f"hdparm --user-master u --security-set-pass NULL {device_path}", shell=True, check=True)
                        subprocess.run(f"hdparm --user-master u --security-erase NULL {device_path}", shell=True, check=True)
                        logging.info(f"✅ hdparm secure erase completed on {device}.")
                    except subprocess.CalledProcessError as e:
                        logging.error(f"❌ hdparm secure erase failed for {device}: {e}")
                else:
                    logging.warning(f"⚠️ Device {device} is an HDD, skipping secure erase.")

            except subprocess.CalledProcessError as e:
                logging.error(f"❌ 無法判斷裝置 {device} 類型: {e}")
    
    # 返回 True 表示執行了格式化
    return True

#裝置設定
# **設定中斷合併**
"""
    Core allocation strategy: dynamic average distribution
    - The previous version used fixed ratios or manual calculations, which could lead to overlapping or uneven CPU core assignments.
    - This version dynamically calculates the total number of cores per NUMA node and evenly distributes them across all devices under that node.
    - If there are leftover cores (due to division remainders), they are assigned one by one to devices in order.
    Goal: maximize core utilization, avoid contention, and improve performance isolation.
"""

def get_taskset_commands(output_log_dir=None):

    # 取得所有待測 SSD 裝置（會排除掉 OS 磁碟）
    all_drives = get_drives()
    cpu_0_drives, cpu_1_drives = [], []         # 分別存放 NUMA node 0 和 1 的裝置
    device_numa_map = {}                        # 記錄每顆裝置對應的 NUMA node

    # 判斷每個 SSD 所屬的 NUMA node（根據 PCIe bus ID）
    for drive in all_drives:
        drive_readlink = os.popen('readlink -e /sys/class/nvme/%s' % drive[0:-2]).read()
        bus_id = [x.strip() for x in drive_readlink.split('/')][-3]
        drive_numa = os.popen('lspci -vvv -s %s | grep -i numa' % bus_id).read()
        if 'node: 0' in drive_numa:
            cpu_0_drives.append(drive)
            device_numa_map[drive] = 0
        else:
            cpu_1_drives.append(drive)
            device_numa_map[drive] = 1

    # 初始化 task_set 字典來儲存每顆裝置對應的 taskset 指令
    task_set = {}

    # 解析每個 NUMA node 的 CPU core 編號區間（例如：196-213）
    cpu0_code_total = os.popen('lscpu | grep "NUMA node0" | grep CPU | awk -F ":" \'{print $NF}\'').read().strip()
    cpu1_code_total = os.popen('lscpu | grep "NUMA node1" | grep CPU | awk -F ":" \'{print $NF}\'').read().strip()
    cpu0_code_list = [x.strip() for x in cpu0_code_total.split(',')]
    cpu1_code_list = [x.strip() for x in cpu1_code_total.split(',')]

    # 分配核心：依據每個 NUMA node 的核心數平均分給該 node 底下的裝置
    def allocate_taskset(cpu_code_list, drives, numa_node):
        if not drives:
            return
        core_range = cpu_code_list[0].split('-')             # 只取第一段範圍（例如 196-213）
        core_start = int(core_range[0])
        core_end = int(core_range[1])
        total_cores = core_end - core_start + 1              # 計算總核心數
        cores_per_drive = total_cores // len(drives)         # 每顆裝置平均分配核心數
        extra = total_cores % len(drives)                    # 有剩下的核心就一個一個補上
        start = core_start
        for drive in drives:
            end = start + cores_per_drive - 1
            if extra > 0:
                end += 1
                extra -= 1
            task_set[drive] = f'taskset -c {start}-{end}'    # 儲存分配結果
            print(f'{drive} (NUMA node {numa_node}): {task_set[drive]}')
            start = end + 1

    # 執行核心分配
    allocate_taskset(cpu0_code_list, cpu_0_drives, 0)
    allocate_taskset(cpu1_code_list, cpu_1_drives, 1)

    # 將分配結果寫入 log 檔（預設為當前目錄，或由呼叫方指定）
    output_dir = output_log_dir if output_log_dir else "."
    log_path = os.path.join(output_dir, "CPU_Core_Binding.txt")
    with open(log_path, 'w') as f:
        for drive, cmd in task_set.items():
            f.write(f'{drive} (NUMA node {device_numa_map[drive]}): {cmd}\n')
    print(f"CPU core binding has been saved to: {log_path}")

    # 回傳分配結果（task_set）與 NUMA 對應關係（device_numa_map）
    return task_set, device_numa_map









