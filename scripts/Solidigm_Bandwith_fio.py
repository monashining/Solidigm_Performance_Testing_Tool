#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import logging
import subprocess
import csv
import re
import json
import pandas as pd
import matplotlib.pyplot as plt
import datetime

# 設置 UTF-8 編碼環境變量（Windows 系統需要）
if sys.platform == 'win32':
    import io
    # 設置標準輸出和錯誤輸出為 UTF-8
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
    # 設置環境變量
    os.environ['PYTHONIOENCODING'] = 'utf-8'
from utils.file_utils import find_result_file_name, write_to_csv, sanitize_folder_name
from devices.device_utils import select_devices_interactive
from utils.fio_runner import run_device_tests, run_fio_test
from utils.fio_log_utils import load_fio_log, load_and_merge_logs, plot_all_metrics, analyze_all_precondition_logs

# 設定專案根目錄
PROJECT_ROOT = "/root/Solidigm_Performance_Testing_Tool"

# 🔹 設定 Device 對應的 Product Family
product_families = {
    "1": "D3_family_test_cases.json",
    "2": "D5_family_test_cases.json",
    "3": "D7_family_test_cases.json"
}

print("DEBUG: 檔案已載入")

# logging.basicConfig(
#     filename='debug.log',  # 你可以改成你想要的檔名
#     level=logging.DEBUG,
#     format='%(asctime)s %(levelname)s: %(message)s'
# )

# 在主程式進入點，建立 result_folder 後再設定 logging

# 移除 setup_logging function 及相關呼叫


def select_product_family():
    """選擇產品系列並載入對應的測試設定"""
    print("\n📂 Select a Product Family:")
    test_cases_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_cases")
    json_files = [f for f in os.listdir(test_cases_dir) if f.endswith('.json')]
    
    for i, file in enumerate(json_files, 1):
        print(f"{i}. {file}")
    
    while True:
        try:
            choice = int(input("Enter the index of the Product Family: "))
            if 1 <= choice <= len(json_files):
                selected_file = json_files[choice - 1]
                file_path = os.path.join(test_cases_dir, selected_file)
                print(f"🔍 Checking file: {file_path}")
                
                with open(file_path, 'r') as f:
                    test_config = json.load(f)
                print(f"✅ Loaded test config from {file_path}")
                
                # 讓使用者選擇具體的產品型號
                product_models = [key for key in test_config.keys() if not key.startswith('_')]
                if len(product_models) == 1:
                    selected_model = product_models[0]
                    print(f"📌 Auto-selected product model: {selected_model}")
                else:
                    print("\n📂 Select a Product Model:")
                    for i, model in enumerate(product_models, 1):
                        print(f"{i}. {model}")
                    
                    while True:
                        try:
                            model_choice = int(input("Enter the index of the Product Model: "))
                            if 1 <= model_choice <= len(product_models):
                                selected_model = product_models[model_choice - 1]
                                break
                            else:
                                print("❌ Invalid choice. Please try again.")
                        except ValueError:
                            print("❌ Please enter a valid number.")
                
                return test_config, selected_model
            else:
                print("❌ Invalid choice. Please try again.")
        except ValueError:
            print("❌ Please enter a valid number.")
        except Exception as e:
            print(f"❌ Error loading test config: {e}")
            return None, None


# **檢查 NVMe 總寫入量**
import re
import subprocess
import os
import logging

def check_nvme_write(device, result_folder, test_name):
    """
    檢查 NVMe SSD 的 Data Units Written 並記錄到 log 檔案 & 獨立 nvme_write_log.txt
    """
    is_nvme = device.startswith("nvme")  # ✅ 更準確判斷是否為 NVMe

    if not is_nvme:
        logging.info(f"Skipping smart-log for {device} (not NVMe).")
        return

    cmd = f"nvme smart-log /dev/{device} | grep 'Data Units Written'"
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)

    nvme_log_file = os.path.join(result_folder, "nvme_write_log.txt")

    with open(nvme_log_file, "a") as log_file:
        if result.returncode == 0:
            match = re.search(r"Data Units Written\s*:\s*([\d,]+)", result.stdout)
            if match:
                written_units = int(match.group(1).replace(",", ""))
                total_written_gb = written_units * 512 / 1024
                logging.info(f"Preconditioning [{test_name}] - NVMe {device} Total Data Written: {total_written_gb:.2f} GB")
                log_file.write(f"Preconditioning [{test_name}] - NVMe {device} Total Data Written: {total_written_gb:.2f} GB\n")
            else:
                logging.error(f"❌ Failed to extract Data Units Written for {device}. Raw output:\n{result.stdout}")
                log_file.write(f"❌ Failed to extract Data Units Written for {device}. Raw output:\n{result.stdout}\n")
        else:
            logging.error(f"❌ Error running smart-log for {device}")
            log_file.write(f"❌ Error running smart-log for {device}\n")


# FIO 測試  
# 讀取 JSON 測試設定

def run_bandwith_test():
    print("執行 Bandwith 測試主流程")
    # 這裡寫您的 8-Corners 測試邏輯

# 使用範例：
# parent_log_folder = r"你的nvme1n1_precondition_log資料夾路徑"
# analyze_all_precondition_logs(parent_log_folder)

