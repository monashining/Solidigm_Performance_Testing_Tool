import os
import logging
import subprocess
import json
from utils.file_utils import write_to_csv, write_qos_to_csv, write_to_csv_fallback, write_qos_to_csv_fallback, sanitize_folder_name

# 移除 log_path 與 logging.basicConfig 設定，只保留 logging.info/debug/error 呼叫

def get_device_numa_node(device):
    """
    檢測指定設備所在的 NUMA NODE，並輸出詳細的系統 NUMA 資訊
    
    Args:
        device (str): 設備名稱，例如 'nvme0n1', 'sda'
    
    Returns:
        int: NUMA NODE 編號，如果檢測失敗則返回 0
    """
    logging.info(f"🔍 開始檢測設備 {device} 的 NUMA NODE...")
    
    # 1. 首先嘗試獲取設備的 BDF 和 PCIe 拓撲資訊
    device_bdf = None
    device_numa_node = None
    
    try:
        if device.startswith("nvme"):
            # 對於 NVMe 設備，使用 nvme list 獲取詳細資訊
            logging.info(f"🔍 檢測 NVMe 設備 {device} 的 PCIe 拓撲...")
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
                            logging.info(f"📊 NVMe 設備 {device} 的 BDF: {device_bdf}")
                            break
                except Exception as e:
                    logging.warning(f"⚠️ 解析 nvme list 輸出時發生錯誤: {e}")
            
            # 如果無法通過 nvme list 獲取，嘗試通過 sysfs
            if not device_bdf or device_bdf == 'N/A':
                logging.info(f"🔍 嘗試通過 sysfs 獲取 {device} 的 BDF...")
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
                                            logging.info(f"✅ 通過 sysfs 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                                            return device_numa_node
                except Exception as e:
                    logging.warning(f"⚠️ 通過 sysfs 檢測 NUMA NODE 時發生錯誤: {e}")
        
        # 對於 SATA 設備，嘗試獲取 SCSI 拓撲資訊
        elif device.startswith("sd"):
            logging.info(f"🔍 檢測 SATA 設備 {device} 的 SCSI 拓撲...")
            try:
                # 獲取 SCSI 設備的 NUMA 節點
                scsi_path = f"/sys/class/block/{device}/device"
                if os.path.exists(scsi_path):
                    numa_path = os.path.join(scsi_path, 'numa_node')
                    if os.path.exists(numa_path):
                        with open(numa_path, 'r') as f:
                            device_numa_node = int(f.read().strip())
                            logging.info(f"✅ 通過 sysfs 檢測到 {device} 的 NUMA NODE: {device_numa_node}")
                            return device_numa_node
            except Exception as e:
                logging.warning(f"⚠️ 通過 sysfs 檢測 SATA 設備 NUMA NODE 時發生錯誤: {e}")
    
    except Exception as e:
        logging.warning(f"⚠️ 檢測設備拓撲時發生錯誤: {e}")
    
    # 2. 如果無法直接檢測到設備的 NUMA NODE，則分析系統 NUMA 拓撲
    logging.info(f"🔍 無法直接檢測設備 NUMA NODE，開始分析系統 NUMA 拓撲...")
    
    # 收集系統 NUMA 拓撲資訊
    numa_info = {}
    
    try:
        # 方法 1: 使用 numactl --hardware 檢查
        logging.info(f"🔍 執行 numactl --hardware 檢查系統 NUMA 拓撲...")
        result = subprocess.run(
            "numactl --hardware", 
            shell=True, 
            capture_output=True, 
            text=True, 
            timeout=10
        )
        
        if result.returncode == 0:
            logging.info(f"✅ 成功執行 numactl --hardware")
            logging.info(f"📊 numactl --hardware 完整輸出:")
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
                        logging.info(f"📊 可用的 NUMA 節點: {numa_info['available_nodes']}")
                    except Exception as e:
                        logging.warning(f"⚠️ 解析 available 行時發生錯誤: {e}")
                        numa_info['available_nodes'] = []
                
                elif line.startswith('node ') and not line.startswith('node distances:'):
                    # 解析 NUMA 節點詳細資訊（排除 distances 行）
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            current_node = int(parts[1])
                            numa_info['numa_nodes'].append(current_node)
                            logging.info(f"📊 發現 NUMA 節點: {current_node}")
                        except ValueError:
                            # 如果不是數字，跳過這行
                            logging.debug(f"⚠️ 跳過非節點行: {line}")
                            continue
                
                elif current_node is not None and 'cpus:' in line:
                    # 解析 CPU 核心分配
                    cpus = line.split(':')[1].strip()
                    numa_info.setdefault('cpu_allocation', {})[current_node] = cpus
                    logging.info(f"🔢 NUMA 節點 {current_node} 的 CPU 核心: {cpus}")
                
                elif current_node is not None and 'size:' in line:
                    # 解析記憶體大小
                    size = line.split(':')[1].strip()
                    numa_info.setdefault('memory_allocation', {})[current_node] = size
                    logging.info(f"💾 NUMA 節點 {current_node} 的記憶體: {size}")
            
            # 檢查是否有多個 NUMA NODE
            if len(numa_info['numa_nodes']) > 1:
                logging.info(f"📊 檢測到多個 NUMA NODE: {numa_info['numa_nodes']}")
                
                # 智能選擇 NUMA NODE
                if device.startswith("nvme"):
                    if device_bdf and device_bdf != 'N/A':
                        # 如果有 BDF 資訊，嘗試分析 PCIe 拓撲
                        logging.info(f"🔍 分析 NVMe 設備 {device} 的 BDF: {device_bdf}")
                        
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
                                logging.info(f"📊 lspci 輸出: {lspci_output}")
                                
                                # 分析 PCIe 拓撲，通常 BDF 格式為 XX:XX.X
                                # 第一個數字通常表示 PCIe 根複合體，可能對應 NUMA 節點
                                if ':' in device_bdf:
                                    pcie_root = device_bdf.split(':')[0]
                                    try:
                                        pcie_root_num = int(pcie_root, 16)
                                        # 根據 PCIe 根複合體選擇 NUMA 節點
                                        if pcie_root_num < 0x80:  # 通常 0x00-0x7F 對應第一個 CPU 插槽
                                            selected_node = 0
                                            logging.info(f"🔗 根據 BDF {device_bdf} (PCIe 根 0x{pcie_root}) 選擇 NUMA NODE 0")
                                        else:
                                            selected_node = 1 if 1 in numa_info['numa_nodes'] else 0
                                            logging.info(f"🔗 根據 BDF {device_bdf} (PCIe 根 0x{pcie_root}) 選擇 NUMA NODE {selected_node}")
                                    except ValueError:
                                        # 如果無法解析，使用預設邏輯
                                        selected_node = 0
                                        logging.info(f"🔗 無法解析 BDF {device_bdf}，使用預設 NUMA NODE 0")
                                else:
                                    selected_node = 0
                                    logging.info(f"🔗 BDF 格式異常 {device_bdf}，使用預設 NUMA NODE 0")
                            else:
                                selected_node = 0
                                logging.info(f"🔗 lspci 執行失敗，使用預設 NUMA NODE 0")
                        except Exception as e:
                            logging.warning(f"⚠️ 分析 PCIe 拓撲時發生錯誤: {e}")
                            selected_node = 0
                            logging.info(f"🔗 使用預設 NUMA NODE 0")
                    else:
                        selected_node = 0
                        logging.info(f"🔗 NVMe 設備 {device} 無 BDF 資訊，使用預設 NUMA NODE 0")
                else:
                    # SATA 設備的選擇邏輯
                    selected_node = 1 if 1 in numa_info['numa_nodes'] else 0
                    logging.info(f"🔗 SATA 設備 {device} 選擇 NUMA NODE {selected_node}")
                
                # 輸出詳細的綁定資訊
                logging.info(f"🎯 最終選擇: 設備 {device} 綁定到 NUMA NODE {selected_node}")
                if device_bdf and device_bdf != 'N/A':
                    logging.info(f"   📊 BDF: {device_bdf}")
                if 'cpu_allocation' in numa_info and selected_node in numa_info['cpu_allocation']:
                    logging.info(f"   🔢 CPU 核心: {numa_info['cpu_allocation'][selected_node]}")
                if 'memory_allocation' in numa_info and selected_node in numa_info['memory_allocation']:
                    logging.info(f"    💾 記憶體: {numa_info['memory_allocation'][selected_node]}")
                
                return selected_node
            else:
                logging.info(f"📊 檢測到單一 NUMA NODE: {numa_info['numa_nodes']}")
                return 0
                
        else:
            logging.warning(f"⚠️ numactl --hardware 執行失敗: {result.stderr}")
            
    except subprocess.TimeoutExpired:
        logging.error(f"❌ numactl 命令執行超時")
    except Exception as e:
        logging.error(f"❌ 執行 numactl 時發生錯誤: {e}")
    
    try:
        # 方法 2: 使用 lscpu 檢查
        logging.info(f"🔍 執行 lscpu 檢查系統 CPU 和 NUMA 資訊...")
        result = subprocess.run(
            "lscpu", 
            shell=True, 
            capture_output=True, 
            text=True, 
            timeout=10
        )
        
        if result.returncode == 0:
            logging.info(f"✅ 成功執行 lscpu")
            logging.info(f"📊 lscpu 完整輸出:")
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
                    logging.info(f"📊 lscpu 檢測到 {numa_count} 個 NUMA NODE")
                    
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
                                            logging.info(f"🔗 lscpu: 根據 BDF {device_bdf} 選擇 NUMA NODE 0")
                                        else:
                                            selected_node = 1 if 1 in numa_info.get('available_nodes', []) else 0
                                            logging.info(f"🔗 lscpu: 根據 BDF {device_bdf} 選擇 NUMA NODE {selected_node}")
                                    except ValueError:
                                        selected_node = 0
                                        logging.info(f"🔗 lscpu: 無法解析 BDF {device_bdf}，使用預設 NUMA NODE 0")
                                else:
                                    selected_node = 0
                                    logging.info(f"🔗 lscpu: BDF 格式異常，使用預設 NUMA NODE 0")
                            else:
                                selected_node = 0
                                logging.info(f"🔗 lscpu: NVMe 設備 {device} 無 BDF 資訊，選擇 NUMA NODE 0")
                        else:
                            selected_node = 1 if 1 in numa_info.get('available_nodes', []) else 0
                            logging.info(f"🔗 lscpu: SATA 設備 {device} 選擇 NUMA NODE {selected_node}")
                        
                        logging.info(f"🎯 lscpu 最終選擇: 設備 {device} 綁定到 NUMA NODE {selected_node}")
                        if device_bdf and device_bdf != 'N/A':
                            logging.info(f"   📊 BDF: {device_bdf}")
                        return selected_node
                    else:
                        logging.info(f"📊 lscpu: 檢測到單一 NUMA NODE")
                        return 0
                        
        else:
            logging.warning(f"⚠️ lscpu 執行失敗: {result.stderr}")
            
    except subprocess.TimeoutExpired:
        logging.error(f"❌ lscpu 命令執行超時")
    except Exception as e:
        logging.error(f"❌ 執行 lscpu 時發生錯誤: {e}")
    
    # 如果所有方法都失敗，返回預設值
    logging.warning(f"⚠️ 無法檢測 NUMA NODE，使用預設值 0")
    logging.info(f"🔧 將使用預設 NUMA NODE 0 進行綁定")
    return 0


def test_numa_detection():
    """
    測試 NUMA NODE 檢測功能
    這個函數可以用來驗證檢測邏輯是否正確
    """
    test_devices = ["nvme0n1", "sda", "nvme1n1", "sdb"]
    
    print("🧪 開始測試 NUMA NODE 檢測功能...")
    print("=" * 50)
    
    for device in test_devices:
        print(f"\n📱 測試設備: {device}")
        numa_node = get_device_numa_node(device)
        print(f"📍 檢測結果: NUMA NODE {numa_node}")
        
        # 測試 numactl 命令生成
        if numa_node is not None:
            test_fio_cmd = "fio --name=test --filename=/dev/test --rw=read --bs=4k --size=1M"
            numactl_cmd = f"numactl --cpunodebind={numa_node} --membind={numa_node} {test_fio_cmd}"
            print(f"🔧 生成的 numactl 命令: {numactl_cmd}")
        else:
            print(f"❌ 無法檢測 NUMA NODE")
    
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


def run_fio_test(result_folder, device, test_name, rw, bs, iodepth, numjobs, runtime, 
                 market_name, form_factor, test_config, precondition=False, rwmixread=None, log_bandwidth=True, qos_mode=False, test_type=None, numa_node=None):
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
            logging.error(f"❌ test_config is None in run_fio_test for {device}. Skipping test.")
            print(f"[DEBUG] test_config is None in run_fio_test for {device}. Skipping test.")
            return

        test_case_info = next((t for t in test_config.get("test_cases", []) if t.get("name") == test_name), {})
        # 根據作業系統選擇預設 I/O 引擎
        import platform
        
        # 檢測作業系統
        logging.info("🔍 開始檢測作業系統以選擇 I/O 引擎...")
        
        # 統一使用 libaio 引擎
        default_ioengine = "libaio"
        logging.info("🖥️ 統一使用 libaio 引擎")
        
        # 檢查 I/O 引擎優先級：測試案例 > 設備預設 > 全域預設
        ioengine = None
        
        # 1. 檢查測試案例是否明確指定了 I/O 引擎
        if "ioengine" in test_case_info:
            ioengine = test_case_info["ioengine"]
            logging.info(f"📝 測試案例明確指定 I/O 引擎: {ioengine}")
            logging.info(f"✅ 使用測試案例指定的 I/O 引擎: {ioengine}")
        
        # 2. 檢查設備層級是否有 default_ioengine 設定
        elif "default_ioengine" in test_config:
            ioengine = test_config["default_ioengine"]
            logging.info(f"📝 設備層級指定預設 I/O 引擎: {ioengine}")
            logging.info(f"✅ 使用設備預設 I/O 引擎: {ioengine}")
        
        # 3. 使用程式碼預設值
        else:
            ioengine = default_ioengine
            logging.info(f"📝 使用程式碼預設 I/O 引擎: {ioengine}")
            logging.info(f"✅ 自動選擇 I/O 引擎: {ioengine}")
        
        # 為預條件選擇 I/O 引擎（優先序：precondition_ioengine > ioengine > default_ioengine > 預設）
        precondition_ioengine = None
        
        # 1. 檢查測試案例是否明確指定了預條件 I/O 引擎
        if "precondition_ioengine" in test_case_info:
            precondition_ioengine = test_case_info["precondition_ioengine"]
            logging.info(f"📝 測試案例明確指定預條件 I/O 引擎: {precondition_ioengine}")
            logging.info(f"✅ 使用測試案例指定的預條件 I/O 引擎: {precondition_ioengine}")
        
        # 2. 使用正式測試的 I/O 引擎
        else:
            precondition_ioengine = ioengine
            logging.info(f"📝 預條件使用與正式測試相同的 I/O 引擎: {precondition_ioengine}")
            logging.info(f"✅ 預條件 I/O 引擎: {precondition_ioengine}")
        
        # 記錄最終的 I/O 引擎選擇
        logging.info(f"🎯 最終使用的 I/O 引擎: {ioengine}")
        logging.info(f"🔧 I/O 引擎選擇完成，準備執行 FIO 測試...")
        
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

        # ---------- Preconditioning ----------
        if precondition:
            logging.info(f"⚙️ Running preconditioning for {test_name} on {device}...")
            
            # 步驟 1: 格式化設備
            if not skip_format:
                if is_nvme:
                    try:
                        subprocess.run(f"nvme format /dev/{device} -s 1 -n 1", shell=True, check=True)
                        logging.info(f"✅ nvme format completed on {device} before preconditioning.")
                    except subprocess.CalledProcessError as e:
                        logging.warning(f"⚠️ nvme format failed on {device}, trying 'blkdiscard'...")
                        try:
                            subprocess.run(f"blkdiscard /dev/{device}", shell=True, check=True)
                            logging.info(f"✅ Fallback to 'blkdiscard' succeeded on {device}.")
                        except subprocess.CalledProcessError as e2:
                            logging.error(f"❌ blkdiscard also failed on {device}: {e2}")
                            precondition = False
                else:
                    logging.info(f"Skipping blkdiscard on {device} (not NVMe).")
            else:
                logging.info("⏭️ skip_format=true: 跳過格式化步驟")

            if precondition:
                # 步驟 2: 執行 Sequential Prefill (Fill Device)
                sequential_prefill_config = test_config.get("precondition", {}).get("write", {})
                if sequential_prefill_config and not skip_seq_prefill:
                    logging.info(f"📝 Executing Sequential Prefill (Fill Device) for {test_name}...")
                    logging.info(f"🔧 預條件使用 I/O 引擎: {precondition_ioengine}")
                    base_pre_log_path = os.path.splitext(pre_log_file)[0]
                    
                    # 構建預條件 FIO 命令
                    sequential_prefill_command = (
                        f"fio --name=Sequential_Prefill --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={sequential_prefill_config['bs']} --rw={sequential_prefill_config['rw']} "
                        f"--iodepth={sequential_prefill_config['iodepth']} --numjobs={sequential_prefill_config['numjobs']} "
                        f"--randrepeat=0 --norandommap --group_reporting --buffered=0 --stonewall "
                        f"--status-interval=5s --eta-newline=5s --eta=always"
                    )
                    
                    # 為 io_uring 引擎添加優化參數
                    if precondition_ioengine == "io_uring":
                        io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                        sequential_prefill_command += f" {io_uring_opts}"
                        logging.info(f"🔧 為預條件 io_uring 引擎添加優化參數: {io_uring_opts}")



                    # 只有在 log_bandwidth 為 True 時才加入 log 相關參數
                    if log_bandwidth:
                        sequential_prefill_command += (
                            f" --write_bw_log={base_pre_log_path} "
                            f"--write_iops_log={base_pre_log_path} "
                            f"--write_lat_log={base_pre_log_path} "
                            f"--log_avg_msec=1000"
                        )

                    if sequential_prefill_config.get("mode") == "runtime":
                        sequential_prefill_command += f" --runtime={sequential_prefill_config['value']} --time_based=1"
                    elif sequential_prefill_config.get("mode") == "loop":
                        sequential_prefill_command += f" --loops={sequential_prefill_config['value']}"

                    if sequential_prefill_config.get("fill_device"):
                        sequential_prefill_command += " --size=100% --fill_device=1"



                    # Sequential Prefill 使用原始執行方式，避免長時間運行時的緩衝問題
                    logging.info(f"🔧 執行 Sequential Prefill 命令: {sequential_prefill_command}")
                    result = subprocess.run(sequential_prefill_command, shell=True, check=True)
                    logging.info(f"✅ Sequential Prefill (Fill Device) completed for {device}")
                else:
                    if skip_seq_prefill:
                        logging.info("⏭️ skip_seq_prefill=true: 略過 Sequential Prefill")
                    else:
                        logging.warning(f"⚠️ No sequential prefill configuration found for {test_name}")

                # 步驟 3: 執行 2 次循環的 Sequential Write
                if not skip_seq_two_loop:
                    logging.info(f"🔄 Executing 2-loop Sequential Write for {test_name}...")
                    logging.info(f"🔧 預條件使用 I/O 引擎: {precondition_ioengine}")
                    
                    # 構建預條件 FIO 命令
                    loop_sequential_write_command = (
                        f"fio --name=Loop_Sequential_Write --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={bs} --rw=write --iodepth={iodepth} --numjobs={numjobs} "
                        f"--randrepeat=0 --norandommap --group_reporting --buffered=0 --stonewall "
                        f"--loops=2 --size=100% --status-interval=5s --eta-newline=5s --eta=always"
                    )
                    
                    # 為 io_uring 引擎添加優化參數
                    if precondition_ioengine == "io_uring":
                        io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                        loop_sequential_write_command += f" {io_uring_opts}"
                        logging.info(f"🔧 為預條件 io_uring 引擎添加優化參數: {io_uring_opts}")



                    # 記錄日誌
                    if log_bandwidth:
                        loop_log_path = os.path.join(result_folder, f"{device}_{test_name}_loop_write_log")
                        loop_sequential_write_command += (
                            f" --write_bw_log={loop_log_path} "
                            f"--write_iops_log={loop_log_path} "
                            f"--write_lat_log={loop_log_path} "
                            f"--log_avg_msec=1000"
                        )

                    # 2-loop Sequential Write 使用原始執行方式，避免長時間運行時的緩衝問題
                    logging.info(f"🔧 執行 2-loop Sequential Write 命令: {loop_sequential_write_command}")
                    result = subprocess.run(loop_sequential_write_command, shell=True, check=True)
                    logging.info(f"✅ 2-loop Sequential Write completed for {device}")
                else:
                    logging.info("⏭️ skip_seq_two_loop=true: 略過 2-loop Sequential Write")

                # 步驟 4: 執行 Random Prefill (進入 steady state)
                logging.info(f"🎲 Executing Random Prefill (進入 steady state) for {test_name}...")

                def _run_single_random_prefill(item_config, index_suffix: str = ""):
                    if not item_config:
                        return
                    # 相容 runtime 或 mode/value 寫法
                    runtime_seconds = item_config.get("runtime")
                    if runtime_seconds is None and item_config.get("mode") == "runtime" and "value" in item_config:
                        runtime_seconds = item_config.get("value")

                    cmd = (
                        f"fio --name=Random_Prefill{index_suffix} --filename=/dev/{device} --ioengine={precondition_ioengine} --direct=1 "
                        f"--bs={item_config['bs']} --rw={item_config['rw']} "
                        f"--iodepth={item_config['iodepth']} --numjobs={item_config['numjobs']} "
                        f"--randrepeat=0 --norandommap --group_reporting --buffered=0 --stonewall "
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

                    # 日誌
                    if log_bandwidth:
                        random_log_path = os.path.join(result_folder, f"{device}_{test_name}_random_prefill{index_suffix}_log")
                        cmd += (
                            f" --write_bw_log={random_log_path} "
                            f"--write_iops_log={random_log_path} "
                            f"--write_lat_log={random_log_path} "
                            f"--log_avg_msec=1000 "
                        )

                    # 使用與正式 FIO 測試相同的執行方式
                    result = subprocess.run(cmd, shell=True, text=True, capture_output=True)
                    
                    # 檢查執行結果
                    if result.returncode != 0:
                        logging.error(f"❌ Random Prefill failed: {result.stderr}")
                        if result.stdout:
                            logging.error(f"FIO 輸出: {result.stdout}")
                        raise subprocess.CalledProcessError(result.returncode, cmd, result.stdout, result.stderr)
                    
                    # 記錄成功執行
                    logging.info(f"✅ Random Prefill command executed successfully")
                    if result.stdout:
                        logging.debug(f"FIO 輸出: {result.stdout}")
                    if result.stderr:
                        logging.debug(f"FIO 錯誤輸出: {result.stderr}")

                # 取得配置：優先 test case 指定的 random_prefill_key，其次 precondition.random_prefill（可為單一或陣列）
                precond_section = test_config.get("precondition", {})
                random_prefill_key = test_case_info.get("random_prefill_key")

                selected_random_prefill = None
                if random_prefill_key:
                    selected_random_prefill = precond_section.get(random_prefill_key)
                    if selected_random_prefill is None:
                        logging.warning(f"⚠️ random_prefill_key='{random_prefill_key}' not found under precondition. Skipping random prefill.")
                else:
                    selected_random_prefill = precond_section.get("random_prefill")

                if isinstance(selected_random_prefill, list):
                    for idx, item in enumerate(selected_random_prefill, start=1):
                        _run_single_random_prefill(item, index_suffix=f"_{idx}")
                    logging.info(f"✅ Random Prefill (list) completed for {device}")
                elif isinstance(selected_random_prefill, dict):
                    _run_single_random_prefill(selected_random_prefill)
                    logging.info(f"✅ Random Prefill completed for {device}")
                elif selected_random_prefill is None:
                    logging.warning(f"⚠️ No random prefill configuration found for {test_name}.")

                # 若只需 prefill，不跑正式測試
                if prefill_only:
                    logging.info("✅ prefill_only=true: 僅執行 prefill，跳過正式 FIO 測試")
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

        # base_log_path 應該只包含 test_name，FIO 會自動加上 .read_bw / .write_bw 等後綴
        base_log_path = os.path.join(detailed_log_path, test_name)
        
        # 構建基礎 FIO 命令
        fio_command = (
            f"fio --name={test_name} --filename=/dev/{device} --rw={rw} --bs={bs} "
            f"--iodepth={iodepth} --numjobs={numjobs} --ioengine={ioengine} --runtime={runtime} "
            f"--direct=1 --thread=1 --buffered=0 --allow_mounted_write=0 --group_reporting --norandommap --log_hist_msec=1000 "
            f"--random_generator=tausworthe64 --size=100% --stonewall"
        )
        
        # 為 io_uring 引擎添加優化參數
        if ioengine == "io_uring":
            io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
            fio_command += f" {io_uring_opts}"
            logging.info(f"🔧 為 io_uring 引擎添加優化參數: {io_uring_opts}")
        

            
        if qos_mode:
            fio_json_file = os.path.join(result_folder, f"fio_{test_name}_{device}.json")
            fio_command += f" --latency_percentile=1 --output-format=json --output={fio_json_file}"
            fio_command += " --write_lat_log=1 --log_avg_msec=60000"
            fio_command += " --percentile_list=1.0:25.0:50.0:75.0:90.0:95.0:99.0:99.9:99.99:99.999:99.9999"

        # 只有在 log_bandwidth 為 True 時才加入 log 相關參數
        if log_bandwidth:
            # 根據讀寫類型決定使用 read 或 write log
            # 注意：FIO 3.x 以下版本不支援 --read_bw_log 等參數
            # 為了相容性，統一使用 write_bw_log（FIO 會自動處理 read 操作）
            if rw in ["read", "randread"]:
                # 讀取測試：使用 write log（相容舊版 FIO）
                logging.info(f"📊 讀取測試（{rw}）：使用 write_bw_log（相容性模式）")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                    f"--write_iops_log={base_log_path} "
                    f"--write_lat_log={base_log_path} "
                    f"--log_avg_msec=1000"
                )
            elif rw in ["write", "randwrite"]:
                # 寫入測試：使用 write log
                logging.info(f"📊 寫入測試（{rw}）：使用 write_bw_log")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                    f"--write_iops_log={base_log_path} "
                    f"--write_lat_log={base_log_path} "
                    f"--log_avg_msec=1000"
                )
            elif rw == "randrw":
                # 混合測試：只使用 write log（相容舊版 FIO）
                logging.info(f"📊 混合測試（{rw}）：使用 write_bw_log（相容性模式）")
                fio_command += (
                    f" --write_bw_log={base_log_path} "
                    f"--write_iops_log={base_log_path} "
                    f"--write_lat_log={base_log_path} "
                    f"--log_avg_msec=1000"
                )

        if rw == "randrw" and rwmixread is not None:
            fio_command += f" --rwmixread={rwmixread}"

        # Consistency 測試加上指定參數
        if test_type and test_type.lower() == "consistency":
            fio_command += (
                f" --output-format=json --write_iops_log={test_name}_{device}_iops --log_avg_msec=60000"
            )

        # 記錄完整的 FIO 命令和參數
        logging.info("=" * 80)
        logging.info("🚀 準備執行 FIO 測試")
        logging.info("=" * 80)
        logging.info(f"📋 測試名稱: {test_name}")
        logging.info(f"💾 測試設備: /dev/{device}")
        logging.info(f"🔄 讀寫模式: {rw}")
        logging.info(f"📏 Block Size: {bs}")
        logging.info(f"📊 IO Depth: {iodepth}")
        logging.info(f"👥 並發作業數: {numjobs}")
        logging.info(f"⚙️ I/O 引擎: {ioengine}")
        logging.info(f"⏱️ 運行時間: {runtime} 秒")
        if rw == "randrw" and rwmixread is not None:
            logging.info(f"📈 讀寫比例: {rwmixread}% 讀取")
        logging.info("=" * 80)
        logging.info("🔧 完整 FIO 命令:")
        logging.info(f"   {fio_command}")
        logging.info("=" * 80)
        
        print(f"[DEBUG] FIO command: {fio_command}")
        logging.info(f"[DEBUG] FIO command: {fio_command}")
        
        # 如果啟用 NUMA 綁定，則包裝 numactl 命令
        if numa_node is not None:
            final_command = f"numactl --cpunodebind={numa_node} --membind={numa_node} {fio_command}"
            logging.info(f"🔧 使用 NUMA 綁定執行 FIO 測試:")
            logging.info(f"   📱 設備: {device}")
            logging.info(f"   📍 NUMA NODE: {numa_node}")
            logging.info(f"   🔧 完整命令: {final_command}")
            logging.info(f"   💡 這將確保 FIO 在指定的 NUMA NODE 上執行，優化效能")
            
            print(f"🔧 使用 NUMA 綁定執行 FIO 測試:")
            print(f"   📱 設備: {device}")
            print(f"   📍 NUMA NODE: {numa_node}")
            print(f"   🔧 完整命令: {final_command}")
        else:
            final_command = fio_command
            logging.info(f"🔧 不使用 NUMA 綁定，直接執行 FIO 命令:")
            logging.info(f"   📱 設備: {device}")
            logging.info(f"   🔧 完整命令: {final_command}")
            logging.info(f"   💡 使用系統預設的 CPU 和記憶體分配")
            
            print(f"🔧 不使用 NUMA 綁定，直接執行 FIO 命令:")
            print(f"   📱 設備: {device}")
            print(f"   🔧 完整命令: {final_command}")
        
        # 執行命令，支援 I/O 引擎 fallback
        logging.info(f"🚀 開始執行 FIO 測試...")
        print(f"🚀 開始執行 FIO 測試: {test_name}")
        print(f"📋 完整命令: {final_command}")
        print("=" * 80)
        
        # 使用實時輸出，讓用戶能看到 FIO 執行過程
        # 同時捕獲輸出以便解析結果
        result = subprocess.run(final_command, shell=True, text=True, capture_output=True)
        
        # 實時顯示 FIO 輸出
        if result.stdout:
            print("FIO 輸出:")
            print(result.stdout)
        if result.stderr:
            print("FIO 錯誤輸出:")
            print(result.stderr)
        
        # 檢查是否需要 fallback
        current_ioengine = ioengine
        fallback_engines = io_engine_fallback.get(ioengine, [])
        
        logging.info(f"🔍 Fallback 檢查: 返回碼={result.returncode}, 可用 fallback 引擎={fallback_engines}")
        
        while result.returncode != 0 and fallback_engines:
            # 檢查錯誤是否與 I/O 引擎相關
            error_output = (result.stderr + result.stdout).lower()
            logging.info(f"🔍 檢查錯誤輸出: {error_output[:200]}...")
            
            engine_keywords = ['engine', 'ioengine', 'not loadable', 'operation not permitted', 'io_queue_init']
            matched_keywords = [kw for kw in engine_keywords if kw in error_output]
            logging.info(f"🔍 匹配的關鍵字: {matched_keywords}")
            
            if matched_keywords:
                next_engine = fallback_engines.pop(0)
                logging.warning(f"⚠️ I/O 引擎 {current_ioengine} 失敗，嘗試 fallback 到 {next_engine}")
                
                # 重新構建 FIO 命令
                fio_command = fio_command.replace(f"--ioengine={current_ioengine}", f"--ioengine={next_engine}")
                
                # 如果 fallback 到 io_uring，添加優化參數
                if next_engine == "io_uring" and "--sqthread_poll=0" not in fio_command:
                    io_uring_opts = "--sqthread_poll=0 --hipri=0 --registerfiles=0"
                    fio_command += f" {io_uring_opts}"
                    logging.info(f"🔧 Fallback 到 io_uring 引擎，添加優化參數: {io_uring_opts}")
                
                if numa_node is not None:
                    final_command = f"numactl --cpunodebind={numa_node} --membind={numa_node} {fio_command}"
                else:
                    final_command = fio_command
                
                logging.info(f"🔄 使用 fallback I/O 引擎 {next_engine} 重新執行...")
                print(f"🔄 使用 fallback I/O 引擎 {next_engine} 重新執行...")
                print(f"📋 完整命令: {final_command}")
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
                break

        # 記錄 FIO 執行結果
        print("=" * 80)
        print("📊 FIO 測試執行結果")
        print("=" * 80)
        print(f"🔢 返回碼: {result.returncode}")
        print(f"⚙️ 最終使用的 I/O 引擎: {current_ioengine}")
        if current_ioengine != ioengine:
            print(f"🔄 原始 I/O 引擎: {ioengine} → 最終 I/O 引擎: {current_ioengine}")
        
        if result.returncode == 0:
            print("✅ FIO 測試執行成功")
            logging.info("✅ FIO 測試執行成功")
        else:
            print("❌ FIO 測試執行失敗")
            logging.error("❌ FIO 測試執行失敗")
        
        print("=" * 80)
        
        # 同時記錄到日誌
        logging.info("=" * 80)
        logging.info("📊 FIO 測試執行結果")
        logging.info("=" * 80)
        logging.info(f"🔢 返回碼: {result.returncode}")
        logging.info(f"⚙️ 最終使用的 I/O 引擎: {current_ioengine}")
        if current_ioengine != ioengine:
            logging.info(f"🔄 原始 I/O 引擎: {ioengine} → 最終 I/O 引擎: {current_ioengine}")
        
        if result.returncode == 0:
            logging.info("✅ FIO 測試執行成功")
        else:
            logging.error("❌ FIO 測試執行失敗")
        logging.info("=" * 80)
        
        print(f"[DEBUG] FIO return code: {result.returncode}")
        logging.info(f"[DEBUG] FIO return code: {result.returncode}")

        if result.returncode == 0:
            logging.info(f"✅ FIO test {test_name} completed successfully on {device}")
            print(f"[DEBUG] FIO test {test_name} completed successfully")
            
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
                logging.warning(f"⚠️ 無法解析 FIO 輸出: {e}")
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
            logging.error(f"❌ FIO test {test_name} failed on {device}")
            print(f"[DEBUG] FIO test {test_name} failed on {device}")
            return None

    except subprocess.CalledProcessError as e:
        logging.error(f"❌ Error during {test_name} on {device}: {e}")
        print(f"[DEBUG] Exception in run_fio_test: {e}")
        return None


