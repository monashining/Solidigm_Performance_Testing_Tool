#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import time
import subprocess
import importlib
from datetime import datetime
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import traceback
import re
import csv

# 檢查並導入 pandas
try:
    import pandas as pd
except ImportError:
    print("=" * 80)
    print("錯誤：找不到 pandas 套件")
    print("=" * 80)
    print("請安裝 pandas 套件：")
    print("")
    print("在 Red Hat/CentOS/Rocky Linux 系統上：")
    print("  sudo dnf install -y python3-pip")
    print("  sudo python3 -m pip install --break-system-packages pandas")
    print("  或執行完整的安裝腳本：")
    print("  sudo ./setup/setup.sh")
    print("")
    print("在其他系統上：")
    print("  pip3 install pandas")
    print("  或執行：")
    print("  pip3 install -r setup/requirements.txt")
    print("=" * 80)
    sys.exit(1)

# 設置 UTF-8 編碼環境變量（Windows 系統需要）
if sys.platform == 'win32':
    import io
    # 設置標準輸出和錯誤輸出為 UTF-8
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
    # 設置環境變量
    os.environ['PYTHONIOENCODING'] = 'utf-8'

# Add project root directory to Python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Set project root directory
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Set device to product family mapping
product_families = {
    "1": {"display": "D3 Product Family", "file": "D3_Bandwith_test_cases.json"},
    "2": {"display": "D5 Product Family", "file": "D5_Bandwith_test_cases.json"},
    "3": {"display": "D7 Product Family", "file": "D7_Bandwith_test_cases.json"}
}

from devices.device_utils import list_all_devices, select_storage_devices, run_security_erase, get_taskset_commands
from devices.pcie_utils import get_pcie_bdf, setpci_for_devices, set_interrupt_Coalescing, set_mrrs, set_io_polling, enable_mpstat_monitoring, enable_iostat_monitoring, set_irq_disable
from devices.pcie_utils import save_before_lspci_output, save_after_lspci_output
from utils.cpu_power import set_cpupower_performance
from utils.logging_utils import setup_logging
from utils.file_utils import find_latest_result_folder, write_to_csv, sanitize_folder_name
from utils.bmc_config_selector import select_bmc_config_and_server
from utils.system_info import SystemInfo

def select_product_family():
    """
    Let user select Product Family and return test case JSON configuration.
    """
    test_config = None
    selected_file = None

    while True:
        print("\nSelect a Product Family:")
        for index, info in product_families.items():
            print(f"{index}. {info['display']}")

        choice = input("Enter the index of the Product Family: ").strip()

        if choice in product_families:
            selected_file = os.path.join(PROJECT_ROOT, "test_cases", product_families[choice]["file"])
            print(f"Checking file: {selected_file}")

            if os.path.exists(selected_file):
                try:
                    with open(selected_file, "r") as f:
                        test_config = json.load(f)
                    print(f"[OK] Loaded test config from {selected_file}")
                    break
                except Exception as e:
                    print(f"[ERROR] Error loading {selected_file}: {e}")
                    return None, None
            else:
                print(f"[ERROR] File not found: {selected_file}")
                return None, None
        else:
            print("[ERROR] Invalid choice. Please select again.")

    if not test_config:  
        print("[ERROR] Failed to load test configuration.")
        return None, None

    # Select SSD model
    print("\nSelect test case:")
    ssd_models = [model for model in test_config.keys() if not model.startswith("_")]

    if not ssd_models:
        print("[ERROR] No valid SSD models found in the test configuration.")
        return None, None

    for idx, model in enumerate(ssd_models, 1):
        print(f"[{idx}] {model}")

    try:
        model_choice = int(input("Enter model index: ").strip()) - 1
        if model_choice < 0 or model_choice >= len(ssd_models):
            raise ValueError("[ERROR] Invalid selection")

        selected_model = ssd_models[model_choice]
        print(f"[OK] Selected SSD model: {selected_model}")

        # Ensure test_config[selected_model] is a dictionary
        model_config = test_config.get(selected_model, None)
        if not isinstance(model_config, dict):
            print(f"[ERROR] Invalid test format for {selected_model}. Expected a dictionary, got {type(model_config)}")
            return None, None

    except ValueError as e:
        print(f"[ERROR] {e}")
        return None, None

    return model_config, selected_model

