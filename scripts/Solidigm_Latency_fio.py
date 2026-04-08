#!/usr/bin/env python3

import os
import logging
import json
import datetime
from utils.file_utils import write_to_csv, sanitize_folder_name
from devices.device_utils import select_devices_interactive
from utils.fio_runner import run_device_tests

def select_product_family():
    """選擇產品系列並載入對應的 Latency 測試設定"""
    print("\n📂 Select a Latency Test Family:")
    test_cases_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_cases")
    json_files = [f for f in os.listdir(test_cases_dir) if 'Latency' in f and f.endswith('.json')]
    
    if not json_files:
        print("❌ 找不到 Latency 測試案例檔案")
        return None, None
    
    for i, file in enumerate(json_files, 1):
        print(f"{i}. {file}")
    
    while True:
        try:
            choice = int(input("Enter the index of the Latency Test Family: "))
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

if __name__ == "__main__":
    # 1. 讓使用者選擇 Latency 測試案例與型號
    test_config, selected_model = select_product_family()
    
    # 2. 取得對應的 test_cases
    if test_config and selected_model:
        tests = test_config[selected_model]["test_cases"]
        print("DEBUG: tests =", tests)
        
        # 使用新的設備選擇功能
        selected_devices = select_devices_interactive()
        if not selected_devices:
            print("❌ 沒有選擇任何設備，程式結束。")
            exit(1)
        
        # 自動產生資料夾名稱
        now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        result_folder = sanitize_folder_name(f"{selected_model}_Latency_TestResults_{now_str}")
        
        # 使用專案根目錄，確保路徑正確
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        results_root = os.path.join(project_root, "results")
        os.makedirs(results_root, exist_ok=True)
        result_folder = os.path.join(results_root, result_folder)
        create_folder = input("Do you want to create a new folder? (y/n): ").strip().lower()
        if create_folder == "y":
            os.makedirs(result_folder, exist_ok=True)
            print(f"📁 Created new folder: {result_folder}")
        else:
            print("❗未創建新資料夾，將使用當前目錄。")
            result_folder = os.getcwd()
        
        # summary csv 檔名自動命名（與主程式保持一致）
        csv_filename = f"{selected_model}_fio_summary_results.csv"
        csv_path = os.path.join(result_folder, csv_filename)
        
        # 互動式設定 runtime
        try:
            runtime = int(input("請輸入每個測試的執行秒數（預設: 900）：").strip() or 900)
        except ValueError:
            runtime = 900
        
        # 直接使用預設 form_factor，不再詢問
        form_factor = "U.2"
        market_name = selected_model
        
        # 執行每個裝置的 Latency 測試
        all_test_results = []
        for device in selected_devices:
            print(f"\n🚀 開始執行 {selected_model} 的 Latency 測試於 {device}")
            try:
                device_results = run_device_tests(
                    device=device,
                    tests=tests,
                    result_folder=result_folder,
                    runtime=runtime,
                    market_name=market_name,
                    form_factor=form_factor,
                    test_config=test_config[selected_model],
                    log_bandwidth=True,
                    qos_mode=False,
                    test_type="latency"
                )
                
                # 測試結果已在 run_device_tests 中自動寫入 CSV
                if device_results and 'test_results' in device_results:
                    all_test_results.extend(device_results['test_results'])
                
                print(f"✅ {device} 測試完成！")
            except Exception as e:
                print(f"❌ {device} 測試失敗: {e}")
        
        print(f"\n🎉 所有 Latency 測試完成，結果已儲存於: {result_folder}")
        print(f"📊 CSV 結果檔案: {csv_path}")
        print(f"📈 總共完成 {len(all_test_results)} 個測試案例")
        
    else:
        print("❌ 無法載入測試設定或選擇產品型號")
        exit(1) 