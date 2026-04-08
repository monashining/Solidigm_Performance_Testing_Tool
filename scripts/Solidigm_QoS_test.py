#!/usr/bin/env python3
# Solidigm QoS Test Script

import os
import json
import logging
import datetime
from utils.file_utils import write_qos_to_csv, sanitize_folder_name
from devices.device_utils import select_devices_interactive
from utils.fio_runner import run_device_tests

def select_qos_product_family():
    """選擇 QoS 產品系列並載入對應的測試設定"""
    print("\n📂 Select a QoS Product Family:")
    test_cases_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "test_cases")
    
    # 尋找 QoS 測試案例檔案
    qos_files = [f for f in os.listdir(test_cases_dir) if f.endswith('_QoS_test_cases.json')]
    
    if not qos_files:
        print("❌ 找不到 QoS 測試案例檔案")
        return None, None
    
    for i, file in enumerate(qos_files, 1):
        print(f"{i}. {file}")
    
    while True:
        try:
            choice = int(input("Enter the index of the QoS Product Family: "))
            if 1 <= choice <= len(qos_files):
                selected_file = qos_files[choice - 1]
                file_path = os.path.join(test_cases_dir, selected_file)
                print(f"🔍 Checking file: {file_path}")
                
                with open(file_path, 'r') as f:
                    qos_config = json.load(f)
                print(f"✅ Loaded QoS config from {file_path}")
                
                # 取得所有產品型號
                product_models = [key for key in qos_config.keys() if not key.startswith('_')]
                
                if len(product_models) == 1:
                    selected_model = product_models[0]
                    print(f"📌 Auto-selected product model: {selected_model}")
                else:
                    print("\n📂 可選擇的產品型號：")
                    for i, model in enumerate(product_models, 1):
                        print(f"{i}. {model}")
                    
                    while True:
                        try:
                            model_choice = int(input("請輸入產品型號編號："))
                            if 1 <= model_choice <= len(product_models):
                                selected_model = product_models[model_choice - 1]
                                break
                            else:
                                print("❌ 請輸入正確的編號。")
                        except ValueError:
                            print("❌ 請輸入數字。")
                
                return qos_config, selected_model
            else:
                print("❌ Invalid choice. Please try again.")
        except ValueError:
            print("❌ Please enter a valid number.")
        except Exception as e:
            print(f"❌ Error loading QoS config: {e}")
            return None, None

# 選擇產品系列和型號
qos_config, selected_model = select_qos_product_family()

if not qos_config or not selected_model:
    print("❌ 沒有選到正確的產品系列或型號")
    exit(1)

model_config = qos_config[selected_model]
test_cases = model_config["test_cases"]
precondition = model_config["precondition"]

# 使用新的設備選擇功能
selected_devices = select_devices_interactive()
if not selected_devices:
    print("❌ 沒有選擇任何設備，程式結束。")
    exit(1)

# 自動產生資料夾名稱（如8 corners格式）
now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
result_folder = sanitize_folder_name(f"{selected_model}_QoS_TestResults_{now_str}")
results_root = os.path.join(base_path, "results")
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
    runtime = int(input("請輸入每個測試的runtime（秒，預設900）：").strip() or "900")
except ValueError:
    runtime = 900

# 直接使用預設 form_factor，不再詢問
form_factor = "U.2"
market_name = selected_model

# 執行每個裝置的QoS測試
all_test_results = []
for device in selected_devices:
    print(f"\n🚀 開始執行 {selected_model} 的QoS測試於 {device}")
    try:
        device_results = run_device_tests(
            device=device,
            tests=test_cases,
            result_folder=result_folder,
            runtime=runtime,
            market_name=market_name,
            form_factor=form_factor,
            test_config=model_config,
            log_bandwidth=True,
            qos_mode=True,
            test_type="qos"
        )
        
        # 測試結果已在 run_device_tests 中自動寫入 CSV
        if device_results and 'test_results' in device_results:
            all_test_results.extend(device_results['test_results'])
        
        print(f"✅ {device} 測試完成！")
    except Exception as e:
        print(f"❌ {device} 測試失敗: {e}")

print(f"\n🎉 所有QoS測試完成，結果已儲存於: {result_folder}")
print(f"📊 CSV 結果檔案: {csv_path}")
print(f"📈 總共完成 {len(all_test_results)} 個測試案例")

# 自動運行 QoS 結果分析
print(f"\n🔍 開始分析 QoS 延遲結果...")
try:
    from analysis.analyze_qos_results import analyze_qos_results
    analyze_qos_results(result_folder)
    print(f"✅ QoS 延遲分析完成！")
except Exception as e:
    print(f"⚠️ QoS 延遲分析失敗: {e}")
    print("您可以手動運行: python analysis/analyze_qos_results.py") 