def run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, skip_provisioning=False, auto_continue=False, log_bandwidth=True, runtime=None, execution_time=None, enable_numa_binding=None):
    """Execute tests with all provisioning steps"""
    print(f"\n{'='*60}")
    print(f"Starting {test_type} test")
    print(f"{'='*60}")
    
    # 1. Create result folders
    base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # Get project root dynamically
    results_root = os.path.join(base_path, "results")
    os.makedirs(results_root, exist_ok=True)
    
    # If this is the first test or not a continuous test, create a new main folder
    if not skip_provisioning:
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        main_folder = sanitize_folder_name(f"{selected_model}_CompleteTest_{now_str}")
        main_folder_path = os.path.join(results_root, main_folder)
        
        # Automatically create new folder (no longer ask during continuous tests)
        os.makedirs(main_folder_path, exist_ok=True)
        print(f"Created new main folder: {main_folder_path}")
        # Save main folder path for subsequent tests
        run_with_provisioning.main_folder_path = main_folder_path
    else:
        # For continuous tests, use the previously created main folder
        main_folder_path = getattr(run_with_provisioning, 'main_folder_path', None)
        if not main_folder_path:
            print("[ERROR] No available main folder, please run full provisioning first")
            return False
        print(f"Using existing main folder: {main_folder_path}")
    
    # Create subfolder for current test
    test_folder = sanitize_folder_name(f"{test_type}_TestResults")
    result_folder = os.path.join(main_folder_path, test_folder)
    os.makedirs(result_folder, exist_ok=True)
    print(f"Test results will be saved in: {result_folder}")

    # Setup logging (create debug.log under result_folder for each test)
    log_path = os.path.join(result_folder, "debug.log")
    
    # Python 3.6 compatibility: clear existing configuration
    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)
    
    # 創建 FileHandler 並指定 UTF-8 編碼
    file_handler = logging.FileHandler(log_path, encoding='utf-8')
    
    # 創建 StreamHandler（由於已在腳本開頭設置 sys.stdout 為 UTF-8，這裡直接使用即可）
    stream_handler = logging.StreamHandler()
    
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s %(levelname)s: %(message)s',
        handlers=[file_handler, stream_handler]
    )
    logging.info(f"Logging configured, log_path={log_path}")
    
    # Execute full provisioning flow if not skipping
    if not skip_provisioning:
        # 2. Ask user if system information should be collected
        system_info_input = input("Collect system information? (y/n): ").strip().lower()
        if system_info_input == "y":
            try:
                print("Collecting system information...")
                system_info = SystemInfo()
                if system_info.select_bmc_server():
                    # 所有情況都自動使用詳細系統資訊
                    is_local_platform = (system_info.selected_bmc is None)
                    
                    if is_local_platform:
                        print("自動獲取詳細系統資訊（本地測試平台模式）...")
                    else:
                        print("自動獲取詳細系統資訊（BMC 伺服器模式）...")
                    
                    info = system_info.get_detailed_system_info()
                    info_type = "Detailed"
                    
                    if info:
                        # Get detailed SSD information
                        try:
                            print("Collecting detailed SSD information...")
                            
                            # Get selected SSD device list
                            selected_devices = getattr(run_with_provisioning, 'selected_devices', None)
                            if selected_devices:
                                # Collect only selected SSD information
                                print(f"Collecting selected SSD information: {selected_devices}")
                                ssd_info = system_info.get_detailed_ssd_info(selected_devices)
                            else:
                                # If no devices selected yet, collect all SSD information
                                print("[WARNING] Test devices not selected yet, collecting all SSD information")
                                ssd_info = system_info.get_detailed_ssd_info()
                            
                            if ssd_info and ssd_info.get('ssd_devices') != 'N/A':
                                # Merge SSD information into system info
                                info.update(ssd_info)
                                print("[OK] Detailed SSD information collected and merged")
                                
                                # Display SSD information summary
                                ssd_devices = ssd_info.get('ssd_devices', {})
                                for device_name, device_info in ssd_devices.items():
                                    if isinstance(device_info, dict):
                                        print(f"   {device_name}:")
                                        print(f"      BDF: {device_info.get('bdf', 'N/A')}")
                                        print(f"      Model: {device_info.get('model', 'N/A')}")
                                        print(f"      Serial: {device_info.get('serial', 'N/A')}")
                                        print(f"      Firmware: {device_info.get('firmware', 'N/A')}")
                                        print(f"      Capacity: {device_info.get('capacity', 'N/A')}")
                            else:
                                print("[WARNING] Unable to collect detailed SSD information")
                        except Exception as e:
                            print(f"[WARNING] Error occurred while collecting SSD information: {e}")
                        
                        print(f"\n" + "="*50)
                        print(f"{info_type} System Information")
                        print("="*50)
                        print(f"Local system model: {info.get('local_model', 'N/A')}")
                        print(f"BMC system model: {info.get('bmc_model', 'N/A')}")
                        print(f"Redfish version: {info.get('redfish_version', 'N/A')}")
                        print(f"BIOS version: {info.get('bios_version', 'N/A')}")
                        print(f"CPU model: {info.get('cpu_model', 'N/A')}")
                        print(f"CPU cores: {info.get('cpu_cores', 'N/A')}")
                        print(f"Memory size: {info.get('memory_size', 'N/A')}")
                        print(f"OS version: {info.get('os_version', 'N/A')}")
                        print(f"Kernel version: {info.get('kernel_version', 'N/A')}")
                        print(f"FIO version: {info.get('fio_version', 'N/A')}")
                        print(f"[OK] {info_type} system information collected")
                        
                        # Save system information to main folder
                        system_info_file = os.path.join(main_folder_path, "system_info.txt")
                        with open(system_info_file, "w", encoding="utf-8") as f:
                            f.write(f"Test time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                            f.write(f"Product model: {selected_model}\n")
                            f.write(f"Test type: {test_type}\n")
                            f.write(f"Local system model: {info.get('local_model', 'N/A')}\n")
                            f.write(f"BMC system model: {info.get('bmc_model', 'N/A')}\n")
                            f.write(f"Redfish version: {info.get('redfish_version', 'N/A')}\n")
                            f.write(f"BIOS version: {info.get('bios_version', 'N/A')}\n")
                            f.write(f"CPU model: {info.get('cpu_model', 'N/A')}\n")
                            f.write(f"CPU cores: {info.get('cpu_cores', 'N/A')}\n")
                            f.write(f"Memory size: {info.get('memory_size', 'N/A')}\n")
                            f.write(f"OS version: {info.get('os_version', 'N/A')}\n")
                            f.write(f"Kernel version: {info.get('kernel_version', 'N/A')}\n")
                            f.write(f"FIO version: {info.get('fio_version', 'N/A')}\n")
                            
                            # Add SSD information to text file
                            ssd_devices = info.get('ssd_devices', {})
                            if ssd_devices and ssd_devices != 'N/A':
                                f.write(f"\n=== SSD Information ===\n")
                                for device_name, device_info in ssd_devices.items():
                                    if isinstance(device_info, dict):
                                        f.write(f"\n{device_name}:\n")
                                        f.write(f"  BDF: {device_info.get('bdf', 'N/A')}\n")
                                        f.write(f"  Model: {device_info.get('model', 'N/A')}\n")
                                        f.write(f"  Serial: {device_info.get('serial', 'N/A')}\n")
                                        f.write(f"  Firmware: {device_info.get('firmware', 'N/A')}\n")
                                        f.write(f"  Capacity: {device_info.get('capacity', 'N/A')}\n")
                        
                        print(f"[OK] System information saved to: {system_info_file}")
                        
                        # Save system information to global variable for subsequent use
                        run_with_provisioning.system_info = info
                    else:
                        print("[ERROR] Unable to collect system information")
                        run_with_provisioning.system_info = None
                else:
                    print("[WARNING] No server selected, skipping system information collection")
                    run_with_provisioning.system_info = None
            except Exception as e:
                print(f"[ERROR] Error occurred while collecting system information: {e}")
                run_with_provisioning.system_info = None
        
        # 3. List available devices and select
        print("\nListing available devices:")
        all_devices = list_all_devices()
        if not all_devices:
            print("[ERROR] No available devices found")
            return False
        
        selected_devices = select_storage_devices(all_devices)
        if not selected_devices:
            print("[ERROR] No devices selected")
            return False
        print(f"DEBUG: selected_devices after selection = {selected_devices}")
        
        # Save selected_devices to global variable for continuous tests
        run_with_provisioning.selected_devices = selected_devices
        
        # (NUMA options moved to after security erase)
    else:
        # If skipping provisioning, use previously selected devices and settings
        print("[SKIP] Skip provisioning, use previously selected devices and settings")
        selected_devices = getattr(run_with_provisioning, 'selected_devices', None)
        device_bdf_map = getattr(run_with_provisioning, 'device_bdf_map', None)
        enable_numa_binding = getattr(run_with_provisioning, 'enable_numa_binding', False)
        print(f"DEBUG: selected_devices before test = {selected_devices}")
        print(f"DEBUG: enable_numa_binding = {enable_numa_binding}")
        if not selected_devices:
            print("[ERROR] No available devices, please run full provisioning first")
            return False
        
        # If no device_bdf_map, need to reacquire
        if not device_bdf_map:
            print("[WARNING] No available device_bdf_map, reacquiring...")
            bdf_config_path = os.path.join(base_path, "provisioning", "bdf_method_config.json")
            device_bdf_map = get_pcie_bdf(selected_devices, config_path=bdf_config_path)
            # Save to global variable
            run_with_provisioning.device_bdf_map = device_bdf_map

    # Execute provisioning steps (execute regardless of skip_provisioning)
    # 5. Execute security erase
    print("\nExecuting security erase...")
    logging.info("Executing security erase...")
    format_performed = run_security_erase(selected_devices)
    # Save format status to global variable for later use in Excel sheet
    run_with_provisioning.format_performed = format_performed
    
    # 5a. Configure CPU Power (cpupower) AFTER security erase
    print("\nConfiguring CPU Power (cpupower)...")
    logging.info("Configuring CPU Power (cpupower)...")
    cpu_power_status = set_cpupower_performance(test_folder_path=main_folder_path)
    # Save CPU power status to global variable for later use
    run_with_provisioning.cpu_power_status = cpu_power_status
    
    # 5a. Ask NUMA binding options (moved after security erase)
    print(f"\nSelected test devices: {selected_devices}")
    print("\nNUMA binding options:")
    print("Note: This feature is for NVMe devices")
    print("[1] Enable NUMA binding (recommended for multi-socket systems)")
    print("[2] Disable NUMA binding (use system default)")
    numa_choice = input("Please select NUMA option (1/2, default:1): ").strip()
    
    enable_numa_binding = True if numa_choice != "2" else False
    if enable_numa_binding:
        print("[OK] NUMA binding enabled")
        # Pre-detect NUMA topology for selected devices
        print("\nPre-detecting NUMA topology for selected devices...")
        for device in selected_devices:
            print(f"   Detecting device: {device}")
            # This is just a preview, actual detection will occur during test
    else:
        print("[SKIP] NUMA binding disabled")
    
    # Save NUMA settings to global variable for continuous tests
    run_with_provisioning.enable_numa_binding = enable_numa_binding
    
    # 5b. Ask IRQ disable options
    print("\nIRQ disable options:")
    print("[1] Disable IRQ")
    print("[2] Keep IRQ enabled (use system default)")
    irq_choice = input("Please select IRQ option (1/2, default:2): ").strip()
    
    disable_irq = True if irq_choice == "1" else False
    if disable_irq:
        print("[OK] IRQ will be disabled")
        logging.info("IRQ disable: Enabled (IRQ will be disabled)")
        # Execute IRQ disable configuration
        print("\nConfiguring IRQ disable...")
        logging.info("Configuring IRQ disable...")
        set_irq_disable(selected_devices, test_folder_path=main_folder_path, disable_irq=True)
    else:
        print("[SKIP] IRQ will remain enabled")
        logging.info("IRQ disable: Disabled (IRQ will remain enabled)")
    
    # Save IRQ settings to global variable for continuous tests
    run_with_provisioning.disable_irq = disable_irq
    
    # 6. Configure interrupt coalescing
    print("\nConfiguring interrupt coalescing...")
    logging.info("Configuring interrupt coalescing...")
    set_interrupt_Coalescing(selected_devices, test_folder_path=main_folder_path)
    
    # 6a. Configure MRRS (Max Read Request Size)
    print("\nConfiguring MRRS (Max Read Request Size)...")
    logging.info("Configuring MRRS (Max Read Request Size)...")
    set_mrrs(selected_devices, test_folder_path=main_folder_path)
    
    # 6b. Configure I/O Polling
    print("\nConfiguring I/O Polling...")
    logging.info("Configuring I/O Polling...")
    set_io_polling(selected_devices, test_folder_path=main_folder_path)

    # 6c. Configure mpstat monitoring
    enable_mpstat = enable_mpstat_monitoring(test_folder_path=main_folder_path)
    mpstat_monitor_all_cpus = getattr(enable_mpstat_monitoring, "monitor_all_cpus", False)
    # Save mpstat status to global variable for later use
    run_with_provisioning.enable_mpstat = enable_mpstat
    run_with_provisioning.mpstat_monitor_all_cpus = mpstat_monitor_all_cpus
    
    # 6d. Configure iostat monitoring
    enable_iostat = enable_iostat_monitoring(test_folder_path=main_folder_path)
    # Save iostat status to global variable for later use
    run_with_provisioning.enable_iostat = enable_iostat

    # 7. Get NVMe PCIe BDF and configure PCIe parameters
    print("\nConfiguring PCIe parameters...")
    logging.info("Configuring PCIe parameters...")
    bdf_config_path = os.path.join(base_path, "provisioning", "bdf_method_config.json")
    device_bdf_map = get_pcie_bdf(selected_devices, config_path=bdf_config_path)
    
    # 8. Save state before lspci
    print("\nSaving PCIe status...")
    logging.info("Saving PCIe status...")
    save_before_lspci_output(selected_devices, f"{main_folder_path}/lspci_outputs")
    
    # 9. Configure PCIe related parameters
    logging.info("Configuring PCIe related parameters...")
    setpci_for_devices(selected_devices)
    
    # Save device_bdf_map to global variable for continuous tests
    run_with_provisioning.device_bdf_map = device_bdf_map

    
    # 10. Execute test
    print(f"\nStarting {test_type} test...")
    logging.info(f"Starting {test_type} test...")
    try:
        # Input FIO test runtime
        if runtime is None:
            runtime_input = input("Enter the runtime for FIO tests (in seconds): ").strip()
            if not runtime_input.isdigit() or int(runtime_input) <= 0:
                print("[ERROR] Invalid runtime. Please enter a positive integer.")
                return False
            runtime = int(runtime_input)
        # Execute test
        from utils.fio_runner import run_device_tests
        
        all_test_results = []
        all_devices_numa_info = {}  # Collect NUMA information for all devices
        
        for device in selected_devices:
            print(f"\nStarting {test_type} test for {selected_model} on {device}")
            logging.info(f"Starting {test_type} test for {selected_model} on {device}")
            try:
                # Get mpstat status from global variable
                enable_mpstat_value = getattr(run_with_provisioning, 'enable_mpstat', False)
                mpstat_monitor_all_value = getattr(run_with_provisioning, 'mpstat_monitor_all_cpus', False)
                
                enable_iostat_value = getattr(run_with_provisioning, 'enable_iostat', False)
                device_results = run_device_tests(
                    device=device,
                    tests=tests,
                    result_folder=result_folder,
                    runtime=runtime,
                    market_name=selected_model,
                    form_factor=form_factor,
                    test_config=test_config,
                    log_bandwidth=log_bandwidth,
                    qos_mode=(test_type.lower() == "qos"),
                    test_type=test_type.lower(),
                    enable_numa_binding=enable_numa_binding,
                    enable_mpstat=enable_mpstat_value,
                    mpstat_monitor_all_cpus=mpstat_monitor_all_value,
                    enable_iostat=enable_iostat_value
                )
                
                if device_results and 'test_results' in device_results:
                    all_test_results.extend(device_results['test_results'])
                
                # 收集 NUMA 資訊
                if device_results and 'numa_info' in device_results:
                    all_devices_numa_info[device] = device_results['numa_info']
                
                print(f"[OK] {device} test completed!")
                logging.info(f"[OK] {device} test completed!")
            except Exception as e:
                print(f"[ERROR] {device} test failed: {e}")
                logging.error(f"[ERROR] {device} test failed: {e}")
        
        # Create NUMA summary for all tested devices
        if all_devices_numa_info:
            from utils.file_utils import create_tested_devices_numa_summary
            create_tested_devices_numa_summary(result_folder, all_devices_numa_info)
            print(f"[OK] NUMA binding summary created for all tested devices")
            logging.info(f"[OK] NUMA binding summary created for all tested devices")
        
        print(f"[OK] {test_type} test completed")
        logging.info(f"[OK] {test_type} test completed")
        
        # CSV results are already automatically written in run_device_tests, no need to duplicate
        if test_type.lower() in ["bandwidth", "consistency", "latency", "qos"] and all_test_results:
            csv_filename = os.path.join(result_folder, f"{selected_model}_{test_type.capitalize()}_summary_results.csv")
            print(f"[OK] {test_type.capitalize()} test completed, CSV result automatically generated at: {csv_filename}")
            logging.info(f"[OK] {test_type.capitalize()} test completed, CSV result automatically generated at: {csv_filename}")
        # Consistency test CSV is already automatically written in run_device_tests
        elif test_type.lower() == "consistency" and all_test_results:
            csv_filename = os.path.join(result_folder, f"{selected_model}_Consistency_summary_results.csv")
            print(f"[OK] Consistency test completed, CSV result automatically generated at: {csv_filename}")
            logging.info(f"[OK] Consistency test completed, CSV result automatically generated at: {csv_filename}")

            # 額外產生 Consistency 詳細統計 CSV
            consistency_detail_csv = os.path.join(result_folder, f"{selected_model}_Consistency_detail.csv")
            with open(consistency_detail_csv, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Device', 'Test Name',
                    'clat_stdev', 'clat_50th', 'clat_99_99th', 'clat_percentile_gap',
                    'iops_stdev', 'bw_stdev', 'utilization'
                ])
                for test_result in all_test_results:
                    device = test_result.get('device')
                    test_name = test_result.get('test_name')
                    fio_txt = os.path.join(result_folder, f"fio_{test_name}_{device}.txt")
                    clat_stdev = clat_50th = clat_99_99th = clat_percentile_gap = ''
                    iops_stdev = bw_stdev = utilization = ''
                    if os.path.exists(fio_txt):
                        with open(fio_txt, 'r') as fin:
                            txt = fin.read()
                            # clat stdev
                            m_clat = re.search(r'clat \(usec\): min=\d+, max=\d+, avg=[\d\.]+, stdev=([\d\.]+)', txt)
                            if m_clat:
                                clat_stdev = m_clat.group(1)
                            # clat percentiles
                            clat_lines = re.findall(r'\|\s*([\d\.]+)th=\[\s*(\d+)\]', txt)
                            clat_map = {k: v for k, v in clat_lines}
                            clat_50th = clat_map.get('50.00', '')
                            clat_99_99th = clat_map.get('99.99', '')
                            if clat_50th and clat_99_99th:
                                try:
                                    clat_percentile_gap = str(float(clat_99_99th) - float(clat_50th))
                                except:
                                    clat_percentile_gap = ''
                            # iops stdev
                            m_iops = re.search(r'iops=\S+, stdev=([\d\.]+)', txt)
                            if m_iops:
                                iops_stdev = m_iops.group(1)
                            # bw stdev
                            m_bw = re.search(r'bw=\S+, stdev=([\d\.]+)', txt)
                            if m_bw:
                                bw_stdev = m_bw.group(1)
                            # utilization
                            m_util = re.search(r'util=([\d\.]+)%', txt)
                            if m_util:
                                utilization = m_util.group(1)
                    writer.writerow([
                        device, test_name,
                        clat_stdev, clat_50th, clat_99_99th, clat_percentile_gap,
                        iops_stdev, bw_stdev, utilization
                    ])
            print(f"[OK] Consistency detailed statistics CSV automatically generated at: {consistency_detail_csv}")
            logging.info(f"[OK] Consistency detailed statistics CSV automatically generated at: {consistency_detail_csv}")
        # Latency test CSV is already automatically written in run_device_tests
        elif test_type.lower() == "latency" and all_test_results:
            csv_filename = os.path.join(result_folder, f"{selected_model}_Latency_summary_results.csv")
            print(f"[OK] Latency test completed, CSV result automatically generated at: {csv_filename}")
            logging.info(f"[OK] Latency test completed, CSV result automatically generated at: {csv_filename}")

            # Generate additional Latency detailed statistics CSV
            latency_detail_csv = os.path.join(result_folder, f"{selected_model}_Latency_detail.csv")
            # Write headers
            with open(latency_detail_csv, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Device', 'Test Name',
                    'slat_min(nsec)', 'slat_max(nsec)', 'slat_avg(nsec)', 'slat_stdev(nsec)',
                    'clat_min(usec)', 'clat_max(usec)', 'clat_avg(usec)', 'clat_stdev(usec)',
                    'lat_min(usec)', 'lat_max(usec)', 'lat_avg(usec)', 'lat_stdev(usec)'
                ])
                for test_result in all_test_results:
                    device = test_result.get('device')
                    test_name = test_result.get('test_name')
                    fio_txt = os.path.join(result_folder, f"fio_{test_name}_{device}.txt")
                    # Default empty values
                    slat_min = slat_max = slat_avg = slat_stdev = ''
                    clat_min = clat_max = clat_avg = clat_stdev = ''
                    lat_min = lat_max = lat_avg = lat_stdev = ''
                    if os.path.exists(fio_txt):
                        with open(fio_txt, 'r') as fin:
                            for line in fin:
                                m_slat = re.search(r'slat \(nsec\): min=(\d+), max=(\d+), avg=([\d\.]+), stdev=([\d\.]+)', line)
                                if m_slat:
                                    slat_min, slat_max, slat_avg, slat_stdev = m_slat.groups()
                                m_clat = re.search(r'clat \(usec\): min=(\d+), max=(\d+), avg=([\d\.]+), stdev=([\d\.]+)', line)
                                if m_clat:
                                    clat_min, clat_max, clat_avg, clat_stdev = m_clat.groups()
                                m_lat = re.search(r'lat \(usec\): min=(\d+), max=(\d+), avg=([\d\.]+), stdev=([\d\.]+)', line)
                                if m_lat:
                                    lat_min, lat_max, lat_avg, lat_stdev = m_lat.groups()
                    writer.writerow([
                        device, test_name,
                        slat_min, slat_max, slat_avg, slat_stdev,
                        clat_min, clat_max, clat_avg, clat_stdev,
                        lat_min, lat_max, lat_avg, lat_stdev
                    ])
            print(f"[OK] Latency detailed statistics CSV automatically generated at: {latency_detail_csv}")
            logging.info(f"[OK] Latency detailed statistics CSV automatically generated at: {latency_detail_csv}")
        # QoS test CSV is already automatically written in run_device_tests
        elif test_type.lower() == "qos" and all_test_results:
            csv_filename = os.path.join(result_folder, f"{selected_model}_QoS_summary_results.csv")
            print(f"[OK] QoS test completed, CSV result automatically generated at: {csv_filename}")
            logging.info(f"[OK] QoS test completed, CSV result automatically generated at: {csv_filename}")

            # Generate additional QoS detailed statistics CSV
            qos_detail_csv = os.path.join(result_folder, f"{selected_model}_QoS_detail.csv")
            with open(qos_detail_csv, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Device', 'Test Name',
                    'clat_1th', 'clat_5th', 'clat_10th', 'clat_20th', 'clat_30th', 'clat_40th', 'clat_50th',
                    'clat_60th', 'clat_70th', 'clat_80th', 'clat_90th', 'clat_95th', 'clat_99th', 'clat_99_5th',
                    'clat_99_9th', 'clat_99_95th', 'clat_99_99th',
                    'IOdepth_1', 'IOdepth_2', 'IOdepth_4', 'IOdepth_8', 'IOdepth_16', 'IOdepth_32', 'IOdepth_64plus',
                    'lat_avg', 'lat_stdev'
                ])
                for test_result in all_test_results:
                    device = test_result.get('device')
                    test_name = test_result.get('test_name')
                    fio_txt = os.path.join(result_folder, f"fio_{test_name}_{device}.txt")
                    # Default empty values
                    clat_percentiles = [''] * 17
                    iodepths = [''] * 7
                    lat_avg = lat_stdev = ''
                    if os.path.exists(fio_txt):
                        with open(fio_txt, 'r') as fin:
                            txt = fin.read()
                            # Parse clat percentiles
                            clat_lines = re.findall(r'\|\s*([\d\.]+)th=\[\s*(\d+)\]', txt)
                            clat_map = {k: v for k, v in clat_lines}
                            clat_percentiles = [
                                clat_map.get('1.00', ''), clat_map.get('5.00', ''), clat_map.get('10.00', ''),
                                clat_map.get('20.00', ''), clat_map.get('30.00', ''), clat_map.get('40.00', ''),
                                clat_map.get('50.00', ''), clat_map.get('60.00', ''), clat_map.get('70.00', ''),
                                clat_map.get('80.00', ''), clat_map.get('90.00', ''), clat_map.get('95.00', ''),
                                clat_map.get('99.00', ''), clat_map.get('99.50', ''), clat_map.get('99.90', ''),
                                clat_map.get('99.95', ''), clat_map.get('99.99', '')
                            ]
                            # Parse IO depths
                            m_iodepth = re.search(r'IO depths\s*:\s*1=([\d\.]+)%,\s*2=([\d\.]+)%,\s*4=([\d\.]+)%,\s*8=([\d\.]+)%,\s*16=([\d\.]+)%,\s*32=([\d\.]+)%,\s*>=64=([\d\.]+)%', txt)
                            if m_iodepth:
                                iodepths = list(m_iodepth.groups())
                            # Parse lat avg/stdev
                            m_lat = re.search(r'lat \(usec\): min=\d+, max=\d+, avg=([\d\.]+), stdev=([\d\.]+)', txt)
                            if m_lat:
                                lat_avg, lat_stdev = m_lat.groups()
                    writer.writerow([
                        device, test_name,
                        *clat_percentiles,
                        *iodepths,
                        lat_avg, lat_stdev
                    ])
            print(f"[OK] QoS detailed statistics CSV automatically generated at: {qos_detail_csv}")
            logging.info(f"[OK] QoS detailed statistics CSV automatically generated at: {qos_detail_csv}")
        
        # 10. Save state after lspci
        if not skip_provisioning and 'device_bdf_map' in locals() and device_bdf_map:
            print("\nSaving post-test PCIe status...")
            logging.info("Saving post-test PCIe status...")
            save_after_lspci_output(device_bdf_map, f"{main_folder_path}/lspci_outputs")
        elif skip_provisioning:
            print("[SKIP] Skip provisioning, do not save post-test PCIe status")
            logging.info("[SKIP] Skip provisioning, do not save post-test PCIe status")
        
        # Save device information for next test
        run_with_provisioning.selected_devices = selected_devices
        if 'device_bdf_map' in locals():
            run_with_provisioning.device_bdf_map = device_bdf_map
        print(f"DEBUG: selected_devices saved = {run_with_provisioning.selected_devices}")
        
        # Check if need to continue executing other tests
        if auto_continue and all_test_results:
            print(f"\n[OK] {test_type} test completed!")
            print("Select next action:")
            print("[1] Continue Consistency test")
            print("[2] Continue Latency test")
            print("[3] Continue QoS test")
            print("[4] Exit program")
            print("[5] Execute all remaining tests sequentially")
            
            continue_choice = input("Please select (1-5): ").strip()
            
            if continue_choice == "1":
                print("Starting Consistency test...")
                return run_with_provisioning("Consistency", test_config, selected_model, tests, form_factor, skip_provisioning=True, log_bandwidth=log_bandwidth)
            elif continue_choice == "2":
                print("Starting Latency test...")
                return run_with_provisioning("Latency", test_config, selected_model, tests, form_factor, skip_provisioning=True, log_bandwidth=log_bandwidth)
            elif continue_choice == "3":
                print("Starting QoS test...")
                return run_with_provisioning("QoS", test_config, selected_model, tests, form_factor, skip_provisioning=True, log_bandwidth=log_bandwidth)
            elif continue_choice == "5":
                print("Starting to execute all remaining tests sequentially...")
                remaining_tests = ["Bandwidth", "Consistency", "Latency", "QoS"]
                remaining_tests.remove(test_type)  # Remove completed test
                
                success_count = 1  # Current test already successful
                for remaining_test in remaining_tests:
                    print(f"\nStarting continuous execution of {remaining_test} test...")
                    if run_with_provisioning(remaining_test, test_config, selected_model, tests, form_factor, skip_provisioning=True, log_bandwidth=log_bandwidth):
                        success_count += 1
                    else:
                        print(f"[ERROR] {remaining_test} test failed")
                
                print(f"\nAll tests completed! Successfully executed {success_count}/4 tests")
                return result_folder
            else:
                print("Program ended")
                return result_folder
        
        return result_folder
        
    except Exception as e:
        print(f"[ERROR] {test_type} test failed: {e}")
        logging.error(f"[ERROR] {test_type} test failed: {e}")
        return False
    except KeyboardInterrupt:
        print(f"[WARNING] {test_type} test interrupted by user")
        logging.warning(f"[WARNING] {test_type} test interrupted by user")
        return False

