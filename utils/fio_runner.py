import os
import logging
import subprocess
import json
import time
from datetime import datetime
from utils.file_utils import write_to_csv, write_qos_to_csv, write_to_csv_fallback, write_qos_to_csv_fallback, sanitize_folder_name
from devices.pcie_utils import get_pcie_bdf

# 確保 /usr/local/bin 在 PATH 中，讓從源碼安裝的 fio 可以被找到
_current_path = os.environ.get("PATH", "")
if "/usr/local/bin" not in _current_path.split(os.pathsep):
    new_path = "/usr/local/bin" + (os.pathsep + _current_path if _current_path else "")
    os.environ["PATH"] = new_path
    logging.info(f"自動將 /usr/local/bin 加入 PATH，新的 PATH 為: {new_path}")

# 移除 log_path 與 logging.basicConfig 設定，只保留 logging.info/debug/error 呼叫

def get_device_numa_node(device):
    """
    檢測指定設備所在的 NUMA NODE，並輸出詳細的系統 NUMA 資訊
    
    Args:
        device (str): 設備名稱，例如 'nvme0n1', 'sda'
    
    Returns:
        int: NUMA NODE 編號，如果檢測失敗則返回 0
    """
    logging.info(f"開始檢測設備 {device} 的 NUMA NODE...")
    
    # 1. 首先嘗試獲取設備的 BDF 和 PCIe 拓撲資訊（優先使用已封裝的方法）
    device_bdf = None
    device_numa_node = None
    
    try:
        # 優先透過 pcie_utils 取得 BDF
        try:
            bdf_map = get_pcie_bdf([device])
            bdf_val = (bdf_map or {}).get(device)
            if bdf_val and bdf_val != "BDF_NOT_FOUND":
                device_bdf = bdf_val
                logging.info(f"Found BDF for {device} via pcie_utils: {device_bdf}")
                # 嘗試由 /sys/bus/pci/devices/<BDF>/numa_node 直接取得 NUMA node
                sysfs_numa = f"/sys/bus/pci/devices/{device_bdf}/numa_node"
                if os.path.exists(sysfs_numa):
                    try:
                        with open(sysfs_numa, 'r') as f:
                            node_str = f.read().strip()
                        node_int = int(node_str)
                        if node_int >= 0:
                            logging.info(f"Detected NUMA node for {device} from sysfs: {node_int}")
                            return node_int
                    except Exception as e:
                        logging.warning(f"Failed reading NUMA node from {sysfs_numa}: {e}")
        except Exception as e:
            logging.warning(f"get_pcie_bdf failed for {device}: {e}")

        if device.startswith("nvme"):
            # 對於 NVMe 設備，使用 nvme list 獲取詳細資訊
            logging.info(f"檢測 NVMe 設備 {device} 的 PCIe 拓撲...")
            result = subprocess.run(
                f"nvme list -o json", 
                shell=True, 
                capture_output=True, 
                text=True, 
                timeout=10
            )
            
            if result.returncode == 0:
                try:
                    import json
                    nvme_data = json.loads(result.stdout)
                    for nvme_device in nvme_data.get('Devices', []):
                        if nvme_device.get('DevicePath', '').endswith(device):
                            device_bdf = nvme_device.get('PCIe', {}).get('BDF', 'N/A')
                            logging.info(f"NVMe 設備 {device} 的 BDF: {device_bdf}")
                            break
                except Exception as e:
                    logging.warning(f"解析 nvme list 輸出時發生錯誤: {e}")
            
            # 如果無法通過 nvme list 獲取，嘗試通過 sysfs
            if not device_bdf or device_bdf == 'N/A':
                logging.info(f"嘗試通過 sysfs 獲取 {device} 的 BDF...")
                try:
                    # 獲取 nvme 設備的 PCIe 路徑
                    nvme_path = f"/sys/class/nvme/{device}"
                    if os.path.exists(nvme_path):
                        # 尋找 PCIe 設備路徑
                        for item in os.listdir(nvme_path):
                            if item.startswith('nvme'):
                                pcie_path = os.path.join(nvme_path, item)
                                if os.path.exists(pcie_path):
                                    # 獲取 PCIe 設備的 NUMA 節點
                                    numa_path = os.path.join(pcie_path, 'numa_node')
                                    if os.path.exists(numa_path):
                                        with open(numa_path, 'r') as f:
                                            device_numa_node = int(f.read().strip())
                                            logging.info(f"通過 sysfs 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                            return device_numa_node
                except Exception as e:
                    logging.warning(f"通過 sysfs 檢測 NUMA NODE 時發生錯誤: {e}")
        
        # 對於 SATA 設備，嘗試獲取 SCSI 拓撲資訊
        elif device.startswith("sd"):
            logging.info(f"檢測 SATA 設備 {device} 的 NUMA NODE（使用多種方法）...")
            try:
                # 方法 1: 嘗試 /sys/class/block/{device}/device/numa_node
                scsi_path = f"/sys/class/block/{device}/device"
                if os.path.exists(scsi_path):
                    numa_path = os.path.join(scsi_path, 'numa_node')
                    if os.path.exists(numa_path):
                        with open(numa_path, 'r') as f:
                            node_str = f.read().strip()
                            device_numa_node = int(node_str)
                            if device_numa_node >= 0:  # -1 表示無法確定
                                logging.info(f"[方法1] 通過 sysfs 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                return device_numa_node
                            else:
                                logging.debug(f"[方法1] SATA 設備 {device} 的 NUMA NODE 為 {device_numa_node}（無法確定）")
                
                # 方法 2: 嘗試 /sys/block/{device}/device/numa_node
                block_path = f"/sys/block/{device}/device"
                if os.path.exists(block_path):
                    numa_path = os.path.join(block_path, 'numa_node')
                    if os.path.exists(numa_path):
                        with open(numa_path, 'r') as f:
                            node_str = f.read().strip()
                            device_numa_node = int(node_str)
                            if device_numa_node >= 0:
                                logging.info(f"[方法2] 通過 sysfs (/sys/block) 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                return device_numa_node
                            else:
                                logging.debug(f"[方法2] SATA 設備 {device} 的 NUMA NODE 為 {device_numa_node}（無法確定）")
                
                # 方法 3: 嘗試通過 SCSI host 查找
                try:
                    import glob
                    host_dirs = glob.glob(f"/sys/class/block/{device}/device/../../host*")
                    for host_dir in host_dirs:
                        numa_path = os.path.join(host_dir, 'numa_node')
                        if os.path.exists(numa_path):
                            with open(numa_path, 'r') as f:
                                node_str = f.read().strip()
                                device_numa_node = int(node_str)
                                if device_numa_node >= 0:
                                    logging.info(f"[方法3] 通過 SCSI host 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                    return device_numa_node
                except Exception as e:
                    logging.debug(f"[方法3] 通過 SCSI host 檢測 NUMA NODE 時發生錯誤: {e}")
                
                # 方法 4: 通過 readlink 查找設備的實際路徑，然後向上查找 PCIe 控制器
                try:
                    import glob
                    # 獲取設備的實際路徑
                    device_link = f"/sys/class/block/{device}"
                    if os.path.exists(device_link):
                        # 讀取符號鏈接
                        real_path = os.path.realpath(device_link)
                        logging.debug(f"[方法4] {device} 的實際路徑: {real_path}")
                        
                        # 向上查找，尋找 PCIe 設備或 NUMA node
                        current_path = real_path
                        for _ in range(10):  # 最多向上查找 10 層
                            numa_path = os.path.join(current_path, 'numa_node')
                            if os.path.exists(numa_path):
                                with open(numa_path, 'r') as f:
                                    node_str = f.read().strip()
                                    device_numa_node = int(node_str)
                                    if device_numa_node >= 0:
                                        logging.info(f"[方法4] 通過路徑向上查找檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                        return device_numa_node
                            
                            # 檢查是否到達 PCIe 設備
                            if 'pci' in current_path.lower():
                                # 嘗試查找 PCIe 設備的 NUMA node
                                pci_numa_paths = [
                                    os.path.join(current_path, 'numa_node'),
                                    os.path.join(os.path.dirname(current_path), 'numa_node')
                                ]
                                for pci_numa_path in pci_numa_paths:
                                    if os.path.exists(pci_numa_path):
                                        with open(pci_numa_path, 'r') as f:
                                            node_str = f.read().strip()
                                            device_numa_node = int(node_str)
                                            if device_numa_node >= 0:
                                                logging.info(f"[方法4] 通過 PCIe 路徑檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                                return device_numa_node
                            
                            parent = os.path.dirname(current_path)
                            if parent == current_path:  # 已到達根目錄
                                break
                            current_path = parent
                except Exception as e:
                    logging.debug(f"[方法4] 通過路徑向上查找檢測 NUMA NODE 時發生錯誤: {e}")
                
                # 方法 5: 通過 SCSI host 編號查找對應的 SATA/AHCI 控制器
                try:
                    # 獲取 SCSI host 編號
                    host_file = os.path.join(scsi_path, 'host')
                    if os.path.exists(host_file):
                        with open(host_file, 'r') as f:
                            host_num = f.read().strip()
                        
                        # 查找對應的 SCSI host
                        scsi_host_path = f"/sys/class/scsi_host/host{host_num}"
                        if os.path.exists(scsi_host_path):
                            # 向上查找 PCIe 設備
                            host_real_path = os.path.realpath(scsi_host_path)
                            current_path = host_real_path
                            for _ in range(10):
                                numa_path = os.path.join(current_path, 'numa_node')
                                if os.path.exists(numa_path):
                                    with open(numa_path, 'r') as f:
                                        node_str = f.read().strip()
                                        device_numa_node = int(node_str)
                                        if device_numa_node >= 0:
                                            logging.info(f"[方法5] 通過 SCSI host {host_num} 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                            return device_numa_node
                                
                                parent = os.path.dirname(current_path)
                                if parent == current_path:
                                    break
                                current_path = parent
                except Exception as e:
                    logging.debug(f"[方法5] 通過 SCSI host 查找控制器時發生錯誤: {e}")
                
                # 方法 6: 通過 lspci 查找 SATA/AHCI 控制器
                try:
                    # 獲取設備的 SCSI host 編號
                    host_file = os.path.join(scsi_path, 'host')
                    if os.path.exists(host_file):
                        with open(host_file, 'r') as f:
                            host_num = f.read().strip()
                        
                        # 查找 SCSI host 對應的 PCIe 設備
                        scsi_host_path = f"/sys/class/scsi_host/host{host_num}"
                        if os.path.exists(scsi_host_path):
                            # 查找 PCIe 設備路徑
                            pci_paths = glob.glob(f"{scsi_host_path}/../../*")
                            for pci_path in pci_paths:
                                if 'pci' in pci_path.lower() or '0000:' in pci_path:
                                    numa_path = os.path.join(pci_path, 'numa_node')
                                    if os.path.exists(numa_path):
                                        with open(numa_path, 'r') as f:
                                            node_str = f.read().strip()
                                            device_numa_node = int(node_str)
                                            if device_numa_node >= 0:
                                                logging.info(f"[方法6] 通過 lspci/PCIe 路徑檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                                return device_numa_node
                except Exception as e:
                    logging.debug(f"[方法6] 通過 lspci 查找控制器時發生錯誤: {e}")
                    
            except Exception as e:
                logging.warning(f"通過 sysfs 檢測 SATA 設備 NUMA NODE 時發生錯誤: {e}")
    
    except Exception as e:
        logging.warning(f"檢測設備拓撲時發生錯誤: {e}")
    
    # 2. 如果無法直接檢測到設備的 NUMA NODE，則分析系統 NUMA 拓撲
    logging.info(f"無法直接檢測設備 NUMA NODE，開始分析系統 NUMA 拓撲...")
    
    # 收集系統 NUMA 拓撲資訊
    numa_info = {}
    
    try:
        # 方法 1: 使用 numactl --hardware 檢查
        logging.info(f"執行 numactl --hardware 檢查系統 NUMA 拓撲...")
        result = subprocess.run(
            "numactl --hardware", 
            shell=True, 
            capture_output=True, 
            text=True, 
            timeout=10
        )
        
        if result.returncode == 0:
            logging.info(f"成功執行 numactl --hardware")
            logging.info(f"numactl --hardware 完整輸出:")
            logging.info("=" * 60)
            for line in result.stdout.strip().split('\n'):
                logging.info(f"   {line}")
            logging.info("=" * 60)
            
            # 解析 NUMA 拓撲資訊
            numa_info['numactl_output'] = result.stdout
            numa_info['numa_nodes'] = []
            
            # 尋找 NUMA 節點資訊
            current_node = None
            for line in result.stdout.split('\n'):
                if line.startswith('available:'):
                    # 解析可用的 NUMA 節點
                    try:
                        nodes_text = line.split(':')[1].strip()
                        # 處理 "available: 2 nodes (0-1)" 格式
                        if 'nodes' in nodes_text:
                            # 提取括號內的節點範圍
                            import re
                            match = re.search(r'\((\d+-\d+)\)', nodes_text)
                            if match:
                                node_range = match.group(1)
                                start, end = map(int, node_range.split('-'))
                                numa_info['available_nodes'] = list(range(start, end + 1))
                            else:
                                # 如果沒有找到範圍，嘗試直接解析數字
                                numbers = re.findall(r'\d+', nodes_text)
                                numa_info['available_nodes'] = [int(n) for n in numbers]
                        else:
                            # 直接解析數字
                            nodes = nodes_text.split()
                            numa_info['available_nodes'] = [int(n) for n in nodes if n.isdigit()]
                        logging.info(f"可用的 NUMA 節點: {numa_info['available_nodes']}")
                    except Exception as e:
                        logging.warning(f"解析 available 行時發生錯誤: {e}")
                        numa_info['available_nodes'] = []
                
                elif line.startswith('node ') and not line.startswith('node distances:'):
                    # 解析 NUMA 節點詳細資訊（排除 distances 行）
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            current_node = int(parts[1])
                            numa_info['numa_nodes'].append(current_node)
                            logging.info(f"發現 NUMA 節點: {current_node}")
                        except ValueError:
                            # 如果不是數字，跳過這行
                            logging.debug(f"跳過非節點行: {line}")
                            continue
                
                elif current_node is not None and 'cpus:' in line:
                    # 解析 CPU 核心分配
                    cpus = line.split(':')[1].strip()
                    numa_info.setdefault('cpu_allocation', {})[current_node] = cpus
                    logging.info(f"NUMA 節點 {current_node} 的 CPU 核心: {cpus}")
                
                elif current_node is not None and 'size:' in line:
                    # 解析記憶體大小
                    size = line.split(':')[1].strip()
                    numa_info.setdefault('memory_allocation', {})[current_node] = size
                    logging.info(f"NUMA 節點 {current_node} 的記憶體: {size}")
            
            # 檢查是否有多個 NUMA NODE
            if len(numa_info['numa_nodes']) > 1:
                logging.info(f"檢測到多個 NUMA NODE: {numa_info['numa_nodes']}")
                
                # 智能選擇 NUMA NODE
                if device.startswith("nvme"):
                    if device_bdf and device_bdf != 'N/A':
                        # 如果有 BDF 資訊，嘗試分析 PCIe 拓撲
                        logging.info(f"分析 NVMe 設備 {device} 的 BDF: {device_bdf}")
                        
                        # 嘗試通過 lspci 獲取更詳細的 PCIe 拓撲資訊
                        try:
                            lspci_result = subprocess.run(
                                f"lspci -vvv -s {device_bdf}", 
                                shell=True, 
                                capture_output=True, 
                                text=True, 
                                timeout=10
                            )
                            
                            if lspci_result.returncode == 0:
                                lspci_output = lspci_result.stdout
                                logging.info(f"lspci 輸出: {lspci_output}")
                                
                                # 分析 PCIe 拓撲，通常 BDF 格式為 XX:XX.X
                                # 第一個數字通常表示 PCIe 根複合體，可能對應 NUMA 節點
                                if ':' in device_bdf:
                                    pcie_root = device_bdf.split(':')[0]
                                    try:
                                        pcie_root_num = int(pcie_root, 16)
                                        # 根據 PCIe 根複合體選擇 NUMA 節點
                                        if pcie_root_num < 0x80:  # 通常 0x00-0x7F 對應第一個 CPU 插槽
                                            selected_node = 0
                                            logging.info(f"根據 BDF {device_bdf} (PCIe 根 0x{pcie_root}) 選擇 NUMA NODE 0")
                                        else:
                                            selected_node = 1 if 1 in numa_info['numa_nodes'] else 0
                                            logging.info(f"根據 BDF {device_bdf} (PCIe 根 0x{pcie_root}) 選擇 NUMA NODE {selected_node}")
                                    except ValueError:
                                        # 如果無法解析，使用預設邏輯
                                        selected_node = 0
                                        logging.info(f"無法解析 BDF {device_bdf}，使用預設 NUMA NODE 0")
                                else:
                                    selected_node = 0
                                    logging.info(f"BDF 格式異常 {device_bdf}，使用預設 NUMA NODE 0")
                            else:
                                selected_node = 0
                                logging.info(f"lspci 執行失敗，使用預設 NUMA NODE 0")
                        except Exception as e:
                            logging.warning(f"分析 PCIe 拓撲時發生錯誤: {e}")
                            selected_node = 0
                            logging.info(f"使用預設 NUMA NODE 0")
                    else:
                        selected_node = 0
                        logging.info(f"NVMe 設備 {device} 無 BDF 資訊，使用預設 NUMA NODE 0")
                else:
                    # SATA 設備的選擇邏輯
                    selected_node = 1 if 1 in numa_info['numa_nodes'] else 0
                    logging.info(f"SATA 設備 {device} 選擇 NUMA NODE {selected_node}")
                
                # 輸出詳細的綁定資訊
                logging.info(f"最終選擇: 設備 {device} 綁定到 NUMA NODE {selected_node}")
                if device_bdf and device_bdf != 'N/A':
                    logging.info(f"BDF: {device_bdf}")
                if 'cpu_allocation' in numa_info and selected_node in numa_info['cpu_allocation']:
                    logging.info(f"CPU 核心: {numa_info['cpu_allocation'][selected_node]}")
                if 'memory_allocation' in numa_info and selected_node in numa_info['memory_allocation']:
                    logging.info(f"記憶體: {numa_info['memory_allocation'][selected_node]}")
                
                return selected_node
            else:
                logging.info(f"檢測到單一 NUMA NODE: {numa_info['numa_nodes']}")
                return 0
                
        else:
            logging.warning(f"numactl --hardware 執行失敗: {result.stderr}")
            
    except subprocess.TimeoutExpired:
        logging.error(f"numactl 命令執行超時")
    except Exception as e:
        logging.error(f"執行 numactl 時發生錯誤: {e}")
    
    try:
        # 方法 2: 使用 lscpu 檢查
        logging.info(f"執行 lscpu 檢查系統 CPU 和 NUMA 資訊...")
        result = subprocess.run(
            "lscpu", 
            shell=True, 
            capture_output=True, 
            text=True, 
            timeout=10
        )
        
        if result.returncode == 0:
            logging.info(f"成功執行 lscpu")
            logging.info(f"lscpu 完整輸出:")
            logging.info("=" * 60)
            for line in result.stdout.strip().split('\n'):
                logging.info(f"   {line}")
            logging.info("=" * 60)
            
            # 解析 lscpu 輸出
            numa_info['lscpu_output'] = result.stdout
            
            # 檢查 NUMA 節點數量
            if "NUMA node(s):" in result.stdout:
                numa_line = [line for line in result.stdout.split('\n') if "NUMA node(s):" in line]
                if numa_line:
                    numa_count = int(numa_line[0].split(':')[1].strip())
                    logging.info(f"lscpu 檢測到 {numa_count} 個 NUMA NODE")
                    
                    if numa_count > 1:
                        # 多 NUMA 系統，智能選擇
                        if device.startswith("nvme"):
                            if device_bdf and device_bdf != 'N/A':
                                # 根據 BDF 選擇 NUMA NODE
                                if ':' in device_bdf:
                                    pcie_root = device_bdf.split(':')[0]
                                    try:
                                        pcie_root_num = int(pcie_root, 16)
                                        if pcie_root_num < 0x80:
                                            selected_node = 0
                                            logging.info(f"lscpu: 根據 BDF {device_bdf} 選擇 NUMA NODE 0")
                                        else:
                                            selected_node = 1 if 1 in numa_info.get('available_nodes', []) else 0
                                            logging.info(f"lscpu: 根據 BDF {device_bdf} 選擇 NUMA NODE {selected_node}")
                                    except ValueError:
                                        selected_node = 0
                                        logging.info(f"lscpu: 無法解析 BDF {device_bdf}，使用預設 NUMA NODE 0")
                                else:
                                    selected_node = 0
                                    logging.info(f"lscpu: BDF 格式異常，使用預設 NUMA NODE 0")
                            else:
                                selected_node = 0
                                logging.info(f"lscpu: NVMe 設備 {device} 無 BDF 資訊，選擇 NUMA NODE 0")
                        else:
                            selected_node = 1 if 1 in numa_info.get('available_nodes', []) else 0
                            logging.info(f"lscpu: SATA 設備 {device} 選擇 NUMA NODE {selected_node}")
                        
                        logging.info(f"lscpu 最終選擇: 設備 {device} 綁定到 NUMA NODE {selected_node}")
                        if device_bdf and device_bdf != 'N/A':
                            logging.info(f"BDF: {device_bdf}")
                        return selected_node
                    else:
                        logging.info(f"lscpu: 檢測到單一 NUMA NODE")
                        return 0
                        
        else:
            logging.warning(f"lscpu 執行失敗: {result.stderr}")
            
    except subprocess.TimeoutExpired:
        logging.error(f"lscpu 命令執行超時")
    except Exception as e:
        logging.error(f"執行 lscpu 時發生錯誤: {e}")
    
    # 如果所有方法都失敗，返回預設值
    logging.warning(f"無法檢測 NUMA NODE，使用預設值 0")
    logging.info(f"將使用預設 NUMA NODE 0 進行綁定")
    return 0


def test_numa_detection():
    """
    測試 NUMA NODE 檢測功能
    這個函數可以用來驗證檢測邏輯是否正確
    """
    test_devices = ["nvme0n1", "sda", "nvme1n1", "sdb"]
    
    print("開始測試 NUMA NODE 檢測功能...")
    print("=" * 50)
    
    for device in test_devices:
        print(f"\n📱 測試設備: {device}")
        numa_node = get_device_numa_node(device)
        print(f"檢測結果: NUMA NODE {numa_node}")
        
        # 測試 numactl 命令生成
        if numa_node is not None:
            test_fio_cmd = "fio --name=test --filename=/dev/test --rw=read --bs=4k --size=1M"
            numactl_cmd = f"numactl --cpunodebind={numa_node} --membind={numa_node} {test_fio_cmd}"
            print(f"生成的 numactl 命令: {numactl_cmd}")
        else:
            print(f"無法檢測 NUMA NODE")
    
    print("\n" + "=" * 50)
    print("✅ NUMA NODE 檢測測試完成")


def parse_fio_output(stdout):
    """
    從 FIO 輸出文字解析 Bandwidth (MB/s) 與 IOPS
    """
    import re
    # 解析 Bandwidth (MB/s) - 支援多種格式
    # 優先尋找 MiB/s 格式，然後是 MB/s 格式
    bw_match = re.search(r'bw=([\d\.]+)MiB/s', stdout)
    if bw_match:
        mib = float(bw_match.group(1))
        mb = mib * 1.048576
        bandwidth = f"{mb:.2f}MB/s"
    else:
        # 如果沒有 MiB/s，嘗試尋找 MB/s 格式
        bw_match = re.search(r'bw=([\d\.]+)MB/s', stdout)
        if bw_match:
            mb = float(bw_match.group(1))
            bandwidth = f"{mb:.2f}MB/s"
        else:
            # 嘗試尋找 GiB/s 格式
            bw_match = re.search(r'bw=([\d\.]+)GiB/s', stdout)
            if bw_match:
                gib = float(bw_match.group(1))
                mb = gib * 1073.741824  # 1 GiB = 1073.741824 MB
                bandwidth = f"{mb:.2f}MB/s"
            else:
                # 其他單位：KiB/s、kB/s、KB/s、B/s
                kb_match = re.search(r'bw=([\d\.]+)KiB/s', stdout)
                if kb_match:
                    kib = float(kb_match.group(1))
                    mb = (kib / 1024.0)  # 1 MiB = 1024 KiB → 1 MB ≈ 1.048576 MiB，此處以 1 MiB=1.048576 MB 已在上方處理，KiB 直接換 MB 使用 1024
                    bandwidth = f"{mb:.2f}MB/s"
                else:
                    kb_match = re.search(r'bw=([\d\.]+)[kK][bB]/s', stdout)
                    if kb_match:
                        kb = float(kb_match.group(1))
                        mb = kb / 1000.0  # 1 MB = 1000 kB（十進位）
                        bandwidth = f"{mb:.2f}MB/s"
                    else:
                        b_match = re.search(r'bw=([\d\.]+)[bB]/s', stdout)
                        if b_match:
                            bps = float(b_match.group(1))
                            mb = bps / (1000.0 * 1000.0)  # 轉 MB/s（十進位）
                            bandwidth = f"{mb:.2f}MB/s"
                        else:
                            bandwidth = None
    
    # 解析 IOPS - 支援多種格式
    # 格式 1: IOPS=12345k (在 READ/WRITE 行中)
    iops_match = re.search(r'IOPS=([\d\.]+)[kK]?', stdout)
    if not iops_match:
        # 格式 2: iops=12345 (在詳細統計中)
        iops_match = re.search(r'iops\s*:\s*([\d\.]+)[kK]?', stdout)
    if not iops_match:
        # 格式 3: IOPS: 12345 (在總結行中)
        iops_match = re.search(r'IOPS[:\s]+([\d\.]+)[kK]?', stdout)
    
    if iops_match:
        iops_val = iops_match.group(1)
        if 'k' in iops_match.group(0).lower():
            iops = int(float(iops_val) * 1000)
        else:
            iops = int(float(iops_val))
    else:
        iops = None
    return bandwidth, iops


def start_mpstat_monitoring(result_folder, device, test_name, cpu_list="ALL", enable_mpstat=False, stage_name=""):
    """
    啟動 mpstat 監控進程
    
    Args:
        result_folder: 結果資料夾路徑
        device: 設備名稱
        test_name: 測試名稱
        cpu_list: 要監控的 CPU 列表（默認 "ALL"）
        enable_mpstat: 是否啟用 mpstat
        stage_name: 階段名稱（如 "Sequential_Prefill", "Random_Prefill" 等），用於文件名
    
    Returns:
        subprocess.Popen 對象或 None（如果未啟用或啟動失敗）
    """
    if not enable_mpstat:
        return None
    
    try:
        # 創建專門的 mpstat 資料夾
        if stage_name:
            mpstat_log_folder = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_{stage_name}_mpstat_log"))
        else:
            mpstat_log_folder = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_mpstat_log"))
        os.makedirs(mpstat_log_folder, exist_ok=True)
        
        if stage_name:
            mpstat_output_file = os.path.join(mpstat_log_folder, f"mpstat_{device}_{test_name}_{stage_name}.txt")
        else:
            mpstat_output_file = os.path.join(mpstat_log_folder, f"mpstat_{device}_{test_name}.txt")
        
        # 構建 mpstat 命令：每2秒記錄一次，使用 nohup 確保背景執行
        # 使用 nohup 和 & 確保 mpstat 在背景持續運行，即使父進程被終止
        # 2>&1 將錯誤輸出也重定向到文件
        mpstat_cmd = f"nohup mpstat -P {cpu_list} 2 > {mpstat_output_file} 2>&1 &"
        
        # 記錄實際使用的命令到 mpstat_settings.txt
        mpstat_log_path = os.path.join(result_folder, "mpstat_settings.txt")
        stage_display = stage_name if stage_name else "FIO_test"
        
        # 先記錄到日誌文件（在啟動前記錄）
        if os.path.exists(mpstat_log_path):
            try:
                with open(mpstat_log_path, "a") as log_file:
                    log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting mpstat monitoring for {stage_display}\n")
                    log_file.write(f"ACTUAL_CMD: {mpstat_cmd}\n")  # 使用特殊標記以便解析
                    log_file.write(f"  Output file: {mpstat_output_file}\n")
                    log_file.write(f"  CPU list: {cpu_list}\n")
                    log_file.write(f"{'-'*80}\n\n")
            except Exception as e:
                logging.warning(f"Failed to write mpstat command to log: {e}")
        
        # 輸出到控制台和日誌
        logging.info(f"Starting mpstat monitoring for {stage_name or 'FIO test'}: {mpstat_cmd}")
        print(f"[INFO] Starting mpstat monitoring: {mpstat_cmd}")
        print(f"[INFO] mpstat command: {mpstat_cmd}")
        print(f"[INFO] mpstat output: {mpstat_output_file}")
        
        # 使用 nohup 在背景執行命令，並獲取 PID
        try:
            # 直接執行 nohup 命令
            exec_result = subprocess.run(mpstat_cmd, shell=True, capture_output=True, text=True, timeout=5)
            
            # 等待一小段時間確保進程啟動
            time.sleep(0.5)
            
            # 通過輸出文件查找對應的進程 PID（最可靠的方法）
            pid = None
            try:
                # 使用 lsof 查找正在寫入輸出文件的進程
                find_cmd = f"lsof -t {mpstat_output_file} 2>/dev/null | head -1"
                find_result = subprocess.run(find_cmd, shell=True, capture_output=True, text=True, timeout=3)
                if find_result.returncode == 0 and find_result.stdout:
                    pid_str = find_result.stdout.strip()
                    if pid_str and pid_str.isdigit():
                        pid = int(pid_str)
                        # 驗證這確實是 mpstat 進程
                        ps_check = f"ps -p {pid} -o comm= | grep -q mpstat"
                        check_result = subprocess.run(ps_check, shell=True, timeout=2)
                        if check_result.returncode != 0:
                            pid = None
            except Exception as e:
                logging.warning(f"Failed to find PID via lsof: {e}")
            
            # 如果 lsof 找不到，使用 ps 查找對應的 mpstat 進程
            if pid is None:
                try:
                    # 使用 ps 查找匹配的 mpstat 進程
                    ps_cmd = f"ps aux | grep -E 'mpstat -P {cpu_list}' | grep -v grep | awk '{{print $2}}' | tail -1"
                    ps_result = subprocess.run(ps_cmd, shell=True, capture_output=True, text=True, timeout=3)
                    if ps_result.returncode == 0 and ps_result.stdout:
                        pid_str = ps_result.stdout.strip()
                        if pid_str and pid_str.isdigit():
                            pid = int(pid_str)
                except Exception as e:
                    logging.warning(f"Failed to find PID via ps: {e}")
            
            # 創建一個假的 Popen 對象來追蹤 PID
            class FakeProcess:
                def __init__(self, pid_val):
                    self.pid = pid_val if pid_val else 0
                    self.returncode = None
                def terminate(self):
                    if self.pid:
                        try:
                            subprocess.run(f"kill {self.pid}", shell=True, timeout=2)
                        except:
                            pass
                def kill(self):
                    if self.pid:
                        try:
                            subprocess.run(f"kill -9 {self.pid}", shell=True, timeout=2)
                        except:
                            pass
                def wait(self, timeout=None):
                    if self.pid:
                        try:
                            subprocess.run(f"wait {self.pid}", shell=True, timeout=timeout)
                        except:
                            pass
            
            if pid:
                mpstat_process = FakeProcess(pid)
            else:
                # 如果無法獲取 PID，仍然創建一個對象，但 PID 為 0
                # 在停止時會使用 killall 來停止所有 mpstat 進程
                logging.warning(f"Could not determine mpstat PID, will use killall to stop")
                mpstat_process = FakeProcess(None)
            
            # 無論 PID 是否可用，都保存輸出文件路徑以便後續停止時使用
            mpstat_process.output_file = mpstat_output_file
                
        except Exception as e:
            logging.error(f"Failed to start mpstat with nohup: {e}")
            # 如果失敗，回退到原來的方法（不使用 nohup）
            logging.info("Falling back to standard subprocess.Popen")
            fallback_cmd = f"mpstat -P {cpu_list} 2 > {mpstat_output_file} 2>&1"
            mpstat_process = subprocess.Popen(fallback_cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # 保存輸出文件路徑
            mpstat_process.output_file = mpstat_output_file
        
        # 記錄啟動成功的信息
        if mpstat_process:
            logging.info(f"mpstat monitoring started (PID: {mpstat_process.pid}), output: {mpstat_output_file}")
            print(f"[INFO] mpstat monitoring started (PID: {mpstat_process.pid})")
            
            # 再次記錄到日誌文件（啟動後記錄 PID）
            if os.path.exists(mpstat_log_path):
                try:
                    with open(mpstat_log_path, "a") as log_file:
                        log_file.write(f"  Status: Started successfully\n")
                        log_file.write(f"  PID: {mpstat_process.pid}\n")
                        log_file.write(f"{'-'*80}\n\n")
                except Exception as e:
                    logging.warning(f"Failed to write mpstat PID to log: {e}")
        else:
            logging.warning(f"mpstat monitoring started but PID unknown")
            print(f"[WARNING] mpstat monitoring started but PID unknown")
        
        return mpstat_process
    except Exception as e:
        logging.error(f"Failed to start mpstat monitoring: {e}")
        print(f"[WARNING] Failed to start mpstat monitoring: {e}")
        return None


def stop_mpstat_monitoring(mpstat_process, stage_name="", result_folder=None, output_file=None):
    """
    停止 mpstat 監控進程
    
    Args:
        mpstat_process: subprocess.Popen 對象
        stage_name: 階段名稱（用於日誌）
        result_folder: 結果資料夾路徑（用於記錄日誌）
    """
    if mpstat_process is None:
        return
    
    try:
        stage_display = stage_name if stage_name else "FIO_test"
        pid = mpstat_process.pid if mpstat_process.pid else None
        
        logging.info(f"Stopping mpstat monitoring for {stage_display} (PID: {pid if pid else 'unknown'})")
        print(f"[INFO] Stopping mpstat monitoring for {stage_display} (PID: {pid if pid else 'unknown'})")
        
        # 記錄到日誌文件
        if result_folder:
            mpstat_log_path = os.path.join(result_folder, "mpstat_settings.txt")
            if os.path.exists(mpstat_log_path):
                try:
                    with open(mpstat_log_path, "a") as log_file:
                        log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Stopping mpstat monitoring for {stage_display}\n")
                        log_file.write(f"  PID: {pid if pid else 'unknown'}\n")
                except Exception as e:
                    logging.warning(f"Failed to write mpstat stop log: {e}")
        
        # 如果 PID 可用，使用 terminate/kill
        if pid and pid > 0:
            mpstat_process.terminate()
            # 等待進程結束（最多等待5秒）
            try:
                mpstat_process.wait(timeout=5)
                status_msg = "Stopped successfully"
                logging.info(f"mpstat monitoring stopped successfully")
                print(f"[INFO] mpstat monitoring stopped successfully")
            except subprocess.TimeoutExpired:
                # 如果5秒內沒有結束，強制殺死
                status_msg = "Force killed (timeout)"
                logging.warning(f"mpstat process did not terminate in time, killing it")
                mpstat_process.kill()
                mpstat_process.wait()
                logging.info(f"mpstat monitoring force killed")
                print(f"[WARNING] mpstat monitoring force killed")
        else:
            # 如果 PID 不可用，嘗試通過輸出文件查找對應的進程
            status_msg = "Stopped using process search"
            found_pid = None
            
            # 如果提供了輸出文件，嘗試通過它查找進程
            if output_file and os.path.exists(output_file):
                try:
                    # 通過輸出文件查找對應的 mpstat 進程
                    find_cmd = f"lsof -t {output_file} 2>/dev/null | head -1"
                    find_result = subprocess.run(find_cmd, shell=True, capture_output=True, text=True, timeout=3)
                    if find_result.returncode == 0 and find_result.stdout:
                        found_pid_str = find_result.stdout.strip()
                        if found_pid_str and found_pid_str.isdigit():
                            found_pid = int(found_pid_str)
                            logging.info(f"Found mpstat PID through output file: {found_pid}")
                            # 使用找到的 PID 停止進程
                            try:
                                subprocess.run(f"kill {found_pid}", shell=True, timeout=2)
                                status_msg = "Stopped successfully (found via output file)"
                                logging.info(f"Stopped mpstat using PID {found_pid}")
                                print(f"[INFO] Stopped mpstat using PID {found_pid}")
                            except Exception as e:
                                logging.warning(f"Failed to kill process {found_pid}: {e}")
                                found_pid = None
                except Exception as e:
                    logging.warning(f"Failed to find PID via output file: {e}")
            
            # 如果還是找不到，使用 pkill 或 killall
            if found_pid is None:
                logging.warning(f"PID not available, using pkill to stop mpstat processes")
                try:
                    # 使用 pkill 停止所有匹配的 mpstat 進程
                    killall_cmd = "pkill -f 'mpstat -P'"
                    result = subprocess.run(killall_cmd, shell=True, timeout=3)
                    if result.returncode == 0:
                        status_msg = "Stopped using pkill"
                        logging.info(f"Stopped mpstat using pkill")
                        print(f"[INFO] Stopped mpstat using pkill")
                    else:
                        # 如果 pkill 失敗，嘗試使用 killall
                        killall_cmd = "killall mpstat 2>/dev/null"
                        result = subprocess.run(killall_cmd, shell=True, timeout=3)
                        status_msg = "Stopped using killall"
                        logging.info(f"Stopped mpstat using killall")
                        print(f"[INFO] Stopped mpstat using killall")
                except Exception as e:
                    logging.error(f"Failed to stop mpstat: {e}")
                    status_msg = f"Failed to stop: {e}"
        
        # 記錄停止狀態到日誌文件
        if result_folder:
            mpstat_log_path = os.path.join(result_folder, "mpstat_settings.txt")
            if os.path.exists(mpstat_log_path):
                try:
                    with open(mpstat_log_path, "a") as log_file:
                        log_file.write(f"  Status: {status_msg}\n")
                        log_file.write(f"{'-'*80}\n\n")
                except Exception as e:
                    logging.warning(f"Failed to write mpstat stop status to log: {e}")
                    
    except Exception as e:
        logging.error(f"Error stopping mpstat monitoring: {e}")
        print(f"[WARNING] Error stopping mpstat monitoring: {e}")


def start_iostat_monitoring(result_folder, device, test_name, enable_iostat=False, stage_name=""):
    """
    啟動 iostat 監控進程
    
    Args:
        result_folder: 結果資料夾路徑
        device: 設備名稱（例如 "nvme0n1", "sda"）
        test_name: 測試名稱
        enable_iostat: 是否啟用 iostat
        stage_name: 階段名稱（如 "Sequential_Prefill", "Random_Prefill" 等），用於文件名
    
    Returns:
        subprocess.Popen 對象或 None（如果未啟用或啟動失敗）
    """
    if not enable_iostat:
        return None
    
    try:
        # 創建專門的 iostat 資料夾
        if stage_name:
            iostat_log_folder = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_{stage_name}_iostat_log"))
        else:
            iostat_log_folder = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_iostat_log"))
        os.makedirs(iostat_log_folder, exist_ok=True)
        
        if stage_name:
            iostat_output_file = os.path.join(iostat_log_folder, f"iostat_{device}_{test_name}_{stage_name}.txt")
        else:
            iostat_output_file = os.path.join(iostat_log_folder, f"iostat_{device}_{test_name}.txt")
        
        # 構建 iostat 命令：每1秒記錄一次，使用 nohup 確保背景執行
        # 使用 nohup 和 & 確保 iostat 在背景持續運行，即使父進程被終止
        # 2>&1 將錯誤輸出也重定向到文件
        # -x: 顯示擴展統計
        # -d: 顯示設備統計
        # -m: 以 MB/s 顯示吞吐量
        # 1: 每1秒記錄一次
        iostat_cmd = f"nohup iostat -x -d -m 1 /dev/{device} > {iostat_output_file} 2>&1 &"
        
        # 記錄實際使用的命令到 iostat_settings.txt
        iostat_log_path = os.path.join(result_folder, "iostat_settings.txt")
        stage_display = stage_name if stage_name else "FIO_test"
        
        # 先記錄到日誌文件（在啟動前記錄）
        if os.path.exists(iostat_log_path):
            try:
                with open(iostat_log_path, "a") as log_file:
                    log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting iostat monitoring for {stage_display}\n")
                    log_file.write(f"ACTUAL_CMD: {iostat_cmd}\n")  # 使用特殊標記以便解析
                    log_file.write(f"  Output file: {iostat_output_file}\n")
                    log_file.write(f"  Device: /dev/{device}\n")
                    log_file.write(f"{'-'*80}\n\n")
            except Exception as e:
                logging.warning(f"Failed to write iostat command to log: {e}")
        else:
            # 如果文件不存在，創建它
            try:
                os.makedirs(result_folder, exist_ok=True)
                with open(iostat_log_path, "w") as log_file:
                    log_file.write(f"iostat Monitoring Configuration\n")
                    log_file.write(f"{'='*80}\n")
                    log_file.write(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                    log_file.write(f"Status: Enabled\n")
                    log_file.write(f"Command Template: iostat -x -d -m 1 /dev/<DEVICE> > iostat_<device>_<test_name>_<stage>.txt\n")
                    log_file.write(f"{'='*80}\n\n")
                    log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Starting iostat monitoring for {stage_display}\n")
                    log_file.write(f"ACTUAL_CMD: {iostat_cmd}\n")
                    log_file.write(f"  Output file: {iostat_output_file}\n")
                    log_file.write(f"  Device: /dev/{device}\n")
                    log_file.write(f"{'-'*80}\n\n")
            except Exception as e:
                logging.warning(f"Failed to create iostat log file: {e}")
        
        # 輸出到控制台和日誌
        logging.info(f"Starting iostat monitoring for {stage_name or 'FIO test'}: {iostat_cmd}")
        print(f"[INFO] Starting iostat monitoring: {iostat_cmd}")
        print(f"[INFO] iostat command: {iostat_cmd}")
        print(f"[INFO] iostat output: {iostat_output_file}")
        
        # 使用 nohup 在背景執行命令，並獲取 PID
        try:
            # 直接執行 nohup 命令
            logging.info(f"[DEBUG] Executing iostat command: {iostat_cmd}")
            exec_result = subprocess.run(iostat_cmd, shell=True, capture_output=True, text=True, timeout=5)
            logging.info(f"[DEBUG] iostat command executed, return code: {exec_result.returncode}")
            
            # 等待一小段時間確保進程啟動
            logging.info(f"[DEBUG] Waiting for iostat process to start...")
            time.sleep(0.5)
            logging.info(f"[DEBUG] Starting to find iostat PID...")
            
            # 通過輸出文件查找對應的進程 PID（最可靠的方法）
            pid = None
            try:
                # 使用 lsof 查找正在寫入輸出文件的進程
                find_cmd = f"lsof -t {iostat_output_file} 2>/dev/null | head -1"
                find_result = subprocess.run(find_cmd, shell=True, capture_output=True, text=True, timeout=3)
                if find_result.returncode == 0 and find_result.stdout:
                    pid_str = find_result.stdout.strip()
                    if pid_str and pid_str.isdigit():
                        pid = int(pid_str)
                        # 驗證這確實是 iostat 進程
                        ps_check = f"ps -p {pid} -o comm= | grep -q iostat"
                        check_result = subprocess.run(ps_check, shell=True, timeout=2)
                        if check_result.returncode != 0:
                            pid = None
            except Exception as e:
                logging.warning(f"Failed to find PID via lsof: {e}")
            
            # 如果 lsof 找不到，使用 ps 查找對應的 iostat 進程
            if pid is None:
                try:
                    # 使用 ps 查找匹配的 iostat 進程
                    ps_cmd = f"ps aux | grep -E 'iostat -x -d -m 1 /dev/{device}' | grep -v grep | awk '{{print $2}}' | tail -1"
                    ps_result = subprocess.run(ps_cmd, shell=True, capture_output=True, text=True, timeout=3)
                    if ps_result.returncode == 0 and ps_result.stdout:
                        pid_str = ps_result.stdout.strip()
                        if pid_str and pid_str.isdigit():
                            pid = int(pid_str)
                except Exception as e:
                    logging.warning(f"Failed to find PID via ps: {e}")
            
            # 創建一個假的 Popen 對象來追蹤 PID
            class FakeProcess:
                def __init__(self, pid_val):
                    self.pid = pid_val if pid_val else 0
                    self.returncode = None
                def terminate(self):
                    if self.pid:
                        try:
                            subprocess.run(f"kill {self.pid}", shell=True, timeout=2)
                        except:
                            pass
                def kill(self):
                    if self.pid:
                        try:
                            subprocess.run(f"kill -9 {self.pid}", shell=True, timeout=2)
                        except:
                            pass
                def wait(self, timeout=None):
                    if self.pid:
                        try:
                            subprocess.run(f"wait {self.pid}", shell=True, timeout=timeout)
                        except:
                            pass
            
            if pid:
                iostat_process = FakeProcess(pid)
            else:
                # 如果無法獲取 PID，仍然創建一個對象，但 PID 為 0
                # 在停止時會使用 killall 來停止所有 iostat 進程
                logging.warning(f"Could not determine iostat PID, will use killall to stop")
                iostat_process = FakeProcess(None)
            
            # 無論 PID 是否可用，都保存輸出文件路徑以便後續停止時使用
            iostat_process.output_file = iostat_output_file
                
        except Exception as e:
            logging.error(f"Failed to start iostat with nohup: {e}")
            # 如果失敗，回退到原來的方法（不使用 nohup）
            logging.info("Falling back to standard subprocess.Popen")
            fallback_cmd = f"iostat -x -d -m 1 /dev/{device} > {iostat_output_file} 2>&1"
            iostat_process = subprocess.Popen(fallback_cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # 保存輸出文件路徑
            iostat_process.output_file = iostat_output_file
        
        # 記錄啟動成功的信息
        if iostat_process:
            logging.info(f"iostat monitoring started (PID: {iostat_process.pid}), output: {iostat_output_file}")
            print(f"[INFO] iostat monitoring started (PID: {iostat_process.pid})")
            
            # 再次記錄到日誌文件（啟動後記錄 PID）
            if os.path.exists(iostat_log_path):
                try:
                    with open(iostat_log_path, "a") as log_file:
                        log_file.write(f"  Status: Started successfully\n")
                        log_file.write(f"  PID: {iostat_process.pid}\n")
                        log_file.write(f"{'-'*80}\n\n")
                except Exception as e:
                    logging.warning(f"Failed to write iostat PID to log: {e}")
        else:
            logging.warning(f"iostat monitoring started but PID unknown")
            print(f"[WARNING] iostat monitoring started but PID unknown")
        
        return iostat_process
    except Exception as e:
        logging.error(f"Failed to start iostat monitoring: {e}")
        print(f"[WARNING] Failed to start iostat monitoring: {e}")
        return None


def stop_iostat_monitoring(iostat_process, stage_name="", result_folder=None, output_file=None):
    """
    停止 iostat 監控進程
    
    Args:
        iostat_process: subprocess.Popen 對象
        stage_name: 階段名稱（用於日誌）
        result_folder: 結果資料夾路徑（用於記錄日誌）
    """
    if iostat_process is None:
        return
    
    try:
        stage_display = stage_name if stage_name else "FIO_test"
        pid = iostat_process.pid if iostat_process.pid else None
        
        logging.info(f"Stopping iostat monitoring for {stage_display} (PID: {pid if pid else 'unknown'})")
        print(f"[INFO] Stopping iostat monitoring for {stage_display} (PID: {pid if pid else 'unknown'})")
        
        # 記錄到日誌文件
        if result_folder:
            iostat_log_path = os.path.join(result_folder, "iostat_settings.txt")
            if os.path.exists(iostat_log_path):
                try:
                    with open(iostat_log_path, "a") as log_file:
                        log_file.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Stopping iostat monitoring for {stage_display}\n")
                        log_file.write(f"  PID: {pid if pid else 'unknown'}\n")
                except Exception as e:
                    logging.warning(f"Failed to write iostat stop log: {e}")
        
        # 如果 PID 可用，使用 terminate/kill
        if pid and pid > 0:
            iostat_process.terminate()
            # 等待進程結束（最多等待5秒）
            try:
                iostat_process.wait(timeout=5)
                status_msg = "Stopped successfully"
                logging.info(f"iostat monitoring stopped successfully")
                print(f"[INFO] iostat monitoring stopped successfully")
            except subprocess.TimeoutExpired:
                # 如果5秒內沒有結束，強制殺死
                status_msg = "Force killed (timeout)"
                logging.warning(f"iostat process did not terminate in time, killing it")
                iostat_process.kill()
                iostat_process.wait()
                logging.info(f"iostat monitoring force killed")
                print(f"[WARNING] iostat monitoring force killed")
        else:
            # 如果 PID 不可用，嘗試通過輸出文件查找對應的進程
            found_pid = None
            if output_file and os.path.exists(output_file):
                try:
                    # 使用 lsof 查找正在寫入輸出文件的進程
                    find_cmd = f"lsof -t {output_file} 2>/dev/null | head -1"
                    find_result = subprocess.run(find_cmd, shell=True, capture_output=True, text=True, timeout=3)
                    if find_result.returncode == 0 and find_result.stdout:
                        pid_str = find_result.stdout.strip()
                        if pid_str and pid_str.isdigit():
                            found_pid = int(pid_str)
                            # 驗證這確實是 iostat 進程
                            ps_check = f"ps -p {found_pid} -o comm= | grep -q iostat"
                            check_result = subprocess.run(ps_check, shell=True, timeout=2)
                            if check_result.returncode == 0:
                                try:
                                    subprocess.run(f"kill {found_pid}", shell=True, timeout=2)
                                    status_msg = f"Stopped using PID from output file"
                                    logging.info(f"Stopped iostat using PID {found_pid}")
                                    print(f"[INFO] Stopped iostat using PID {found_pid}")
                                except Exception as e:
                                    logging.warning(f"Failed to kill iostat PID {found_pid}: {e}")
                                    found_pid = None
                            else:
                                found_pid = None

                except Exception as e:
                    logging.warning(f"Failed to find PID via output file: {e}")
            
            # 如果還是找不到，使用 pkill 或 killall
            if found_pid is None:
                logging.warning(f"PID not available, using pkill to stop iostat processes")
                try:
                    # 使用 pkill 停止所有匹配的 iostat 進程
                    killall_cmd = "pkill -f 'iostat -x -d -m 1'"
                    result = subprocess.run(killall_cmd, shell=True, timeout=3)
                    if result.returncode == 0:
                        status_msg = "Stopped using pkill"
                        logging.info(f"Stopped iostat using pkill")
                        print(f"[INFO] Stopped iostat using pkill")
                    else:
                        # 如果 pkill 失敗，嘗試使用 killall
                        killall_cmd = "killall iostat 2>/dev/null"
                        result = subprocess.run(killall_cmd, shell=True, timeout=3)
                        status_msg = "Stopped using killall"
                        logging.info(f"Stopped iostat using killall")
                        print(f"[INFO] Stopped iostat using killall")
                except Exception as e:
                    logging.error(f"Failed to stop iostat: {e}")
                    status_msg = f"Failed to stop: {e}"
        
        # 記錄停止狀態到日誌文件
        if result_folder:
            iostat_log_path = os.path.join(result_folder, "iostat_settings.txt")
            if os.path.exists(iostat_log_path):
                try:
                    with open(iostat_log_path, "a") as log_file:
                        log_file.write(f"  Status: {status_msg}\n")
                        log_file.write(f"{'-'*80}\n\n")
                except Exception as e:
                    logging.warning(f"Failed to write iostat stop status to log: {e}")
                    
    except Exception as e:
        logging.error(f"Error stopping iostat monitoring: {e}")
        print(f"[WARNING] Error stopping iostat monitoring: {e}")


def get_numa_node_cpus(numa_node):
    """
    獲取指定 NUMA node 的所有 CPU 列表
    
    Args:
        numa_node: NUMA node 編號
        
    Returns:
        str: CPU 列表字串（例如 "0,1,2,3"），如果失敗則返回 None
    """
    if numa_node is None:
        return None
    
    try:
        hw = subprocess.run("numactl --hardware", shell=True, capture_output=True, text=True, timeout=10)
        if hw.returncode == 0:
            for line in hw.stdout.split('\n'):
                if line.startswith(f"node {numa_node} ") and 'cpus:' in line:
                    cpu_range_str = line.split(':', 1)[1].strip()
                    if cpu_range_str:
                        # 解析 CPU 範圍字串（例如 "0-95" 或 "0,1,2,3"）
                        tmp_ids = []
                        for token in cpu_range_str.replace(',', ' ').split():
                            token = token.strip()
                            if not token:
                                continue
                            if '-' in token:
                                try:
                                    s, e = map(int, token.split('-'))
                                    tmp_ids.extend(range(s, e+1))
                                except Exception:
                                    continue
                            elif token.isdigit():
                                tmp_ids.append(int(token))
                        if tmp_ids:
                            return ','.join(str(c) for c in tmp_ids)
    except Exception as e:
        logging.warning(f"Failed to get NUMA node {numa_node} CPUs: {e}")
    
    return None

def run_fio_test(result_folder, device, test_name, rw, bs, iodepth, numjobs, runtime, 
                 market_name, form_factor, test_config, precondition=False, rwmixread=None, log_bandwidth=True, qos_mode=False, test_type=None, numa_node=None, taskset_cpulist=None, enable_mpstat=False, mpstat_monitor_all_cpus=False, enable_iostat=False):
    """
    根據 JSON 設定執行 FIO 測試，包含 preconditioning，並自動將結果寫入 CSV。
    qos_mode=True 時，會加上latency-percentiles與json輸出參數。
    numa_node 參數用於 NUMA 綁定，如果提供則使用 numactl 包裝 FIO 命令。
    """
    fio_result_file = os.path.join(result_folder, f"fio_{test_name}_{device}.txt")
    csv_filename = os.path.join(result_folder, f"{market_name}_fio_summary_results.csv")

    is_nvme = device.startswith("nvme")

    try:
        if test_config is None:
            logging.error(f"test_config is None in run_fio_test for {device}. Skipping test.")
            print(f"[DEBUG] test_config is None in run_fio_test for {device}. Skipping test.")
            return

        test_case_info = next((t for t in test_config.get("test_cases", []) if t.get("name") == test_name), {})
        # 根據作業系統選擇預設 I/O 引擎
        import platform
        
        # 檢測作業系統
        logging.info("🔍 開始檢測作業系統以選擇 I/O 引擎...")
        
        # 統一使用 libaio 引擎
        default_ioengine = "libaio"
        logging.info("統一使用 libaio 引擎")
        
        # 檢查 I/O 引擎優先級：測試案例 > 設備預設 > 全域預設
        ioengine = None
        
        # 1. 檢查測試案例是否明確指定了 I/O 引擎
        if "ioengine" in test_case_info:
            ioengine = test_case_info["ioengine"]
            logging.info(f"測試案例明確指定 I/O 引擎: {ioengine}")
            logging.info(f"使用測試案例指定的 I/O 引擎: {ioengine}")
        
        # 2. 檢查設備層級是否有 default_ioengine 設定
        elif "default_ioengine" in test_config:
            ioengine = test_config["default_ioengine"]
            logging.info(f"設備層級指定預設 I/O 引擎: {ioengine}")
            logging.info(f"使用設備預設 I/O 引擎: {ioengine}")
        
        # 3. 使用程式碼預設值
        else:
            ioengine = default_ioengine
            logging.info(f"使用程式碼預設 I/O 引擎: {ioengine}")
            logging.info(f"自動選擇 I/O 引擎: {ioengine}")
        
        # 為預條件選擇 I/O 引擎（優先序：precondition_ioengine > ioengine > default_ioengine > 預設）
        precondition_ioengine = None
        
        # 1. 檢查測試案例是否明確指定了預條件 I/O 引擎
        if "precondition_ioengine" in test_case_info:
            precondition_ioengine = test_case_info["precondition_ioengine"]
            logging.info(f"測試案例明確指定預條件 I/O 引擎: {precondition_ioengine}")
            logging.info(f"使用測試案例指定的預條件 I/O 引擎: {precondition_ioengine}")
        
        # 2. 使用正式測試的 I/O 引擎
        else:
            precondition_ioengine = ioengine
            logging.info(f"預條件使用與正式測試相同的 I/O 引擎: {precondition_ioengine}")
            logging.info(f"預條件 I/O 引擎: {precondition_ioengine}")
        
        # 記錄最終的 I/O 引擎選擇
        logging.info(f"最終使用的 I/O 引擎: {ioengine}")
        logging.info(f"I/O 引擎選擇完成，準備執行 FIO 測試...")
        
        # 定義 I/O 引擎的 fallback 順序
        io_engine_fallback = {
            "libaio": ["posixaio", "sync"],
            "io_uring": ["libaio", "posixaio", "sync"],
            "posixaio": ["sync"],
            "sync": []
        }
        # 新增旗標控制：是否只做 prefill、是否略過各前置步驟
        skip_format = test_case_info.get("skip_format", True)
        skip_seq_prefill = test_case_info.get("skip_seq_prefill", False)
        skip_seq_two_loop = test_case_info.get("skip_seq_two_loop", False)
        prefill_only = test_case_info.get("prefill_only", False)

        # 移除 CPU 綁定邏輯，讓系統自動管理 CPU 分配

        # 根據 block size 與 rw 組 precondition key（支援任意 block size）
        if rw in ["randrw", "randwrite", "randread"]:
            precondition_key = f"{bs}_{rw}"
        else:
            precondition_key = rw
        precondition_settings = test_config.get("precondition", {}).get(precondition_key, {}).copy()
        if precondition_settings:
            precondition_settings["bs"] = bs  # 使用測試案例的 block size
        # precondition_ioengine 已在上面設定，這裡不再覆蓋

        def _run_command_with_live_output(command, stage_label):
            """執行命令並即時輸出內容到主控台與日誌，提供 ETA / 進度顯示"""
            logging.info(f"[{stage_label}] Executing command: {command}")
            print(f"[{stage_label}] Executing: {command}")
            print(f"[{stage_label}] Command started, waiting for output...")
            logging.info(f"[{stage_label}] Command started, waiting for output...")
            process = subprocess.Popen(
                command,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True
            )

            output_lines = []
            try:
                while True:
                    line = process.stdout.readline()
                    if line == '' and process.poll() is not None:
                        break
                    if line:
                        clean_line = line.rstrip()
                        print(f"[{stage_label}] {clean_line}")
                        logging.info(f"[{stage_label}] {clean_line}")
                        output_lines.append(clean_line)
            finally:
                if process.stdout:
                    process.stdout.close()

            return_code = process.wait()
            output_text = "\n".join(output_lines)
            if return_code != 0:
                raise subprocess.CalledProcessError(return_code, command, output_text)
            return output_text

        # 安全處理路徑（將空白轉底線）
        def safe_path(s):
            return s.replace(" ", "_")

        safe_result_folder = safe_path(result_folder)
        safe_device = safe_path(device)
        safe_test_name = safe_path(test_name)

        detailed_log_path = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_precondition_log"))
        os.makedirs(detailed_log_path, exist_ok=True)
        pre_log_file = os.path.join(detailed_log_path, "precondition_bw.1.log")
        
        # 根據讀寫類型決定 test log 檔案名稱
        # 注意：為相容舊版 FIO，統一使用 .write_bw（即使對於 read 操作）
        test_log_file = os.path.join(detailed_log_path, f"{test_name}.write_bw.1.log")

        print(f"DEBUG: will create log path: {detailed_log_path}")
        logging.info(f"DEBUG: will create log path: {detailed_log_path}")
        print(f"DEBUG: pre_log_file: {pre_log_file}")
        logging.info(f"DEBUG: pre_log_file: {pre_log_file}")
        print(f"DEBUG: test_log_file: {test_log_file}")
        logging.info(f"DEBUG: test_log_file: {test_log_file}")
        print(f"DEBUG: does log path exist? {os.path.exists(detailed_log_path)}")
        logging.info(f"DEBUG: does log path exist? {os.path.exists(detailed_log_path)}")

        logging.info(f"【DEBUG】precondition={precondition}, precondition_key={precondition_key}, precondition_settings={precondition_settings}")

        def apply_binding_to_command(base_command: str, stage_label: str, stage_selected_cpus: str = None) -> str:
            """
            根據 NUMA/CPU 綁定設定調整實際執行的命令。
            """
            logging.info(f"[DEBUG] apply_binding_to_command called: stage_label={stage_label}, stage_selected_cpus={stage_selected_cpus}, numa_node={numa_node}")
            logging.info(f"[DEBUG] base_command length: {len(base_command) if base_command else 0}")
            final_cmd = base_command
            try:
                if numa_node is not None:
                    logging.info(f"[DEBUG] numa_node is not None ({numa_node}), checking stage_selected_cpus: {stage_selected_cpus}")
                    if stage_selected_cpus:
                        final_cmd = (
                            f"taskset -c {stage_selected_cpus} "
                            f"numactl --cpunodebind={numa_node} --membind={numa_node} {base_command}"
                        )
                        logging.info(f"[{stage_label}] 套用 taskset CPU 綁定: {stage_selected_cpus}")
                    else:
                        final_cmd = f"numactl --cpunodebind={numa_node} --membind={numa_node} {base_command}"
                    logging.info(f"[{stage_label}] 套用 NUMA 綁定 (node={numa_node})")
                    logging.info(f"[{stage_label}] 最終命令: {final_cmd}")
                elif stage_selected_cpus:
                    final_cmd = f"taskset -c {stage_selected_cpus} {base_command}"
                    logging.info(f"[{stage_label}] 套用 taskset CPU 綁定: {stage_selected_cpus}")
                    logging.info(f"[{stage_label}] 最終命令: {final_cmd}")
                else:
                    logging.info(f"[{stage_label}] 未套用額外的 NUMA/CPU 綁定")
                    logging.info(f"[{stage_label}] 最終命令: {final_cmd}")
            except Exception as e:
                logging.error(f"[ERROR] Exception in apply_binding_to_command: {e}")
                import traceback
                logging.error(traceback.format_exc())
                raise
            logging.info(f"[DEBUG] apply_binding_to_command returning, final_cmd length: {len(final_cmd) if final_cmd else 0}")
            return final_cmd

        # ---------- Preconditioning ----------
        if precondition:
            logging.info(f"Running preconditioning for {test_name} on {device}...")
            
            # 步驟 1: 格式化設備
            if not skip_format:
                if is_nvme:
                    try:
                        subprocess.run(f"nvme format /dev/{device} -s 1 -n 1", shell=True, check=True)
                        logging.info(f"nvme format completed on {device} before preconditioning.")
                    except subprocess.CalledProcessError as e:
                        logging.warning(f"nvme format failed on {device}, trying 'blkdiscard'...")
                        try:
                            subprocess.run(f"blkdiscard /dev/{device}", shell=True, check=True)
                            logging.info(f"Fallback to 'blkdiscard' succeeded on {device}.")
                        except subprocess.CalledProcessError as e2:
                            logging.error(f"blkdiscard also failed on {device}: {e2}")
                            precondition = False
                else:
                    logging.info(f"Skipping blkdiscard on {device} (not NVMe).")
            else:
                logging.info("skip_format=true: 跳過格式化步驟")

            if precondition:
                # 步驟 2: 執行 Sequential Prefill (Fill Device)
                sequential_prefill_config = test_config.get("precondition", {}).get("write", {})
                if sequential_prefill_config and not skip_seq_prefill:
                    logging.info(f"Executing Sequential Prefill (Fill Device) for {test_name}...")
                    logging.info(f"預條件使用 I/O 引擎: {precondition_ioengine}")
                    # 為 Sequential Prefill 創建獨立的 bandwidth log 資料夾
                    stage_label = "Sequential_Prefill"
                    log_folder_name = sanitize_folder_name(f"{device}_{test_name}_{stage_label}_logs")
                    sequential_prefill_log_folder = os.path.join(result_folder, log_folder_name)
                    os.makedirs(sequential_prefill_log_folder, exist_ok=True)
                    base_pre_log_path = os.path.join(
                        sequential_prefill_log_folder,
                        sanitize_folder_name(f"{device}_{test_name}_{stage_label}")
                    )
                    
                    # 構建預條件 FIO 命令
                    sequential_prefill_command = (
                        f"fio --name=Sequential_Prefill --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={sequential_prefill_config['bs']} --rw={sequential_prefill_config['rw']} "
                        f"--iodepth={sequential_prefill_config['iodepth']} --numjobs={sequential_prefill_config['numjobs']} "
                        f"--randrepeat=1 --norandommap --group_reporting --buffered=0 --stonewall "
                        f"--status-interval=5s --eta-newline=5s --eta=always"
                    )
                    
                    # 為 io_uring 引擎添加優化參數
                    if precondition_ioengine == "io_uring":
                        io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                        sequential_prefill_command += f" {io_uring_opts}"
                        logging.info(f"為預條件 io_uring 引擎添加優化參數: {io_uring_opts}")

                    # Always record IOPS and Latency logs
                    sequential_prefill_command += (
                        f" --write_iops_log={base_pre_log_path} "
                        f"--write_lat_log={base_pre_log_path} "
                        f"--log_avg_msec=1000"
                    )

                    if log_bandwidth:
                        sequential_prefill_command += (
                            f" --write_bw_log={base_pre_log_path}"
                        )

                    if sequential_prefill_config.get("mode") == "runtime":
                        sequential_prefill_command += f" --runtime={sequential_prefill_config['value']} --time_based=1"
                    elif sequential_prefill_config.get("mode") == "loop":
                        sequential_prefill_command += f" --loops={sequential_prefill_config['value']}"

                    if sequential_prefill_config.get("fill_device"):
                        sequential_prefill_command += " --size=100% --fill_device=1"

                    # 僅記錄預處理階段的 NUMA/CPU 綁定資訊（不實際綁定）
                    selected_cpus = None
                    cpu_range_str = None
                    if numa_node is not None:
                        try:
                            # 獲取 NUMA node 的所有 CPU
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            if numa_all_cpus:
                                # 解析 CPU 列表以獲取範圍字串（用於日誌顯示）
                                hw = subprocess.run("numactl --hardware", shell=True, capture_output=True, text=True, timeout=10)
                                if hw.returncode == 0:
                                    for line in hw.stdout.split('\n'):
                                        if line.startswith(f"node {numa_node} ") and 'cpus:' in line:
                                            cpu_range_str = line.split(':', 1)[1].strip()
                                            break
                                
                                # 根據 numjobs 選擇需要的 CPU 數量
                                desired = int(sequential_prefill_config.get('numjobs', 1) or 1)
                                cpu_list = numa_all_cpus.split(',')
                                if len(cpu_list) >= desired:
                                    selected_cpus = ','.join(cpu_list[:desired])
                                else:
                                    selected_cpus = numa_all_cpus  # 如果需要的 CPU 數量大於可用數量，使用全部
                            
                            logging.info("[Precondition] NUMA summary (will apply binding)")
                            logging.info(f"  Node: {numa_node}")
                            if cpu_range_str:
                                logging.info(f"  CPU range: {cpu_range_str}")
                            if selected_cpus:
                                logging.info(f"  Would bind CPUs: {selected_cpus}")
                        except Exception as e:
                            logging.warning(f"Failed to get NUMA CPU info: {e}")

                    # 如果啟用 NUMA binding，添加 --cpus_allowed 和 --cpus_allowed_policy=split
                    # 使用 selected_cpus（根據 numjobs 選擇的），與 taskset 保持一致
                    if numa_node is not None and selected_cpus:
                        sequential_prefill_command += f" --cpus_allowed={selected_cpus} --cpus_allowed_policy=split"
                        logging.info(f"[Sequential Prefill] 添加 FIO CPU 綁定: --cpus_allowed={selected_cpus} --cpus_allowed_policy=split")

                    # 決定實際執行命令（套用 NUMA/CPU 綁定）
                    sequential_prefill_final_command = apply_binding_to_command(
                        sequential_prefill_command,
                        "Sequential Prefill",
                        selected_cpus
                    )
                    
                    # 打印最終的 FIO 命令（用於調試）
                    logging.info("=" * 80)
                    logging.info(f"[DEBUG] Sequential Prefill - Final FIO Command:")
                    logging.info(f"[DEBUG] {sequential_prefill_final_command}")
                    logging.info("=" * 80)
                    print("=" * 80)
                    print(f"[DEBUG] Sequential Prefill - Final FIO Command:")
                    print(f"[DEBUG] {sequential_prefill_final_command}")
                    print("=" * 80)

                    # 啟動 mpstat 監控（如果啟用）
                    mpstat_cpu_list = "ALL"
                    if numa_node is not None:
                        # 優先使用 selected_cpus（根據 numjobs 選擇的 CPU）
                        # 如果沒有 selected_cpus，則使用整個 NUMA node 的所有 CPU
                        if selected_cpus:
                            mpstat_cpu_list = selected_cpus
                        else:
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            if numa_all_cpus:
                                mpstat_cpu_list = numa_all_cpus
                            else:
                                logging.warning(f"Failed to get NUMA node {numa_node} CPUs, using ALL for mpstat")
                    if mpstat_monitor_all_cpus:
                        mpstat_cpu_list = "ALL"
                    mpstat_process = start_mpstat_monitoring(result_folder, device, test_name, 
                                                             cpu_list=mpstat_cpu_list, 
                                                             enable_mpstat=enable_mpstat,
                                                             stage_name="Sequential_Prefill")
                    
                    # 啟動 iostat 監控（如果啟用）
                    iostat_process = start_iostat_monitoring(result_folder, device, test_name,
                                                             enable_iostat=enable_iostat,
                                                             stage_name="Sequential_Prefill")
                    
                    try:
                        # Sequential Prefill 執行並即時輸出結果
                        output_text = _run_command_with_live_output(sequential_prefill_final_command, "Sequential Prefill")
                        logging.info(f"Sequential Prefill (Fill Device) completed for {device}")
                        if output_text:
                            logging.info(f"Sequential_Prefill 完整輸出結果:\n{output_text}")
                    except subprocess.CalledProcessError as e:
                        logging.error(f"Sequential Prefill failed for {device}: return code {e.returncode}")
                        if e.output:
                            logging.error(f"Sequential Prefill output:\n{e.output}")
                        raise
                    finally:
                        # 停止 mpstat 監控
                        output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
                        stop_mpstat_monitoring(mpstat_process, stage_name="Sequential_Prefill", result_folder=result_folder, output_file=output_file)
                        # 停止 iostat 監控
                        iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
                        stop_iostat_monitoring(iostat_process, stage_name="Sequential_Prefill", result_folder=result_folder, output_file=iostat_output_file)
                else:
                    if skip_seq_prefill:
                        logging.info("skip_seq_prefill=true: 略過 Sequential Prefill")
                    else:
                        logging.warning(f"No sequential prefill configuration found for {test_name}")

                # 步驟 3: 執行 2 次循環的 Sequential Write
                if not skip_seq_two_loop:
                    logging.info(f"Executing 2-loop Sequential Write for {test_name}...")
                    logging.info(f"預條件使用 I/O 引擎: {precondition_ioengine}")
                    
                    # 構建正式測試 FIO 命令
                    # 2-loop Sequential Write 是正式測試，不使用 fill_device 參數
                    loop_sequential_write_command = (
                        f"fio --name=Loop_Sequential_Write --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={bs} --rw=write --iodepth={iodepth} --numjobs={numjobs} "
                        f"--randrepeat=1 --norandommap --group_reporting --buffered=0 --stonewall "
                        f"--loops=2 --size=100% --status-interval=5s --eta-newline=5s --eta=always"
                    )
                    
                    # 為 io_uring 引擎添加優化參數
                    if precondition_ioengine == "io_uring":
                        io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                        loop_sequential_write_command += f" {io_uring_opts}"
                        logging.info(f"為預條件 io_uring 引擎添加優化參數: {io_uring_opts}")

                    stage_label = "2loop_Sequential_Write"
                    loop_log_folder_name = sanitize_folder_name(f"{device}_{test_name}_{stage_label}_logs")
                    loop_log_folder = os.path.join(result_folder, loop_log_folder_name)
                    os.makedirs(loop_log_folder, exist_ok=True)
                    loop_log_path = os.path.join(
                        loop_log_folder,
                        sanitize_folder_name(f"{device}_{test_name}_{stage_label}")
                    )
                    loop_sequential_write_command += (
                        f" --write_iops_log={loop_log_path} "
                        f"--write_lat_log={loop_log_path} "
                        f"--log_avg_msec=1000"
                    )
                    if log_bandwidth:
                        loop_sequential_write_command += (
                            f" --write_bw_log={loop_log_path}"
                        )

                    # 僅記錄預處理階段的 NUMA/CPU 綁定資訊（不實際綁定）
                    selected_cpus = None
                    cpu_range_str = None
                    if numa_node is not None:
                        try:
                            # 獲取 NUMA node 的所有 CPU
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            if numa_all_cpus:
                                # 解析 CPU 列表以獲取範圍字串（用於日誌顯示）
                                hw = subprocess.run("numactl --hardware", shell=True, capture_output=True, text=True, timeout=10)
                                if hw.returncode == 0:
                                    for line in hw.stdout.split('\n'):
                                        if line.startswith(f"node {numa_node} ") and 'cpus:' in line:
                                            cpu_range_str = line.split(':', 1)[1].strip()
                                            break
                                
                                # 根據 numjobs 選擇需要的 CPU 數量
                                desired = int(numjobs or 1)
                                cpu_list = numa_all_cpus.split(',')
                                if len(cpu_list) >= desired:
                                    selected_cpus = ','.join(cpu_list[:desired])
                                else:
                                    selected_cpus = numa_all_cpus  # 如果需要的 CPU 數量大於可用數量，使用全部
                            
                            logging.info("[Precondition] NUMA summary (will apply binding)")
                            logging.info(f"  Node: {numa_node}")
                            if cpu_range_str:
                                logging.info(f"  CPU range: {cpu_range_str}")
                            if selected_cpus:
                                logging.info(f"  Would bind CPUs: {selected_cpus}")
                        except Exception as e:
                            logging.warning(f"Failed to get NUMA CPU info: {e}")

                    # 如果啟用 NUMA binding，添加 --cpus_allowed 和 --cpus_allowed_policy=split
                    # 使用 selected_cpus（根據 numjobs 選擇的），與 taskset 保持一致
                    if numa_node is not None and selected_cpus:
                        loop_sequential_write_command += f" --cpus_allowed={selected_cpus} --cpus_allowed_policy=split"
                        logging.info(f"[2-loop Sequential Write] 添加 FIO CPU 綁定: --cpus_allowed={selected_cpus} --cpus_allowed_policy=split")

                    # 決定實際執行命令（套用 NUMA/CPU 綁定）
                    loop_sequential_final_command = apply_binding_to_command(
                        loop_sequential_write_command,
                        "2-loop Sequential Write",
                        selected_cpus
                    )
                    
                    # 打印最終的 FIO 命令（用於調試）
                    logging.info("=" * 80)
                    logging.info(f"[DEBUG] 2-loop Sequential Write - Final FIO Command:")
                    logging.info(f"[DEBUG] {loop_sequential_final_command}")
                    logging.info("=" * 80)
                    print("=" * 80)
                    print(f"[DEBUG] 2-loop Sequential Write - Final FIO Command:")
                    print(f"[DEBUG] {loop_sequential_final_command}")
                    print("=" * 80)

                    # 啟動 mpstat 監控（如果啟用）
                    mpstat_cpu_list = "ALL"
                    if numa_node is not None:
                        # 優先使用 selected_cpus（根據 numjobs 選擇的 CPU）
                        # 如果沒有 selected_cpus，則使用整個 NUMA node 的所有 CPU
                        if selected_cpus:
                            mpstat_cpu_list = selected_cpus
                        else:
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            if numa_all_cpus:
                                mpstat_cpu_list = numa_all_cpus
                            else:
                                logging.warning(f"Failed to get NUMA node {numa_node} CPUs, using ALL for mpstat")
                    if mpstat_monitor_all_cpus:
                        mpstat_cpu_list = "ALL"
                    mpstat_process = start_mpstat_monitoring(result_folder, device, test_name, 
                                                             cpu_list=mpstat_cpu_list, 
                                                             enable_mpstat=enable_mpstat,
                                                             stage_name="2-loop_Sequential_Write")
                    
                    # 啟動 iostat 監控（如果啟用）
                    iostat_process = start_iostat_monitoring(result_folder, device, test_name,
                                                             enable_iostat=enable_iostat,
                                                             stage_name="2-loop_Sequential_Write")
                    
                    try:
                        # 2-loop Sequential Write 執行並即時輸出結果
                        output_text = _run_command_with_live_output(loop_sequential_final_command, "2-loop Sequential Write")
                        logging.info(f"2-loop Sequential Write completed for {device}")
                        if output_text:
                            logging.info(f"2-loop_Sequential_Write 完整輸出結果:\n{output_text}")
                    except subprocess.CalledProcessError as e:
                        logging.error(f"2-loop Sequential Write failed for {device}: return code {e.returncode}")
                        if e.output:
                            logging.error(f"2-loop Sequential Write output:\n{e.output}")
                        raise
                    finally:
                        # 停止 mpstat 監控
                        output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
                        stop_mpstat_monitoring(mpstat_process, stage_name="2-loop_Sequential_Write", result_folder=result_folder, output_file=output_file)
                        # 停止 iostat 監控
                        iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
                        stop_iostat_monitoring(iostat_process, stage_name="2-loop_Sequential_Write", result_folder=result_folder, output_file=iostat_output_file)
                else:
                    logging.info("skip_seq_two_loop=true: 略過 2-loop Sequential Write")

                # 步驟 4: 執行 Random Prefill (進入 steady state)
                logging.info(f"Executing Random Prefill (進入 steady state) for {test_name}...")
                logging.info(f"[DEBUG] About to define _run_single_random_prefill function for {test_name}")

                def _run_single_random_prefill(item_config, index_suffix: str = ""):
                    logging.info(f"[DEBUG] _run_single_random_prefill called: test_name={test_name}, index_suffix={index_suffix}")
                    logging.info(f"[DEBUG] item_config: {item_config}")
                    if not item_config:
                        logging.warning(f"[DEBUG] item_config is empty, returning early")
                        return
                    # 相容 runtime 或 mode/value 寫法
                    runtime_seconds = item_config.get("runtime")
                    logging.info(f"[DEBUG] runtime_seconds: {runtime_seconds}")
                    if runtime_seconds is None and item_config.get("mode") == "runtime" and "value" in item_config:
                        runtime_seconds = item_config.get("value")

                    cmd = (
                        f"fio --name=Random_Prefill{index_suffix} --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={item_config['bs']} --rw={item_config['rw']} "
                        f"--iodepth={item_config['iodepth']} --numjobs={item_config['numjobs']} "
                        f"--randrepeat=0 --norandommap --group_reporting --buffered=0 --stonewall "
                        f"--status-interval=5s --eta-newline=5s --eta=always "
                    )
                    
                    # 為 io_uring 引擎添加優化參數
                    if precondition_ioengine == "io_uring":
                        io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                        cmd += f" {io_uring_opts}"

                    # 時間/型態設定
                    if runtime_seconds is not None:
                        cmd += f" --runtime={int(runtime_seconds)} --time_based=1 "

                    # size/fill_device
                    if item_config.get("fill_device"):
                        cmd += " --size=100% --fill_device=1 "

                    # 混合比例
                    if item_config.get("rwmixread") is not None:
                        cmd += f" --rwmixread={item_config['rwmixread']} "

                    # 日誌 - 為 Random Prefill 創建獨立的 bandwidth log 資料夾
                    if log_bandwidth:
                        random_prefill_log_folder = os.path.join(result_folder, sanitize_folder_name(f"{device}_{test_name}_Random_Prefill_bandwidth_log{index_suffix}"))
                        os.makedirs(random_prefill_log_folder, exist_ok=True)
                        random_log_path = os.path.join(random_prefill_log_folder, "random_prefill")
                        cmd += (
                            f" --write_iops_log={random_log_path} "
                            f"--write_lat_log={random_log_path} "
                            f"--log_avg_msec=1000 "
                        )
                        if log_bandwidth:
                            cmd += (
                                f" --write_bw_log={random_log_path} "
                            )

                    # 僅記錄預處理階段的 NUMA/CPU 綁定資訊（不實際綁定）
                    selected_cpus = None
                    cpu_range_str = None
                    if numa_node is not None:
                        try:
                            logging.info(f"[DEBUG] Getting NUMA CPU info for node {numa_node}...")
                            # 獲取 NUMA node 的所有 CPU（內部會調用 numactl --hardware）
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            logging.info(f"[DEBUG] get_numa_node_cpus returned: {numa_all_cpus}")
                            
                            if numa_all_cpus:
                                # 獲取 CPU 範圍字串（用於日誌顯示）- 只調用一次 numactl
                                logging.info(f"[DEBUG] Getting CPU range string from numactl --hardware...")
                                hw = subprocess.run("numactl --hardware", shell=True, capture_output=True, text=True, timeout=10)
                                logging.info(f"[DEBUG] numactl --hardware completed: returncode={hw.returncode}")
                                
                                if hw.returncode == 0:
                                    for line in hw.stdout.split('\n'):
                                        if line.startswith(f"node {numa_node} ") and 'cpus:' in line:
                                            cpu_range_str = line.split(':', 1)[1].strip()
                                            logging.info(f"[DEBUG] Found CPU range string: {cpu_range_str}")
                                            break
                                
                                # 根據 numjobs 選擇需要的 CPU 數量
                                desired = int(item_config.get('numjobs', 1) or 1)
                                logging.info(f"[DEBUG] Desired CPUs based on numjobs: {desired}")
                                cpu_list = numa_all_cpus.split(',')
                                logging.info(f"[DEBUG] Available CPUs: {len(cpu_list)} CPUs")
                                if len(cpu_list) >= desired:
                                    selected_cpus = ','.join(cpu_list[:desired])
                                else:
                                    selected_cpus = numa_all_cpus  # 如果需要的 CPU 數量大於可用數量，使用全部
                                logging.info(f"[DEBUG] Selected CPUs: {selected_cpus}")
                            else:
                                logging.warning(f"[DEBUG] get_numa_node_cpus returned None")
                            
                            logging.info("[Precondition] NUMA summary (will apply binding)")
                            logging.info(f"  Node: {numa_node}")
                            if cpu_range_str:
                                logging.info(f"  CPU range: {cpu_range_str}")
                            if selected_cpus:
                                logging.info(f"  Would bind CPUs: {selected_cpus}")
                        except Exception as e:
                            logging.error(f"[ERROR] Failed to get NUMA CPU info: {e}")
                            import traceback
                            logging.error(traceback.format_exc())

                    # 如果啟用 NUMA binding，添加 --cpus_allowed 和 --cpus_allowed_policy=split
                    # 使用 selected_cpus（根據 numjobs 選擇的），與 taskset 保持一致
                    logging.info(f"[DEBUG] Checking NUMA binding: numa_node={numa_node}, selected_cpus={selected_cpus}")
                    if numa_node is not None and selected_cpus:
                        cmd += f" --cpus_allowed={selected_cpus} --cpus_allowed_policy=split"
                        logging.info(f"[Random Prefill{index_suffix}] 添加 FIO CPU 綁定: --cpus_allowed={selected_cpus} --cpus_allowed_policy=split")
                    else:
                        logging.info(f"[DEBUG] Skipping CPU binding: numa_node={numa_node}, selected_cpus={selected_cpus}")

                    # 決定實際執行命令（套用 NUMA/CPU 綁定）
                    logging.info(f"[DEBUG] About to call apply_binding_to_command for Random Prefill{index_suffix}")
                    random_prefill_final_cmd = apply_binding_to_command(
                        cmd,
                        f"Random Prefill{index_suffix}",
                        selected_cpus
                    )
                    logging.info(f"[DEBUG] apply_binding_to_command completed for Random Prefill{index_suffix}")
                    
                    # 打印最終的 FIO 命令（用於調試）
                    logging.info("=" * 80)
                    logging.info(f"[DEBUG] Random Prefill{index_suffix} - Final FIO Command:")
                    logging.info(f"[DEBUG] {random_prefill_final_cmd}")
                    logging.info("=" * 80)
                    print("=" * 80)
                    print(f"[DEBUG] Random Prefill{index_suffix} - Final FIO Command:")
                    print(f"[DEBUG] {random_prefill_final_cmd}")
                    print("=" * 80)

                    # 啟動 mpstat 監控（如果啟用）
                    logging.info(f"[DEBUG] About to start mpstat monitoring for Random Prefill{index_suffix}")
                    mpstat_cpu_list = "ALL"
                    if numa_node is not None:
                        # 優先使用 selected_cpus（根據 numjobs 選擇的 CPU）
                        # 如果沒有 selected_cpus，則使用整個 NUMA node 的所有 CPU
                        if selected_cpus:
                            mpstat_cpu_list = selected_cpus
                        else:
                            numa_all_cpus = get_numa_node_cpus(numa_node)
                            if numa_all_cpus:
                                mpstat_cpu_list = numa_all_cpus
                            else:
                                logging.warning(f"Failed to get NUMA node {numa_node} CPUs, using ALL for mpstat")
                    if mpstat_monitor_all_cpus:
                        mpstat_cpu_list = "ALL"
                    mpstat_process = start_mpstat_monitoring(result_folder, device, test_name, 
                                                             cpu_list=mpstat_cpu_list, 
                                                             enable_mpstat=enable_mpstat,
                                                             stage_name=f"Random_Prefill{index_suffix}")
                    logging.info(f"[DEBUG] mpstat monitoring started for Random Prefill{index_suffix}")
                    
                    # 啟動 iostat 監控（如果啟用）
                    logging.info(f"[DEBUG] About to start iostat monitoring for Random Prefill{index_suffix}")
                    iostat_process = start_iostat_monitoring(result_folder, device, test_name,
                                                             enable_iostat=enable_iostat,
                                                             stage_name=f"Random_Prefill{index_suffix}")
                    logging.info(f"[DEBUG] iostat monitoring started for Random Prefill{index_suffix}")
                    
                    try:
                        # 使用與正式 FIO 測試相同的執行方式，並即時輸出結果
                        output_text = _run_command_with_live_output(random_prefill_final_cmd, f"Random_Prefill{index_suffix}")
                        logging.info(f"Random Prefill command executed successfully")
                        if output_text:
                            logging.info(f"Random_Prefill 完整輸出結果:\n{output_text}")
                    except subprocess.CalledProcessError as e:
                        logging.error(f"Random Prefill failed: return code {e.returncode}")
                        if e.output:
                            logging.error(f"FIO 輸出: {e.output}")
                        raise
                    finally:
                        # 停止 mpstat 監控
                        output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
                        stop_mpstat_monitoring(mpstat_process, stage_name=f"Random_Prefill{index_suffix}", result_folder=result_folder, output_file=output_file)
                        # 停止 iostat 監控
                        iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
                        stop_iostat_monitoring(iostat_process, stage_name=f"Random_Prefill{index_suffix}", result_folder=result_folder, output_file=iostat_output_file)

                # 取得配置：優先 test case 指定的 random_prefill_key，其次 precondition.random_prefill（可為單一或陣列）
                precond_section = test_config.get("precondition", {})
                random_prefill_key = test_case_info.get("random_prefill_key")

                selected_random_prefill = None
                if random_prefill_key:
                    selected_random_prefill = precond_section.get(random_prefill_key)
                    if selected_random_prefill is None:
                        logging.warning(f"random_prefill_key='{random_prefill_key}' not found under precondition. Skipping random prefill.")
                else:
                    selected_random_prefill = precond_section.get("random_prefill")

                logging.info(f"[DEBUG] selected_random_prefill type: {type(selected_random_prefill)}, value: {selected_random_prefill}")
                if isinstance(selected_random_prefill, list):
                    logging.info(f"[DEBUG] Processing random prefill as list with {len(selected_random_prefill)} items")
                    for idx, item in enumerate(selected_random_prefill, start=1):
                        logging.info(f"[DEBUG] Processing random prefill item {idx}/{len(selected_random_prefill)}")
                        _run_single_random_prefill(item, index_suffix=f"_{idx}")
                    logging.info(f"Random Prefill (list) completed for {device}")
                elif isinstance(selected_random_prefill, dict):
                    logging.info(f"[DEBUG] Processing random prefill as dict")
                    _run_single_random_prefill(selected_random_prefill)
                    logging.info(f"Random Prefill completed for {device}")
                elif selected_random_prefill is None:
                    logging.warning(f"No random prefill configuration found for {test_name}.")
                else:
                    logging.error(f"[ERROR] Unexpected type for selected_random_prefill: {type(selected_random_prefill)}")

                # 若只需 prefill，不跑正式測試
                if prefill_only:
                    logging.info("prefill_only=true: 僅執行 prefill，跳過正式 FIO 測試")
                    return {
                        'test_name': f"{test_name}_prefill_only",
                        'device': device,
                        'bandwidth': None,
                        'iops': None,
                        'iodepth': iodepth,
                        'numjobs': numjobs,
                        'ioengine': ioengine,
                        'runtime': runtime
                    }

        else:
            logging.info(f"【DEBUG】未執行 preconditioning，precondition={precondition}")

        # ---------- 正式 FIO 測試 ----------
        logging.info(f"Running FIO test: {test_name} on {device}...")

        # 為正式 FIO 測試創建獨立的 bandwidth log 資料夾
        stage_label = "Formal_FIO"
        formal_log_folder_name = sanitize_folder_name(f"{device}_{test_name}_{stage_label}_logs")
        formal_fio_log_folder = os.path.join(result_folder, formal_log_folder_name)
        os.makedirs(formal_fio_log_folder, exist_ok=True)
        base_log_path = os.path.join(
            formal_fio_log_folder,
            sanitize_folder_name(f"{device}_{test_name}_{stage_label}")
        )
        
        # 構建基礎 FIO 命令
        fio_command = (
            f"fio --name={test_name} --filename=/dev/{device} --rw={rw} --bs={bs} "
            f"--iodepth={iodepth} --numjobs={numjobs} --ioengine={ioengine} --runtime={runtime} --time_based=1 "
            f"--direct=1 --thread=1 --buffered=0 --allow_mounted_write=0 --group_reporting --norandommap --log_hist_msec=1000 "
            f"--randrepeat=1 --random_generator=tausworthe64 --stonewall --status-interval=5s"
        )
        
        # 為 io_uring 引擎添加優化參數
        if ioengine == "io_uring":
            io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
            fio_command += f" {io_uring_opts}"
            logging.info(f"為 io_uring 引擎添加優化參數: {io_uring_opts}")
        
        log_avg_msec_value = 1000  # record logs every second by default (including QoS)

        if qos_mode:
            fio_json_file = os.path.join(result_folder, f"fio_{test_name}_{device}.json")
            fio_command += f" --latency_percentile=1 --output-format=json --output={fio_json_file}"
            fio_command += " --percentile_list=1.0:25.0:50.0:75.0:90.0:95.0:99.0:99.9:99.99:99.999:99.9999"

        fio_command += (
            f" --write_iops_log={base_log_path} "
            f"--write_lat_log={base_log_path} "
            f"--log_avg_msec={log_avg_msec_value}"
        )
        
        if log_bandwidth:
            # 根據讀寫類型決定使用 read 或 write log
            # 注意：FIO 3.x 以下版本不支援 --read_bw_log 等參數
            # 為了相容性，統一使用 write_bw_log（FIO 會自動處理 read 操作）
            if rw in ["read", "randread"]:
                # 讀取測試：使用 write log（相容舊版 FIO）
                logging.info(f"讀取測試（{rw}）：使用 write_bw_log（相容性模式）")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                )
            elif rw in ["write", "randwrite"]:
                # 寫入測試：使用 write log
                logging.info(f"寫入測試（{rw}）：使用 write_bw_log")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                )
            elif rw == "randrw":
                # 混合測試：只使用 write log（相容舊版 FIO）
                logging.info(f"混合測試（{rw}）：使用 write_bw_log（相容性模式）")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                )

        if rw == "randrw" and rwmixread is not None:
            fio_command += f" --rwmixread={rwmixread}"

        # Consistency 測試加上指定參數
        if test_type and test_type.lower() == "consistency":
            fio_command += (
                f" --output-format=json --write_iops_log={test_name}_{device}_iops --log_avg_msec=60000"
            )

        # 如果啟用 NUMA binding，添加 --cpus_allowed 和 --cpus_allowed_policy=split
        # 使用 taskset_cpulist（根據 numjobs 選擇的），與 taskset 保持一致
        if numa_node is not None:
            if taskset_cpulist:
                # 使用傳入的 taskset_cpulist（根據 numjobs 選擇的 CPU）
                fio_command += f" --cpus_allowed={taskset_cpulist} --cpus_allowed_policy=split"
                logging.info(f"添加 FIO CPU 綁定: --cpus_allowed={taskset_cpulist} --cpus_allowed_policy=split")
                logging.info(f"這將確保 FIO 作業只使用指定的 CPU: {taskset_cpulist}（與 taskset 保持一致）")
            else:
                # 如果沒有 taskset_cpulist，則使用整個 NUMA node 的 CPU（向後兼容）
                numa_cpus = get_numa_node_cpus(numa_node)
                if numa_cpus:
                    fio_command += f" --cpus_allowed={numa_cpus} --cpus_allowed_policy=split"
                    logging.info(f"添加 FIO CPU 綁定: --cpus_allowed={numa_cpus} --cpus_allowed_policy=split")
                    logging.info(f"這將確保 FIO 作業只使用 NUMA node {numa_node} 的 CPU: {numa_cpus}")
                else:
                    logging.warning(f"無法獲取 NUMA node {numa_node} 的 CPU 列表，跳過 --cpus_allowed 參數")
        
        # 記錄完整的 FIO 命令和參數
        logging.info("=" * 80)
        logging.info("準備執行 FIO 測試")
        logging.info("=" * 80)
        logging.info(f"測試名稱: {test_name}")
        logging.info(f"測試設備: /dev/{device}")
        logging.info(f"讀寫模式: {rw}")
        logging.info(f"Block Size: {bs}")
        logging.info(f"IO Depth: {iodepth}")
        logging.info(f"並發作業數: {numjobs}")
        logging.info(f"I/O 引擎: {ioengine}")
        logging.info(f"運行時間: {runtime} 秒")
        if rw == "randrw" and rwmixread is not None:
            logging.info(f"讀寫比例: {rwmixread}% 讀取")
        logging.info("=" * 80)
        logging.info("完整 FIO 命令:")
        logging.info(f" {fio_command}")
        logging.info("=" * 80)
        
        print(f"[DEBUG] FIO command: {fio_command}")
        logging.info(f"[DEBUG] FIO command: {fio_command}")
        
        # 套用 NUMA / CPU 綁定
        final_command = apply_binding_to_command(
            fio_command,
            "Formal FIO",
            taskset_cpulist
        )
        
        # 打印最終的 FIO 命令（用於調試）
        logging.info("=" * 80)
        logging.info(f"[DEBUG] Formal FIO Test - Final FIO Command:")
        logging.info(f"[DEBUG] {final_command}")
        logging.info("=" * 80)
        print("=" * 80)
        print(f"[DEBUG] Formal FIO Test - Final FIO Command:")
        print(f"[DEBUG] {final_command}")
        print("=" * 80)
        
        if numa_node is not None:
            logging.info("Using NUMA binding to run FIO test")
            logging.info(f"  Device: {device}")
            logging.info(f"  NUMA node: {numa_node}")
            if taskset_cpulist:
                logging.info(f"  CPU binding (taskset -c): {taskset_cpulist}")
        else:
            logging.info("Running FIO without NUMA binding")
            logging.info(f"  Device: {device}")
        logging.info(f"  Test settings: name={test_name}, rw={rw}, bs={bs}, iodepth={iodepth}, numjobs={numjobs}")
        logging.info(f"  Final command: {final_command}")

        if numa_node is not None:
            print("Using NUMA binding to run FIO test:")
            print(f"  Device: {device}")
            print(f"  NUMA node: {numa_node}")
            if taskset_cpulist:
                print(f"  CPU binding (taskset -c): {taskset_cpulist}")
        else:
            print("Running FIO without NUMA binding:")
            print(f"  Device: {device}")
        print(f"  Test settings: name={test_name}, rw={rw}, bs={bs}, iodepth={iodepth}, numjobs={numjobs}")
        print(f"  Final command: {final_command}")
        
        # 啟動 mpstat 監控（如果啟用）- 使用輔助函數
        # mpstat 不需要 NUMA node 也能工作，即使 NUMA 檢測失敗也能使用 "ALL" 監控所有 CPU
        cpu_list = "ALL"  # 默認監控所有 CPU
        if taskset_cpulist:
            cpu_list = taskset_cpulist
            logging.info(f"Using taskset CPU list for mpstat: {cpu_list}")
        elif numa_node is not None:
            # 獲取 NUMA node 的所有 CPU 用於 mpstat 監控
            numa_cpus = get_numa_node_cpus(numa_node)
            if numa_cpus:
                cpu_list = numa_cpus
                logging.info(f"NUMA node {numa_node} detected, using CPUs {cpu_list} for mpstat")
            else:
                logging.info(f"Failed to get NUMA node {numa_node} CPUs, using ALL for mpstat (this is normal for SATA devices)")
                cpu_list = "ALL"
        else:
            # 如果沒有 NUMA node（例如 SATA 設備無法檢測），使用 ALL
            logging.info(f"No NUMA node detected for {device}, using ALL CPUs for mpstat (this is normal for SATA devices)")
            cpu_list = "ALL"
        if mpstat_monitor_all_cpus:
            cpu_list = "ALL"
            logging.info("mpstat configured to monitor ALL CPUs per user preference")
        
        mpstat_process = start_mpstat_monitoring(result_folder, device, test_name, 
                                                 cpu_list=cpu_list, 
                                                 enable_mpstat=enable_mpstat,
                                                 stage_name="")
        
        # 啟動 iostat 監控（如果啟用）
        iostat_process = start_iostat_monitoring(result_folder, device, test_name,
                                                 enable_iostat=enable_iostat,
                                                 stage_name="")
        
        # 執行命令，支援 I/O 引擎 fallback
        logging.info(f"開始執行 FIO 測試...")
        print(f"開始執行 FIO 測試: {test_name}")
        print(f"完整命令: {final_command}")
        print("=" * 80)
        
        # 使用實時輸出，讓用戶能看到 FIO 執行過程
        # 使用 Popen 以實現即時輸出
        # subprocess 已於檔案頂端匯入，避免區域變數遮蔽
        process = subprocess.Popen(final_command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, 
                                   text=True, bufsize=1, universal_newlines=True)
        
        # 實時顯示 FIO 輸出
        output_lines = []
        while True:
            output = process.stdout.readline()
            if output == '' and process.poll() is not None:
                break
            if output:
                print(output.strip())
                output_lines.append(output)
        
        stdout_text = ''.join(output_lines)
        return_code = process.poll()
        
        # 構造 result 物件以便後續錯誤處理
        class Result:
            def __init__(self, stdout, returncode, stderr=None):
                self.stdout = stdout
                self.returncode = returncode
                self.stderr = stderr if stderr is not None else ""
        result = Result(stdout_text, return_code)
        
        # 檢查是否需要 fallback
        current_ioengine = ioengine
        fallback_engines = io_engine_fallback.get(ioengine, [])
        
        logging.info(f"Fallback 檢查: 返回碼={result.returncode}, 可用 fallback 引擎={fallback_engines}")
        
        while result.returncode != 0 and fallback_engines:
            # 檢查錯誤是否與 I/O 引擎相關
            error_output = (result.stderr + result.stdout).lower()
            full_error_output = (result.stderr + result.stdout)
            
            # 記錄完整的錯誤輸出以便診斷
            logging.error(f"FIO 執行失敗，完整錯誤輸出:\n{full_error_output}")
            if full_error_output:
                print(f"FIO 錯誤輸出:\n{full_error_output}")
            
            logging.info(f"檢查錯誤輸出: {error_output[:500]}...")
            
            engine_keywords = ['engine', 'ioengine', 'not loadable', 'operation not permitted', 'io_queue_init', 
                              'failed', 'error', 'cannot', 'unable', 'not found']
            matched_keywords = [kw for kw in engine_keywords if kw in error_output]
            logging.info(f"匹配的關鍵字: {matched_keywords}")
            
            # 即使沒有匹配到關鍵字，如果有可用的 fallback 引擎，也嘗試使用
            should_fallback = bool(matched_keywords) or len(fallback_engines) > 0
            
            if should_fallback and fallback_engines:
                next_engine = fallback_engines.pop(0)
                
                if matched_keywords:
                    logging.warning(f"I/O 引擎 {current_ioengine} 失敗（匹配到錯誤關鍵字），嘗試 fallback 到 {next_engine}")
                else:
                    logging.warning(f"I/O 引擎 {current_ioengine} 失敗（未匹配到特定關鍵字，但嘗試 fallback 到 {next_engine}）")
                
                # 重新構建 FIO 命令
                fio_command = fio_command.replace(f"--ioengine={current_ioengine}", f"--ioengine={next_engine}")
                
                # 如果 fallback 到 io_uring，添加優化參數
                if next_engine == "io_uring" and "--sqthread_poll=0" not in fio_command:
                    io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                    fio_command += f" {io_uring_opts}"
                    logging.info(f"Fallback 到 io_uring 引擎，添加優化參數: {io_uring_opts}")
                
                # 使用 apply_binding_to_command 確保與正常流程一致的 CPU 綁定
                final_command = apply_binding_to_command(
                    fio_command,
                    "Formal FIO (Fallback)",
                    taskset_cpulist
                )
                
                # 打印最終的 FIO 命令（用於調試）
                logging.info("=" * 80)
                logging.info(f"[DEBUG] Formal FIO Test (Fallback to {next_engine}) - Final FIO Command:")
                logging.info(f"[DEBUG] {final_command}")
                logging.info("=" * 80)
                
                logging.info(f"使用 fallback I/O 引擎 {next_engine} 重新執行...")
                print(f"使用 fallback I/O 引擎 {next_engine} 重新執行...")
                print("=" * 80)
                print(f"[DEBUG] Formal FIO Test (Fallback to {next_engine}) - Final FIO Command:")
                print(f"[DEBUG] {final_command}")
                print("=" * 80)
                result = subprocess.run(final_command, shell=True, text=True, capture_output=True)
                
                # 實時顯示 FIO 輸出
                if result.stdout:
                    print("FIO 輸出:")
                    print(result.stdout)
                if result.stderr:
                    print("FIO 錯誤輸出:")
                    print(result.stderr)
                current_ioengine = next_engine
            else:
                # 沒有更多 fallback 選項
                logging.error(f"所有可用的 I/O 引擎都已嘗試，測試仍然失敗")
                logging.error(f"最後一次錯誤輸出:\n{full_error_output}")
                break

        # 記錄 FIO 執行結果
        print("=" * 80)
        print("FIO 測試執行結果")
        print("=" * 80)
        print(f"返回碼: {result.returncode}")
        print(f"最終使用的 I/O 引擎: {current_ioengine}")
        if current_ioengine != ioengine:
            print(f"原始 I/O 引擎: {ioengine} → 最終 I/O 引擎: {current_ioengine}")
        
        if result.returncode == 0:
            print("FIO 測試執行成功")
            logging.info("FIO 測試執行成功")
        else:
            print("FIO 測試執行失敗")
            logging.error("FIO 測試執行失敗")
        
        print("=" * 80)
        
        # 同時記錄到日誌
        logging.info("=" * 80)
        logging.info("FIO 測試執行結果")
        logging.info("=" * 80)
        logging.info(f"返回碼: {result.returncode}")
        logging.info(f"最終使用的 I/O 引擎: {current_ioengine}")
        if current_ioengine != ioengine:
            logging.info(f"原始 I/O 引擎: {ioengine} → 最終 I/O 引擎: {current_ioengine}")
        
        if result.returncode == 0:
            logging.info("FIO 測試執行成功")
        else:
            logging.error("FIO 測試執行失敗")
        logging.info("=" * 80)
        
        # 停止 mpstat 監控（如果正在運行）- 使用輔助函數
        output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
        stop_mpstat_monitoring(mpstat_process, stage_name="", result_folder=result_folder, output_file=output_file)
        # 停止 iostat 監控（如果正在運行）
        iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
        stop_iostat_monitoring(iostat_process, stage_name="", result_folder=result_folder, output_file=iostat_output_file)
        
        print(f"[DEBUG] FIO return code: {result.returncode}")
        logging.info(f"[DEBUG] FIO return code: {result.returncode}")

        if result.returncode == 0:
            logging.info(f"FIO test {test_name} completed successfully on {device}")
            print(f"[DEBUG] FIO test {test_name} completed successfully")
            
            # 記錄完整的 FIO 輸出結果到日誌
            if result.stdout:
                logging.info(f"{test_name} 完整輸出結果:\n{result.stdout}")
            
            # 解析 FIO 輸出結果
            try:
                bandwidth, iops = parse_fio_output(result.stdout)
                print(f"[DEBUG] Parsed bandwidth: {bandwidth}, iops: {iops}")
                
                return {
                    'test_name': test_name,
                    'device': device,
                    'bandwidth': bandwidth,
                    'iops': iops,
                    'iodepth': iodepth,
                    'numjobs': numjobs,
                    'ioengine': current_ioengine,
                    'runtime': runtime
                }
            except Exception as e:
                logging.warning(f"無法解析 FIO 輸出: {e}")
                print(f"[DEBUG] 無法解析 FIO 輸出: {e}")
                return {
                    'test_name': test_name,
                    'device': device,
                    'iodepth': iodepth,
                    'numjobs': numjobs,
                    'ioengine': current_ioengine,
                    'runtime': runtime,
                    'status': 'completed_but_unparsed'
                }
        else:
            # 記錄詳細的錯誤資訊
            error_msg = f"FIO test {test_name} failed on {device} (return code: {result.returncode})"
            logging.error(error_msg)
            print(f"[DEBUG] {error_msg}")
            
            # 記錄完整的錯誤輸出
            if result.stderr:
                logging.error(f"FIO stderr 輸出:\n{result.stderr}")
                print(f"[ERROR] FIO 錯誤輸出:\n{result.stderr}")
            if result.stdout:
                logging.error(f"FIO stdout 輸出:\n{result.stdout}")
                print(f"[ERROR] FIO 標準輸出:\n{result.stdout}")
            
            logging.error(f"最終使用的 I/O 引擎: {current_ioengine}")
            logging.error(f"如果問題持續，請檢查：")
            logging.error(f"  1. 設備 {device} 是否可用")
            logging.error(f"  2. I/O 引擎 {current_ioengine} 是否支援此設備")
            logging.error(f"  3. 系統權限是否足夠（某些引擎需要 root 權限）")
            logging.error(f"  4. 設備是否被其他進程使用")
            
            return None

    except subprocess.CalledProcessError as e:
        logging.error(f"Error during {test_name} on {device}: {e}")
        print(f"[DEBUG] Exception in run_fio_test: {e}")
        # 確保在異常情況下也停止 mpstat
        if 'mpstat_process' in locals():
            output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
            stop_mpstat_monitoring(mpstat_process, stage_name="", result_folder=result_folder, output_file=output_file)
        # 確保在異常情況下也停止 iostat
        if 'iostat_process' in locals():
            iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
            stop_iostat_monitoring(iostat_process, stage_name="", result_folder=result_folder, output_file=iostat_output_file)
        return None
    except Exception as e:
        logging.error(f"Unexpected error during {test_name} on {device}: {e}")
        print(f"[DEBUG] Unexpected exception in run_fio_test: {e}")
        # 確保在異常情況下也停止 mpstat
        if 'mpstat_process' in locals():
            output_file = getattr(mpstat_process, 'output_file', None) if mpstat_process else None
            stop_mpstat_monitoring(mpstat_process, stage_name="", result_folder=result_folder, output_file=output_file)
        # 確保在異常情況下也停止 iostat
        if 'iostat_process' in locals():
            iostat_output_file = getattr(iostat_process, 'output_file', None) if iostat_process else None
            stop_iostat_monitoring(iostat_process, stage_name="", result_folder=result_folder, output_file=iostat_output_file)
        return None


def run_device_tests(device, tests, result_folder, runtime, market_name, form_factor, test_config, task_set=None, log_bandwidth=True, qos_mode=False, test_type=None, enable_numa_binding=False, enable_mpstat=False, mpstat_monitor_all_cpus=False, enable_iostat=False):
    try:
        if not isinstance(tests, list):
            raise ValueError(f"Invalid tests format: {tests}")

        logging.info(f"\n Begin FIO test for device: {device}")
        logging.info(f"Executing test sequence for {device}:")
        for i, test in enumerate(tests):
            logging.info(f"  {i+1:02d}. {test.get('name', 'Unnamed')} | RW: {test.get('rw')} | BS: {test.get('bs')}")
        
        # 檢測設備的 NUMA NODE 並收集資訊
        numa_node = None
        numa_info = None
        
        if enable_numa_binding:
            logging.info(f"開始檢測設備 {device} 的 NUMA 拓撲...")
            
            # 收集 NUMA 資訊
            from utils.file_utils import collect_numa_info
            numa_info = collect_numa_info(device, enable_numa_binding)
            # 優先使用精確檢測（BDF/sysfs）
            detected_numa_node = get_device_numa_node(device)
            if detected_numa_node is not None:
                numa_node = detected_numa_node
                numa_info['node'] = detected_numa_node
                numa_info['memory_node'] = detected_numa_node
                try:
                    bdf_map = get_pcie_bdf([device])
                    bdf_val = (bdf_map or {}).get(device)
                    if bdf_val and bdf_val != "BDF_NOT_FOUND":
                        sysfs_path = f"/sys/bus/pci/devices/{bdf_val}/numa_node"
                        if os.path.exists(sysfs_path):
                            with open(sysfs_path, 'r') as f:
                                sysfs_value = f.read().strip()
                            logging.info(f"NUMA verification: cat {sysfs_path} -> {sysfs_value}")
                except Exception as verify_err:
                    logging.warning(f"NUMA verification (sysfs) failed: {verify_err}")
                fallback_cpus = get_numa_node_cpus(detected_numa_node)
                if fallback_cpus:
                    # 轉換成與 numactl 輸出類似的空白分隔形式，便於閱讀
                    numa_info['cpu_range'] = fallback_cpus.replace(',', ' ')
                    logging.info(f"NUMA CPU list (override from detected node {detected_numa_node}): {numa_info['cpu_range']}")
            else:
                numa_node = numa_info['node']
            
            # 輸出詳細的綁定資訊
            logging.info(f"NUMA 綁定總結:")
            logging.info(f"設備: {device}")
            logging.info(f"綁定到 NUMA NODE: {numa_node}")
            logging.info(f"將使用命令: numactl --cpunodebind={numa_node} --membind={numa_node}")
            logging.info(f"這將確保 FIO 測試在指定的 NUMA NODE 上執行")
            
            # 輸出到控制台
            print(f"設備 {device} 檢測到 NUMA NODE: {numa_node}")
            print(f"將使用 NUMA 綁定: numactl --cpunodebind={numa_node} --membind={numa_node}")
            
            # 創建設備專用的 NUMA 日誌
            from utils.file_utils import create_device_numa_log
            create_device_numa_log(result_folder, device, numa_info)
            
        else:
            logging.info(f"已禁用 NUMA 綁定，使用系統預設設定")
            print(f"已禁用 NUMA 綁定，FIO 將使用系統預設的 CPU 和記憶體分配")
            
            # 即使禁用 NUMA 綁定，也收集基本資訊用於日誌
            from utils.file_utils import collect_numa_info
            numa_info = collect_numa_info(device, enable_numa_binding)

        # 準備 CSV 檔案路徑 - 根據測試類型命名
        if qos_mode:
            csv_filename = os.path.join(result_folder, f"{market_name}_QoS_summary_results.csv")
        elif test_type and test_type.lower() == "latency":
            csv_filename = os.path.join(result_folder, f"{market_name}_Latency_summary_results.csv")
        elif test_type and test_type.lower() == "consistency":
            csv_filename = os.path.join(result_folder, f"{market_name}_Consistency_summary_results.csv")
        else:
            # 預設為 Bandwidth 測試
            csv_filename = os.path.join(result_folder, f"{market_name}_Bandwidth_summary_results.csv")
        
        test_results = []
        for i, test in enumerate(tests):
            logging.info(f" Running test {i+1}/{len(tests)}: {test.get('name')} on {device}")
            print(f"[DEBUG] Running test {i+1}/{len(tests)}: {test.get('name')} on {device}")
            print(f"[DEBUG] Test details: {test}")

            # 準備 CPU 綁定清單（依 numjobs 從該 NUMA node 取前 N 顆）
            taskset_cpulist = None
            try:
                if enable_numa_binding and numa_node is not None:
                    # 解析該 node 的 CPU 範圍字串，組成整數列表
                    cpu_range_str = (numa_info or {}).get('cpu_range') or ''
                    cpu_ids = []
                    for token in cpu_range_str.replace(',', ' ').split():
                        token = token.strip()
                        if not token:
                            continue
                        if '-' in token:
                            try:
                                start, end = map(int, token.split('-'))
                                cpu_ids.extend(list(range(start, end + 1)))
                            except ValueError:
                                continue
                        elif token.isdigit():
                            cpu_ids.append(int(token))
                    # 若未成功解析，改用系統查詢
                    if not cpu_ids:
                        fallback_cpus = get_numa_node_cpus(numa_node)
                        if fallback_cpus:
                            for token in fallback_cpus.split(','):
                                token = token.strip()
                                if token.isdigit():
                                    cpu_ids.append(int(token))
                    # 依 numjobs 取前 N 顆
                    desired = int(test.get('numjobs', 1) or 1)
                    if cpu_ids:
                        selected = cpu_ids[:desired]
                        if not selected:
                            selected = cpu_ids
                        if selected:
                            # taskset 支援以逗號清單表示，這裡使用逗號形式，避免跨段轉為範圍字串的複雜度
                            taskset_cpulist = ','.join(str(c) for c in selected)
            except Exception:
                taskset_cpulist = None
            result = run_fio_test(
                result_folder=result_folder,
                device=device,
                test_name=test["name"],
                rw=test["rw"],
                bs=test["bs"],
                iodepth=test["iodepth"],
                numjobs=test["numjobs"],
                runtime=runtime,
                market_name=market_name,
                form_factor=form_factor,
                test_config=test_config,
                precondition=test.get("precondition", False),
                rwmixread=test.get("rwmixread", None),
                log_bandwidth=log_bandwidth,
                qos_mode=qos_mode,
                test_type=test_type,
                numa_node=numa_node,
                taskset_cpulist=taskset_cpulist,
                enable_mpstat=enable_mpstat,
                mpstat_monitor_all_cpus=mpstat_monitor_all_cpus,
                enable_iostat=enable_iostat
            )
            print(f"[DEBUG] Single test result: {result}")
            if result:
                test_results.append(result)
                logging.info(f"Test {test.get('name')} completed for {device}")
                print(f"Test {test.get('name')} completed for {device}")
                
                # 立即將測試結果寫入 CSV
                from utils.file_utils import write_to_csv, write_qos_to_csv
                
                if qos_mode:
                    # QoS 測試結果寫入
                    csv_row = [
                        result.get('device', device),
                        result.get('test_name', 'Unknown'),
                        result.get('bandwidth', 'N/A'),
                        result.get('iops', 'N/A'),
                        result.get('iodepth', 'N/A'),
                        result.get('numjobs', 'N/A'),
                        result.get('ioengine', 'N/A'),
                        result.get('runtime', runtime),
                        'QoS',  # Test Type
                        test.get('percentile', 'N/A')  # 從測試案例中取得百分位數
                    ]
                    try:
                        write_result = write_qos_to_csv(csv_filename, csv_row)
                        if not write_result:
                            logging.error(f"QoS 測試結果寫入失敗: {test.get('name')}")
                            print(f"QoS CSV 寫入失敗，嘗試使用回退方法...")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_qos_to_csv_fallback
                                fallback_result = write_qos_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"QoS 回退方法成功寫入: {test.get('name')}")
                                    print(f"QoS 使用回退方法成功寫入: {test.get('name')}")
                                else:
                                    logging.error(f"QoS 回退方法也失敗: {test.get('name')}")
                                    print(f"QoS 回退方法也失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"QoS 回退方法異常: {fallback_e}")
                                print(f"QoS 回退方法異常: {fallback_e}")
                        else:
                            logging.info(f"QoS CSV 寫入成功: {test.get('name')}")
                    except Exception as e:
                        logging.error(f"QoS 測試結果寫入異常: {e}")
                        print(f"QoS CSV 寫入異常: {e}")
                        # 嘗試使用回退方法
                        try:
                            from utils.file_utils import write_qos_to_csv_fallback
                            fallback_result = write_qos_to_csv_fallback(csv_filename, csv_row)
                            if fallback_result:
                                logging.info(f"QoS 異常後回退方法成功: {test.get('name')}")
                                print(f"QoS 異常後回退方法成功: {test.get('name')}")
                            else:
                                logging.error(f"QoS 異常後回退方法失敗: {test.get('name')}")
                                print(f"QoS 異常後回退方法失敗: {test.get('name')}")
                        except Exception as fallback_e:
                            logging.error(f"QoS 異常後回退方法也異常: {fallback_e}")
                            print(f"QoS 異常後回退方法也異常: {fallback_e}")
                else:
                    # 一般測試結果寫入
                    # 檢查是否為 prefill_only 模式
                    if result.get('test_name', '').endswith('_prefill_only'):
                        # prefill_only 模式：只記錄 prefill 執行，不記錄效能數據
                        csv_row = [
                            result.get('device', device),
                            result.get('test_name', 'Unknown'),
                            'Prefill Only',  # bandwidth
                            'Prefill Only',  # iops
                            result.get('iodepth', ''),
                            result.get('numjobs', ''),
                            result.get('ioengine', ''),
                            result.get('runtime', ''),
                            result.get('test_name', ''),
                            0,  # read_iops
                            0,  # write_iops
                            0,  # total_iops
                            'prefill'  # workload_type
                        ]
                        try:
                            write_result = write_to_csv(csv_filename, csv_row)
                            if not write_result:
                                logging.error(f"prefill 測試結果寫入失敗: {test.get('name')}")
                                print(f"prefill CSV 寫入失敗，嘗試使用回退方法...")
                                # 嘗試使用回退方法
                                try:
                                    from utils.file_utils import write_to_csv_fallback
                                    fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                    if fallback_result:
                                        logging.info(f"prefill 回退方法成功寫入: {test.get('name')}")
                                        print(f"prefill 使用回退方法成功寫入: {test.get('name')}")
                                    else:
                                        logging.error(f"prefill 回退方法也失敗: {test.get('name')}")
                                        print(f"prefill 回退方法也失敗: {test.get('name')}")
                                except Exception as fallback_e:
                                    logging.error(f"prefill 回退方法異常: {fallback_e}")
                                    print(f"prefill 回退方法異常: {fallback_e}")
                            else:
                                logging.info(f"prefill CSV 寫入成功: {test.get('name')}")
                        except Exception as e:
                            logging.error(f"prefill 測試結果寫入異常: {e}")
                            print(f"prefill CSV 寫入異常: {e}")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_to_csv_fallback
                                fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"prefill 異常後回退方法成功: {test.get('name')}")
                                    print(f"prefill 異常後回退方法成功: {test.get('name')}")
                                else:
                                    logging.error(f"prefill 異常後回退方法失敗: {test.get('name')}")
                                    print(f"prefill 異常後回退方法失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"prefill 異常後回退方法也異常: {fallback_e}")
                                print(f"prefill 異常後回退方法也異常: {fallback_e}")
                    else:
                        # 正常測試結果寫入
                        # 嘗試自動判斷 workload type
                        workload_type = ''
                        test_name = result.get('test_name', '').lower()
                        if 'rw' in test_name or 'mix' in test_name:
                            workload_type = 'mixed'
                        elif 'read' in test_name:
                            workload_type = 'read'
                        elif 'write' in test_name:
                            workload_type = 'write'
                        
                        # 處理 IOPS 數據
                        iops_val = result.get('iops', 0)
                        read_iops = write_iops = 0
                        
                        # 安全處理 IOPS 值，避免 None 值
                        if iops_val is not None and iops_val != 0:
                            if workload_type == 'read':
                                read_iops = iops_val
                            elif workload_type == 'write':
                                write_iops = iops_val
                            elif workload_type == 'mixed':
                                read_iops = iops_val // 2
                                write_iops = iops_val // 2
                        
                        total_iops = read_iops + write_iops
                        
                        csv_row = [
                            result.get('device', device),
                            result.get('test_name', 'Unknown'),
                            result.get('bandwidth', ''),
                            result.get('iops', ''),
                            result.get('iodepth', ''),
                            result.get('numjobs', ''),
                            result.get('ioengine', ''),
                            result.get('runtime', ''),
                            result.get('test_name', ''),
                            read_iops,
                            write_iops,
                            total_iops,
                            workload_type
                        ]
                        try:
                            write_result = write_to_csv(csv_filename, csv_row)
                            if not write_result:
                                logging.error(f"正常測試結果寫入失敗: {test.get('name')}")
                                print(f"CSV 寫入失敗，嘗試使用回退方法...")
                                # 嘗試使用回退方法
                                try:
                                    from utils.file_utils import write_to_csv_fallback
                                    fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                    if fallback_result:
                                        logging.info(f"回退方法成功寫入: {test.get('name')}")
                                        print(f"使用回退方法成功寫入: {test.get('name')}")
                                    else:
                                        logging.error(f"回退方法也失敗: {test.get('name')}")
                                        print(f"回退方法也失敗: {test.get('name')}")
                                except Exception as fallback_e:
                                    logging.error(f"回退方法異常: {fallback_e}")
                                    print(f"回退方法異常: {fallback_e}")
                            else:
                                logging.info(f"CSV 寫入成功: {test.get('name')}")
                        except Exception as e:
                            logging.error(f"正常測試結果寫入異常: {e}")
                            print(f"CSV 寫入異常: {e}")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_to_csv_fallback
                                fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"異常後回退方法成功: {test.get('name')}")
                                    print(f"異常後回退方法成功: {test.get('name')}")
                                else:
                                    logging.error(f"異常後回退方法失敗: {test.get('name')}")
                                    print(f"異常後回退方法失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"異常後回退方法也異常: {fallback_e}")
                                print(f"異常後回退方法也異常: {fallback_e}")
                
                print(f"已將 {test.get('name')} 測試結果寫入 CSV: {csv_filename}")
            else:
                logging.error(f"Test {test.get('name')} failed for {device}")
                print(f"Test {test.get('name')} failed for {device}")
                print(f"[DEBUG] Test {test.get('name')} 失敗，繼續執行下一個測試...")

        print(f"[DEBUG] All test_results: {test_results}")
        if not test_results:
            raise Exception("No test results were collected")

        # 創建被測試設備的 NUMA 摘要（如果有多個設備，這個會在每個設備測試完成後被調用）
        # 注意：這裡只為當前設備創建摘要，全域摘要會在 main 程式中創建
        if numa_info:
            from utils.file_utils import create_tested_devices_numa_summary
            # 為單一設備創建摘要
            single_device_info = {device: numa_info}
            create_tested_devices_numa_summary(result_folder, single_device_info)

        return {
            'test_results': test_results,
            'device': device,
            'test_type': 'Bandwith' if not qos_mode else 'QoS',
            'numa_info': numa_info  # 返回 NUMA 資訊供主程式使用
        }

    except Exception as e:
        logging.error(f"Error during tests for device {device}: {e}")
        print(f"[DEBUG] Exception in run_device_tests: {e}")
        raise 