# ===================== 主程式進入點 =====================
if __name__ == "__main__":
    print("DEBUG: main() 執行中")
    # 1. 讓使用者選擇產品系列與型號
    test_config, selected_model = select_product_family()

    # 2. 取得對應的 test_cases
    if test_config and selected_model:
        tests = test_config[selected_model]["test_cases"]
        print("DEBUG: tests =", tests)  # 這行可以幫你 debug

        # 使用新的設備選擇功能
        selected_devices = select_devices_interactive()
        if not selected_devices:
            print("❌ 沒有選擇任何設備，程式結束。")
            exit(1)

        # 自動產生資料夾名稱
        now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        result_folder = sanitize_folder_name(f"{selected_model}_Bandwidth_TestResults_{now_str}")
        
        # 使用專案根目錄，確保路徑正確
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        results_root = os.path.join(project_root, "results")
        os.makedirs(results_root, exist_ok=True)
        result_folder = os.path.join(results_root, result_folder)
        os.makedirs(result_folder, exist_ok=True)  # 確保 log 檔案目錄已建立

        # logging 設定（建立好 result_folder 後馬上設定）
        # 主控程式統一設定 logging
        log_path = os.path.join(result_folder, "debug.log")
        
        # Python 3.6 兼容性：清除現有配置
        for handler in logging.root.handlers[:]:
            logging.root.removeHandler(handler)
        
        # 使用 FileHandler 指定 UTF-8 編碼以避免中文亂碼
        file_handler = logging.FileHandler(log_path, encoding='utf-8')
        
        # 創建 StreamHandler（由於已在腳本開頭設置 sys.stdout 為 UTF-8，這裡直接使用即可）
        stream_handler = logging.StreamHandler()
        
        logging.basicConfig(
            level=logging.DEBUG,
            format='%(asctime)s %(levelname)s: %(message)s',
            handlers=[file_handler, stream_handler]
        )
        logging.info(f"Logging 已設定，log_path={log_path}")


        # summary csv 檔名自動命名（與主程式保持一致）
        csv_filename = f"{selected_model}_fio_summary_results.csv"
        csv_path = os.path.join(result_folder, csv_filename)

        # ====== 新增：自動執行 preconditioning（不影響主流程） ======
        if "precondition" in test_config[selected_model]:
            print("\n🛠️  正在執行 Preconditioning 測試...")
            for device in selected_devices:
                for test in tests:
                    if test.get("precondition", False):
                        print(f"🚧 Start preconditioning for {test['name']}")
                        # Step 1: Fill device (128KB Seq Write)
                        fill_conf = test_config[selected_model]["precondition"].get("write")
                        if fill_conf:
                            run_fio_test(device, fill_conf, result_folder, preconditioning=True)
                        # Step 2: 對應的 random/randrw/randwrite 預處理
                        # 根據 block size 與 rw 組 precondition key（支援 4k/16k/32k/64k/128k ...）
                        rw = test["name"].lower().replace(" ", "_")
                        bs = test_config[selected_model]["precondition"].get("bs", "128k") # 預設 block size
                        if rw in ["randrw", "randwrite", "randread"]:
                            precondition_key = f"{bs}_{rw}"
                        else:
                            precondition_key = rw
                        precondition_settings = test_config[selected_model]["precondition"].get(precondition_key, {}).copy()
                        if precondition_settings:
                            precondition_settings["bs"] = bs  # 使用測試案例的 block size
                        precondition_ioengine = precondition_settings.get("ioengine", "libaio")
                        if precondition_settings:
                            run_fio_test(device, precondition_settings, result_folder, preconditioning=True)
        # ====== End preconditioning block ======

        # 互動式設定 runtime
        try:
            runtime = int(input("請輸入每個測試的執行秒數（預設: 900）：").strip() or 900)
        except ValueError:
            runtime = 900

        # 互動式設定 form_factor
        form_factor = input("請輸入 form factor（預設: U.2）：").strip() or "U.2"

        market_name = selected_model

        # 互動式詢問是否要記錄 Bandwidth log
        print("DEBUG: about to ask log_bandwidth")
        log_bandwidth_input = input("是否要記錄 Bandwidth log？(Y/n，預設:Y)：").strip().lower()
        print("DEBUG: log_bandwidth_input =", log_bandwidth_input)
        if log_bandwidth_input == 'n':
            log_bandwidth = False
        else:
            log_bandwidth = True

        # 執行每個裝置的 Bandwidth 測試
        all_test_results = []
        for device in selected_devices:
            print(f"\n🚀 開始執行 {selected_model} 的 Bandwidth 測試於 {device}")
            try:
                device_results = run_device_tests(
                    device=device,
                    tests=tests,
                    result_folder=result_folder,
                    runtime=runtime,
                    market_name=market_name,
                    form_factor=form_factor,
                    test_config=test_config[selected_model],
                    log_bandwidth=log_bandwidth,
                    qos_mode=False,
                    test_type="bandwidth"
                )
                
                # 測試結果已在 run_device_tests 中自動寫入 CSV
                if device_results and 'test_results' in device_results:
                    all_test_results.extend(device_results['test_results'])
                
                print(f"✅ {device} 測試完成！")
            except Exception as e:
                print(f"❌ {device} 測試失敗: {e}")

        print(f"\n🎉 所有 Bandwidth 測試完成，結果已儲存於: {result_folder}")
        print(f"📊 CSV 結果檔案: {csv_path}")
        print(f"📈 總共完成 {len(all_test_results)} 個測試案例")

    else:
        print("❌ 無法載入測試設定或選擇產品型號")
        exit(1)