def run_device_tests(device, tests, result_folder, runtime, market_name, form_factor, test_config, task_set=None, log_bandwidth=True, qos_mode=False, test_type=None, enable_numa_binding=False):
    try:
        if not isinstance(tests, list):
            raise ValueError(f"Invalid tests format: {tests}")

        logging.info(f"\n🔧 Begin FIO test for device: {device}")
        logging.info(f"📝 Executing test sequence for {device}:")
        for i, test in enumerate(tests):
            logging.info(f"  {i+1:02d}. {test.get('name', 'Unnamed')} | RW: {test.get('rw')} | BS: {test.get('bs')}")
        
        # 檢測設備的 NUMA NODE 並收集資訊
        numa_node = None
        numa_info = None
        
        if enable_numa_binding:
            logging.info(f"🔍 開始檢測設備 {device} 的 NUMA 拓撲...")
            
            # 收集 NUMA 資訊
            from utils.file_utils import collect_numa_info
            numa_info = collect_numa_info(device, enable_numa_binding)
            numa_node = numa_info['node']
            
            # 輸出詳細的綁定資訊
            logging.info(f"🎯 NUMA 綁定總結:")
            logging.info(f"   📱 設備: {device}")
            logging.info(f"   📍 綁定到 NUMA NODE: {numa_node}")
            logging.info(f"   🔧 將使用命令: numactl --cpunodebind={numa_node} --membind={numa_node}")
            logging.info(f"   💡 這將確保 FIO 測試在指定的 NUMA NODE 上執行")
            
            # 輸出到控制台
            print(f"🔍 設備 {device} 檢測到 NUMA NODE: {numa_node}")
            print(f"🔧 將使用 NUMA 綁定: numactl --cpunodebind={numa_node} --membind={numa_node}")
            
            # 創建設備專用的 NUMA 日誌
            from utils.file_utils import create_device_numa_log
            create_device_numa_log(result_folder, device, numa_info)
            
        else:
            logging.info(f"⏭️ 已禁用 NUMA 綁定，使用系統預設設定")
            print(f"⏭️ 已禁用 NUMA 綁定，FIO 將使用系統預設的 CPU 和記憶體分配")
            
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
            logging.info(f"🔍 Running test {i+1}/{len(tests)}: {test.get('name')} on {device}")
            print(f"[DEBUG] Running test {i+1}/{len(tests)}: {test.get('name')} on {device}")
            print(f"[DEBUG] Test details: {test}")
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
                numa_node=numa_node
            )
            print(f"[DEBUG] Single test result: {result}")
            if result:
                test_results.append(result)
                logging.info(f"✅ Test {test.get('name')} completed for {device}")
                print(f"✅ Test {test.get('name')} completed for {device}")
                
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
                            logging.error(f"❌ QoS 測試結果寫入失敗: {test.get('name')}")
                            print(f"⚠️ QoS CSV 寫入失敗，嘗試使用回退方法...")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_qos_to_csv_fallback
                                fallback_result = write_qos_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"✅ QoS 回退方法成功寫入: {test.get('name')}")
                                    print(f"✅ QoS 使用回退方法成功寫入: {test.get('name')}")
                                else:
                                    logging.error(f"❌ QoS 回退方法也失敗: {test.get('name')}")
                                    print(f"❌ QoS 回退方法也失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"❌ QoS 回退方法異常: {fallback_e}")
                                print(f"❌ QoS 回退方法異常: {fallback_e}")
                        else:
                            logging.info(f"✅ QoS CSV 寫入成功: {test.get('name')}")
                    except Exception as e:
                        logging.error(f"❌ QoS 測試結果寫入異常: {e}")
                        print(f"❌ QoS CSV 寫入異常: {e}")
                        # 嘗試使用回退方法
                        try:
                            from utils.file_utils import write_qos_to_csv_fallback
                            fallback_result = write_qos_to_csv_fallback(csv_filename, csv_row)
                            if fallback_result:
                                logging.info(f"✅ QoS 異常後回退方法成功: {test.get('name')}")
                                print(f"✅ QoS 異常後回退方法成功: {test.get('name')}")
                            else:
                                logging.error(f"❌ QoS 異常後回退方法失敗: {test.get('name')}")
                                print(f"❌ QoS 異常後回退方法失敗: {test.get('name')}")
                        except Exception as fallback_e:
                            logging.error(f"❌ QoS 異常後回退方法也異常: {fallback_e}")
                            print(f"❌ QoS 異常後回退方法也異常: {fallback_e}")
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
                                logging.error(f"❌ prefill 測試結果寫入失敗: {test.get('name')}")
                                print(f"⚠️ prefill CSV 寫入失敗，嘗試使用回退方法...")
                                # 嘗試使用回退方法
                                try:
                                    from utils.file_utils import write_to_csv_fallback
                                    fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                    if fallback_result:
                                        logging.info(f"✅ prefill 回退方法成功寫入: {test.get('name')}")
                                        print(f"✅ prefill 使用回退方法成功寫入: {test.get('name')}")
                                    else:
                                        logging.error(f"❌ prefill 回退方法也失敗: {test.get('name')}")
                                        print(f"❌ prefill 回退方法也失敗: {test.get('name')}")
                                except Exception as fallback_e:
                                    logging.error(f"❌ prefill 回退方法異常: {fallback_e}")
                                    print(f"❌ prefill 回退方法異常: {fallback_e}")
                            else:
                                logging.info(f"✅ prefill CSV 寫入成功: {test.get('name')}")
                        except Exception as e:
                            logging.error(f"❌ prefill 測試結果寫入異常: {e}")
                            print(f"❌ prefill CSV 寫入異常: {e}")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_to_csv_fallback
                                fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"✅ prefill 異常後回退方法成功: {test.get('name')}")
                                    print(f"✅ prefill 異常後回退方法成功: {test.get('name')}")
                                else:
                                    logging.error(f"❌ prefill 異常後回退方法失敗: {test.get('name')}")
                                    print(f"❌ prefill 異常後回退方法失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"❌ prefill 異常後回退方法也異常: {fallback_e}")
                                print(f"❌ prefill 異常後回退方法也異常: {fallback_e}")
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
                                logging.error(f"❌ 正常測試結果寫入失敗: {test.get('name')}")
                                print(f"⚠️ CSV 寫入失敗，嘗試使用回退方法...")
                                # 嘗試使用回退方法
                                try:
                                    from utils.file_utils import write_to_csv_fallback
                                    fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                    if fallback_result:
                                        logging.info(f"✅ 回退方法成功寫入: {test.get('name')}")
                                        print(f"✅ 使用回退方法成功寫入: {test.get('name')}")
                                    else:
                                        logging.error(f"❌ 回退方法也失敗: {test.get('name')}")
                                        print(f"❌ 回退方法也失敗: {test.get('name')}")
                                except Exception as fallback_e:
                                    logging.error(f"❌ 回退方法異常: {fallback_e}")
                                    print(f"❌ 回退方法異常: {fallback_e}")
                            else:
                                logging.info(f"✅ CSV 寫入成功: {test.get('name')}")
                        except Exception as e:
                            logging.error(f"❌ 正常測試結果寫入異常: {e}")
                            print(f"❌ CSV 寫入異常: {e}")
                            # 嘗試使用回退方法
                            try:
                                from utils.file_utils import write_to_csv_fallback
                                fallback_result = write_to_csv_fallback(csv_filename, csv_row)
                                if fallback_result:
                                    logging.info(f"✅ 異常後回退方法成功: {test.get('name')}")
                                    print(f"✅ 異常後回退方法成功: {test.get('name')}")
                                else:
                                    logging.error(f"❌ 異常後回退方法失敗: {test.get('name')}")
                                    print(f"❌ 異常後回退方法失敗: {test.get('name')}")
                            except Exception as fallback_e:
                                logging.error(f"❌ 異常後回退方法也異常: {fallback_e}")
                                print(f"❌ 異常後回退方法也異常: {fallback_e}")
                
                print(f"📊 已將 {test.get('name')} 測試結果寫入 CSV: {csv_filename}")
            else:
                logging.error(f"❌ Test {test.get('name')} failed for {device}")
                print(f"❌ Test {test.get('name')} failed for {device}")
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
        logging.error(f"❌ Error during tests for device {device}: {e}")
        print(f"[DEBUG] Exception in run_device_tests: {e}")
        raise 