def main():
    start_time = time.time()  # Record start time
    base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    # Create results folder
    results_root = os.path.join(base_path, "results")
    os.makedirs(results_root, exist_ok=True)

    print("Select test type:")
    print("[1] Bandwidth test")
    print("[2] Consistency test")
    print("[3] Latency test")
    print("[4] QoS test")
    print("[5] Execute all tests sequentially (Bandwidth → Consistency → Latency → QoS)")
    choice = input("Enter option: ").strip()

    # Initialize variables
    test_config = selected_model = tests = form_factor = test_type = None
    
    if choice in ["1", "2", "3", "4", "5"]:
        # Select product model first
        test_config, selected_model = select_product_family()
        if test_config is None or selected_model is None:
            print("[ERROR] Test case selection failed, exiting program.")
            sys.exit(1)
        form_factor = selected_model.split("-")[-1]
        tests = test_config.get("test_cases", [])
        if not isinstance(tests, list):
            logging.error("[ERROR] Test format error!")
            sys.exit(1)
        # Ask log_bandwidth only once
        log_bandwidth_input = input("Record Bandwidth log? (Y/n, default:Y): ").strip().lower()
        log_bandwidth = False if log_bandwidth_input == 'n' else True
        
        # Ask runtime only once
        runtime = None
        if choice == "5":
            runtime_input = input("Enter the runtime for FIO tests (in seconds): ").strip()
            if not runtime_input.isdigit() or int(runtime_input) <= 0:
                print("[ERROR] Invalid runtime. Please enter a positive integer.")
                sys.exit(1)
            runtime = int(runtime_input)

    if choice == "1":
        test_type = "Bandwidth"
        test_start_time = time.time()
        result_folder = run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, log_bandwidth=log_bandwidth, execution_time=None, enable_numa_binding=None)
    elif choice == "2":
        test_type = "Consistency"
        test_start_time = time.time()
        result_folder = run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, log_bandwidth=log_bandwidth, execution_time=None, enable_numa_binding=None)
    elif choice == "3":
        test_type = "Latency"
        test_start_time = time.time()
        result_folder = run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, log_bandwidth=log_bandwidth, execution_time=None, enable_numa_binding=None)
    elif choice == "4":
        test_type = "QoS"
        test_start_time = time.time()
        result_folder = run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, log_bandwidth=log_bandwidth, execution_time=None, enable_numa_binding=None)
    elif choice == "5":
        # Execute all tests sequentially
        test_types = ["Bandwidth", "Consistency", "Latency", "QoS"]
        success_count = 0
        for i, test_type in enumerate(test_types):
            print(f"\n{'='*60}")
            print(f"Starting {test_type} test ({i+1}/{len(test_types)})")
            print(f"{'='*60}")
            skip_provisioning = (i > 0)
            if skip_provisioning:
                print("[SKIP] Using previously selected devices and settings, skipping duplicate provisioning steps")
            
            # Calculate current test execution time
            test_start_time = time.time()
            if run_with_provisioning(test_type, test_config, selected_model, tests, form_factor, skip_provisioning, auto_continue=True, log_bandwidth=log_bandwidth, runtime=runtime, execution_time=None):
                success_count += 1
            else:
                print(f"[ERROR] {test_type} test failed, continuing to next test")
            
            # Calculate and format execution time
            test_end_time = time.time()
            test_elapsed_time = test_end_time - test_start_time
            test_hours = int(test_elapsed_time // 3600)
            test_minutes = int((test_elapsed_time % 3600) // 60)
            test_seconds = test_elapsed_time % 60
            test_execution_time = f"{test_hours:02d}:{test_minutes:02d}:{test_seconds:.2f}"
            
            print(f"[OK] {test_type} test execution time: {test_execution_time}")
        
        print(f"\nTest completion statistics: {success_count}/{len(test_types)} tests successful")
        sys.exit(0)
    else:
        print("[ERROR] Invalid option. Exiting program.")
        sys.exit(1)

    # Calculate single test execution time
    if choice in ["1", "2", "3", "4"]:
        # Check if test executed successfully
        if result_folder is None or result_folder is False:
            print("[ERROR] Test execution failed, unable to create report")
            sys.exit(1)
            
        end_time = time.time()
        elapsed_time = end_time - test_start_time
        hours = int(elapsed_time // 3600)
        minutes = int((elapsed_time % 3600) // 60)
        seconds = elapsed_time % 60
        print(f"\n[OK] Test total execution time: {hours:02d} hours {minutes:02d} minutes {seconds:.2f} seconds")
        
        # Format execution time for CSV
        execution_time = f"{hours:02d}:{minutes:02d}:{seconds:.2f}"
        
        # Create complete Excel report
        logging.info("Starting to create Excel report...")
        try:
            # Goal: no longer generate complete file, only update summary result file
            # Derive summary filename based on test_type (must match fio_runner's writing)
            test_type_key = (test_type or '').lower()
            if test_type_key == 'latency':
                summary_excel_name = f"{selected_model}_Latency_summary_results.xlsx"
            elif test_type_key == 'consistency':
                summary_excel_name = f"{selected_model}_Consistency_summary_results.xlsx"
            elif test_type_key == 'qos':
                summary_excel_name = f"{selected_model}_QoS_summary_results.xlsx"
            else:
                summary_excel_name = f"{selected_model}_Bandwidth_summary_results.xlsx"

            summary_excel_path = os.path.join(result_folder, summary_excel_name)

            # Read and integrate CSV data into Excel
            # Generate correct CSV filename based on test type
            if test_type_key == 'latency':
                csv_filename = f"{selected_model}_Latency_summary_results.csv"
            elif test_type_key == 'consistency':
                csv_filename = f"{selected_model}_Consistency_summary_results.csv"
            elif test_type_key == 'qos':
                csv_filename = f"{selected_model}_QoS_summary_results.csv"
            else:
                csv_filename = f"{selected_model}_Bandwidth_summary_results.csv"
            
            csv_path = os.path.join(result_folder, csv_filename)
            
            print(f"[OK] Looking for CSV file: {csv_path}")
            print(f"[OK] Result folder contents:")
            try:
                for file in os.listdir(result_folder):
                    if file.endswith('.csv') or file.endswith('.xlsx'):
                        print(f"   {file}")
            except Exception as e:
                print(f"[WARNING] Unable to list result folder contents: {e}")

            if os.path.exists(csv_path):
                try:
                    import pandas as pd
                    print(f"[OK] Reading CSV file: {csv_path}")
                    
                    # Read CSV data
                    df = pd.read_csv(csv_path)
                    print(f"[OK] CSV read successful, contains {len(df)} rows of data")
                    print(f"[OK] CSV columns: {list(df.columns)}")
                    
                    # Write data to Excel Performance sheet
                    print(f"[OK] Writing data to Excel: {summary_excel_path}")
                    with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                        df.to_excel(writer, sheet_name='Performance', index=False)
                    
                    print(f"[OK] CSV data integrated into Excel Performance sheet")
                    
                except Exception as e:
                    print(f"[ERROR] Unable to read CSV data: {e}")
                    import traceback
                    traceback.print_exc()
                    # If unable to read CSV, create empty Excel file
                    with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                        pass
            else:
                print(f"[ERROR] CSV file not found: {csv_path}")
                # Try to find other possible CSV files
                test_type_upper = test_type_key.capitalize() if test_type_key else 'Bandwidth'
                csv_files = [f for f in os.listdir(result_folder) if f.endswith('.csv') and test_type_upper in f]
                if csv_files:
                    print(f"[OK] Found other {test_type_upper} CSV files: {csv_files}")
                    # Use first found CSV file
                    alternative_csv = csv_files[0]
                    alternative_path = os.path.join(result_folder, alternative_csv)
                    print(f"[OK] Attempting to use alternative CSV file: {alternative_path}")
                    
                    try:
                        import pandas as pd
                        df = pd.read_csv(alternative_path)
                        print(f"[OK] Alternative CSV read successful, contains {len(df)} rows of data")
                        
                        with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                            df.to_excel(writer, sheet_name='Performance', index=False)
                        
                        print(f"[OK] Alternative CSV data integrated into Excel Performance sheet")
                        
                    except Exception as e:
                        print(f"[ERROR] Alternative CSV also unable to read: {e}")
                        # Create empty Excel file
                        with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                            pass
                else:
                    print(f"[ERROR] No Bandwidth CSV files found")
                    # Create empty Excel file
                    with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                        pass

            # Prepare system and summary information
            system_info = getattr(run_with_provisioning, 'system_info', None)
            test_info = {
                'test_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'product_model': selected_model,
                'test_type': test_type
            }
            summary_data = {
                'start_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'end_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'product_model': selected_model,
                'test_type': test_type,
                'execution_time': execution_time
            }

            # Update summary xlsx (add/overwrite System Info and Summary)       
            from utils.file_utils import update_summary_workbook, create_precondition_settings_sheet
            ok = update_summary_workbook(summary_excel_path, system_info=system_info, test_info=test_info, summary_data=summary_data)                           
            if ok:
                print(f"[OK] Updated {summary_excel_name}: System Info and Summary")                                                                            
            else:
                print(f"[ERROR] Unable to update {summary_excel_name}")
            
            # Create Precondition Settings sheet
            logging.info("Preparing to create Precondition Settings sheet...")
            print("[INFO] Preparing to create Precondition Settings sheet...")
            
            # Ensure main_folder_path is available (use global variable if needed)
            # main_folder_path should be available in function scope, but check both
            current_main_folder = locals().get('main_folder_path') or getattr(run_with_provisioning, 'main_folder_path', None)
            if not current_main_folder:
                # Try to get from the function's closure or global
                logging.warning("main_folder_path not available in local scope, trying to get from global...")
                current_main_folder = getattr(run_with_provisioning, 'main_folder_path', None)
            
            main_folder_path = current_main_folder
            logging.info(f"main_folder_path value: {main_folder_path}")
            print(f"[INFO] main_folder_path: {main_folder_path}")
            
            if main_folder_path and os.path.exists(main_folder_path):
                logging.info(f"main_folder_path is available, starting to collect precondition settings info...")
                
                # Get selected_devices from global variable if not in local scope
                if 'selected_devices' not in locals():
                    selected_devices = getattr(run_with_provisioning, 'selected_devices', [])
                    logging.info(f"Retrieved selected_devices from global: {selected_devices}")
                
                # Collect NUMA info for all devices
                numa_info_dict = {}
                enable_numa_binding_value = getattr(run_with_provisioning, 'enable_numa_binding', False)
                if enable_numa_binding_value:
                    from utils.file_utils import collect_numa_info
                    for device in selected_devices:
                        try:
                            numa_info = collect_numa_info(device, enable_numa_binding_value)
                            if numa_info:
                                numa_info_dict[device] = numa_info
                        except Exception as e:
                            logging.warning(f"Unable to collect NUMA info for device {device}: {e}")
                
                # Get format status from Security Erase execution
                # Check if format was actually performed (from run_security_erase return value)
                format_performed_value = getattr(run_with_provisioning, 'format_performed', None)
                if format_performed_value is None:
                    # Fallback: if skip_provisioning is True, format was likely skipped
                    skip_format_status = skip_provisioning if 'skip_provisioning' in locals() else False
                    format_was_performed = not skip_format_status
                else:
                    format_was_performed = format_performed_value
                    skip_format_status = not format_was_performed
                
                # Get enable_numa_binding from global variable (it was saved earlier)
                # (Already retrieved above, so reuse it)
                
                # Get CPU power status from global variable
                cpu_power_status_value = getattr(run_with_provisioning, 'cpu_power_status', None)
                
                # Get mpstat status from global variable
                enable_mpstat_value = getattr(run_with_provisioning, 'enable_mpstat', False)
                
                # Get IRQ disable status from global variable
                disable_irq_value = getattr(run_with_provisioning, 'disable_irq', False)
                
                # Create precondition settings sheet
                try:
                    ok_settings = create_precondition_settings_sheet(
                        excel_filename=summary_excel_path,
                        test_folder_path=main_folder_path,
                        selected_devices=selected_devices,
                        skip_format=skip_format_status,
                        enable_numa_binding=enable_numa_binding_value,
                        cpu_power_status=cpu_power_status_value,
                        numa_info_dict=numa_info_dict,
                        enable_mpstat=enable_mpstat_value,
                        disable_irq=disable_irq_value
                    )
                except Exception as e:
                    logging.error(f"Error creating Precondition Settings sheet: {e}")
                    import traceback
                    traceback.print_exc()
                    ok_settings = False
            else:
                warning_msg = f"main_folder_path is not available or does not exist, cannot create Precondition Settings sheet. Path: {main_folder_path}, Exists: {os.path.exists(main_folder_path) if main_folder_path else False}"
                logging.warning(warning_msg)
                print(f"[WARNING] {warning_msg}")
                ok_settings = False
            if ok_settings:
                print(f"[OK] Created Precondition Settings sheet in {summary_excel_name}")
            else:
                print(f"[WARNING] Unable to create Precondition Settings sheet")
                enable_numa_binding_value = getattr(run_with_provisioning, 'enable_numa_binding', False)
                logging.warning(f"Unable to create Precondition Settings sheet, possible reasons: main_folder_path={main_folder_path}, skip_provisioning={skip_provisioning if 'skip_provisioning' in locals() else 'N/A'}, enable_numa_binding={enable_numa_binding_value}")

        except Exception as e:
            print(f"[WARNING] Unable to update summary Excel file: {e}")
    else:
        print("[ERROR] Invalid option. Exiting program.")
        sys.exit(1)

    # Calculate overall program execution time
    end_time = time.time()
    total_elapsed_time = end_time - start_time
    total_hours = int(total_elapsed_time // 3600)
    total_minutes = int((total_elapsed_time % 3600) // 60)
    total_seconds = total_elapsed_time % 60
    print(f"[OK] Program total execution time: {total_hours:02d} hours {total_minutes:02d} minutes {total_seconds:.2f} seconds")

if __name__ == "__main__":
    main()
