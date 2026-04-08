import os
import sys
import re
import json
import glob
from datetime import datetime
import csv
import logging

# ---------- 自動設定根目錄 ----------
# 將 base_folder 設成「本檔案所在位置的上一層」（即專案根目錄）
base_folder = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
spec_folder = os.path.join(base_folder, "spec_reference")
family_mapping_file = os.path.join(spec_folder, "family_mapping.json")

# ---------- 尋找最新測試資料夾 ----------
def find_latest_result_folder(base_path, selected_model, output_folder_name, test_type):
    """
    找出最新的測試結果資料夾，並詢問是否建立新資料夾。
    :param base_path: /root/Solidigm_Performance_Testing_Tool/results
    :param selected_model: P5336-U2
    :param output_folder_name: TestResults
    :param test_type: Bandwith / Bandwidth / Latency / QoS
    """
    pattern = os.path.join(base_path, f"{selected_model}_{test_type}_{output_folder_name}_*")
    folders = glob.glob(pattern)
    latest_folder = max(folders, key=os.path.getmtime) if folders else None

    create_new = input("Do you want to create a new folder? (y/n): ").strip().lower()
    if create_new == 'y':
        new_folder = os.path.join(
            base_path,
            f"{selected_model}_{test_type}_{output_folder_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        os.makedirs(new_folder, exist_ok=True)
        print(f"📁 Created new folder: {new_folder}")
        return new_folder
    elif create_new == 'n':
        if latest_folder:
            print(f"📁 Using the latest folder: {latest_folder}")
            return latest_folder
        else:
            print("⚠️ No existing folders found. Exiting.")
            sys.exit(1)
    else:
        print("❌ Invalid input. Exiting.")
        sys.exit(1)

# ---------- 自動對應對應的 Spec JSON ----------
def get_spec_json_path_by_product(product_name):
    """
    根據 SSD 型號找到對應的 spec JSON 檔案路徑。
    :param product_name: SSD 型號（例如 "P5336-U2"）
    :return: Spec JSON 的路徑
    """
    try:
        with open(family_mapping_file, "r") as f:
            mapping = json.load(f)
    except Exception as e:
        print(f"❌ 無法讀取 family_mapping.json: {e}")
        return None

    model_prefix = product_name.split("-")[0]  # e.g., P5336
    if model_prefix in mapping:
        return os.path.join(spec_folder, mapping[model_prefix])
    else:
        print(f"❌ 找不到對應的 spec JSON for model: {model_prefix}")
        return None

# ---------根據 model + capacity 自動比對並取出 spec 值 ----------    
def get_spec_value(spec_path, model_key, metric_name, capacity):
    if not os.path.exists(spec_path):
        return None
    with open(spec_path, "r") as f:
        spec_data = json.load(f)
    def parse_tb_string(tb_str):
        return float(tb_str.replace("TB", "").strip())
    if model_key not in spec_data:
        return None
    available_caps = spec_data[model_key]["Capacity"]
    cap_diffs = [abs(parse_tb_string(c) - parse_tb_string(capacity)) for c in available_caps]
    if not cap_diffs:
        return None
    min_diff = min(cap_diffs)
    if min_diff > 0.5:
        return None
    idx = cap_diffs.index(min_diff)
    return spec_data[model_key].get(metric_name, [])[idx]

# ---------- 尋找分析用資料夾 ----------
def find_latest_test_folder(test_type_filter=None):
    base_path = "/root/Solidigm_Performance_Testing_Tool/results"
    folders = sorted([
        f for f in os.listdir(base_path)
        if os.path.isdir(os.path.join(base_path, f)) and (test_type_filter in f if test_type_filter else True)
    ], reverse=True)

    if not folders:
        print("❌ results 資料夾中沒有任何測試結果")
        return None

    print("📁 可選擇的測試結果資料夾：")
    for idx, name in enumerate(folders):
        print(f"[{idx}] {name}")
    choice = input("請輸入要分析的資料夾編號（預設 0）: ").strip()
    if choice == "":
        choice = 0
    else:
        choice = int(choice)

    selected = os.path.join(base_path, folders[choice])
    print(f"✅ 選擇的資料夾為: {selected}")
    return selected

# ---------- 取得測試結果 CSV 檔案名稱 ----------
def find_result_file_name(market_name, base_folder, suffix="_fio_summary_results.csv"):
    """
    根據市場名稱和形狀因子獲取測試結果 CSV 檔案路徑。
    :param market_name: 市場名稱（例如 "P5336-U2"）
    :param form_factor: SSD 形狀因子（例如 "U2"）
    :param base_folder: 根目錄
    :return: 完整的 CSV 檔案路徑
    """
    return os.path.join(base_folder, f"{market_name}{suffix}")

# ---------- 尋找最新檔案 ----------
def find_latest_file(root_folder, suffix):
    """
    遞迴搜尋 root_folder 下所有子資料夾，找出最新的指定結尾檔案
    """
    latest_file = None
    latest_mtime = 0
    for dirpath, _, filenames in os.walk(root_folder):
        for filename in filenames:
            if filename.endswith(suffix):
                full_path = os.path.join(dirpath, filename)
                mtime = os.path.getmtime(full_path)
                if mtime > latest_mtime:
                    latest_file = full_path
                    latest_mtime = mtime
    return latest_file

# ---------- 通用 Excel 寫入 ----------
def write_to_excel(excel_filename, sheet_name, row, execution_time=None):
    """
    將一筆資料寫入 Excel 檔案，若檔案不存在則自動建立標題。
    :param excel_filename: 目標 Excel 檔案路徑
    :param sheet_name: Sheet 名稱
    :param row: 欲寫入的 list 或 tuple
    :param execution_time: 總執行時間（可選）
    """
    try:
        import pandas as pd
        from openpyxl import load_workbook
        
        # 原本 summary 欄位
        orig_fields = ['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime']
        # 新增五欄
        extra_fields = ['Test Name', 'Read IOPS', 'Write IOPS', 'Total IOPS', 'Workload Type']
        # 新增執行時間欄位
        time_fields = ['Total Execution Time'] if execution_time else []
        all_fields = orig_fields + extra_fields + time_fields
        
        file_exists = os.path.exists(excel_filename)
        
        # 補齊 row 欄位
        if len(row) < len(all_fields):
            row = list(row) + [''] * (len(all_fields) - len(row))
        
        # 如果有執行時間，添加到每一行
        if execution_time:
            row.append(execution_time)
        
        # 準備新行數據
        new_row = pd.DataFrame([row], columns=all_fields)
        
        if file_exists:
            # 讀取現有 Excel 檔案
            try:
                existing_df = pd.read_excel(excel_filename, sheet_name=sheet_name)
                # 確保索引唯一性
                existing_df = existing_df.reset_index(drop=True)
                
                # 合併現有數據和新數據
                combined_df = pd.concat([existing_df, new_row], ignore_index=True)
                combined_df = combined_df.reset_index(drop=True)
                
                # 使用覆蓋模式寫入，確保數據完整性
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                    combined_df.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
                
                print(f"✅ Excel 追加寫入成功，總共 {len(combined_df)} 行數據")
                return True
                
            except Exception as e:
                print(f"⚠️ 讀取現有 Excel 失敗，創建新文件: {e}")
                # 如果讀取失敗，創建新文件
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                    new_row.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
                return True
        else:
            # 新文件：使用寫入模式
            with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                new_row.to_excel(writer, sheet_name=sheet_name, index=False)
                writer.close()
            return True
            
    except ImportError:
        # 如果沒有 pandas 或 openpyxl，回退到 CSV 模式
        print("⚠️ 缺少 pandas 或 openpyxl，回退到 CSV 模式")
        csv_filename = excel_filename.replace('.csv', '.csv')
        return write_to_csv_fallback(csv_filename, row, execution_time)
    except Exception as e:
        print(f"❌ 寫入 Excel 檔案時發生錯誤: {e}")
        return False

def write_to_csv_fallback(csv_filename, row, execution_time=None):
    """
    回退到 CSV 模式的函數
    """
    # 原本 summary 欄位
    orig_fields = ['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime']
    # 新增五欄
    extra_fields = ['Test Name', 'Read IOPS', 'Write IOPS', 'Total IOPS', 'Workload Type']
    # 新增執行時間欄位
    time_fields = ['Total Execution Time'] if execution_time else []
    all_fields = orig_fields + extra_fields + time_fields
    
    file_exists = os.path.exists(csv_filename)
    try:
        with open(csv_filename, 'a', newline='', buffering=1) as csvfile:
            writer = csv.writer(csvfile)
            if not file_exists:
                writer.writerow(all_fields)
            
            # 補齊 row 欄位
            if len(row) < len(all_fields):
                row = list(row) + [''] * (len(all_fields) - len(row))
            
            # 如果有執行時間，添加到每一行
            if execution_time:
                row.append(execution_time)
            
            writer.writerow(row)
            csvfile.flush()  # 強制刷新緩衝區
            os.fsync(csvfile.fileno())  # 強制同步到磁盤
        
        return True
    except Exception as e:
        print(f"❌ CSV 寫入失敗: {e}")
        return False

# 保持向後相容性
def write_to_csv(csv_filename, row, execution_time=None):
    """
    向後相容的 CSV 寫入函數，現在只寫入 CSV 格式以避免重複檔案
    """
    # 直接寫入 CSV，不自動轉換為 Excel 以避免重複檔案
    return write_to_csv_fallback(csv_filename, row, execution_time)

def write_qos_to_excel(excel_filename, sheet_name, row):
    """
    將 QoS 測試結果寫入 Excel 檔案，若檔案不存在則自動建立 QoS 專用標題。
    :param excel_filename: 目標 Excel 檔案路徑
    :param sheet_name: Sheet 名稱
    :param row: 欲寫入的 list 或 tuple
    """
    try:
        import pandas as pd
        
        # QoS 測試專用標題
        qos_fields = ['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime', 'Test Type', 'Percentile']
        
        file_exists = os.path.exists(excel_filename)
        
        # 準備新行數據
        new_row = pd.DataFrame([row], columns=qos_fields)
        
        if file_exists:
            # 讀取現有 Excel 檔案
            try:
                existing_df = pd.read_excel(excel_filename, sheet_name=sheet_name)
                # 確保索引唯一性
                existing_df = existing_df.reset_index(drop=True)
                
                # 合併現有數據和新數據
                combined_df = pd.concat([existing_df, new_row], ignore_index=True)
                combined_df = combined_df.reset_index(drop=True)
                
                # 使用覆蓋模式寫入，確保數據完整性
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                    combined_df.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
                
                print(f"✅ QoS Excel 追加寫入成功，總共 {len(combined_df)} 行數據")
                return True
                
            except Exception as e:
                print(f"⚠️ QoS 讀取現有 Excel 失敗，創建新文件: {e}")
                # 如果讀取失敗，創建新文件
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                    new_row.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
                return True
        else:
            # 新文件：使用寫入模式
            with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                new_row.to_excel(writer, sheet_name=sheet_name, index=False)
                writer.close()
            return True
        
    except ImportError:
        # 如果沒有 pandas 或 openpyxl，回退到 CSV 模式
        print("⚠️ 缺少 pandas 或 openpyxl，回退到 CSV 模式")
        csv_filename = excel_filename.replace('.xlsx', '.csv')
        return write_qos_to_csv_fallback(csv_filename, row)
    except Exception as e:
        print(f"❌ 寫入 Excel 檔案時發生錯誤: {e}")
        return False

def write_qos_to_csv_fallback(csv_filename, row):
    """
    回退到 CSV 模式的 QoS 函數
    """
    file_exists = os.path.exists(csv_filename)
    try:
        with open(csv_filename, 'a', newline='', buffering=1) as csvfile:
            writer = csv.writer(csvfile)
            if not file_exists:
                # QoS 測試專用標題
                writer.writerow(['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime', 'Test Type', 'Percentile'])
            writer.writerow(row)
            csvfile.flush()  # 強制刷新緩衝區
            os.fsync(csvfile.fileno())  # 強制同步到磁盤
        
        return True
    except Exception as e:
        print(f"❌ QoS CSV 回退寫入失敗: {e}")
        return False

# 保持向後相容性
def write_qos_to_csv(csv_filename, row):
    """
    向後相容的 QoS CSV 寫入函數，現在只寫入 CSV 格式以避免重複檔案
    """
    return write_qos_to_csv_fallback(csv_filename, row)

def create_system_info_sheet(excel_filename, system_info, test_info):
    """
    在 Excel 檔案中建立系統資訊 sheet
    :param excel_filename: Excel 檔案路徑
    :param system_info: 系統資訊字典
    :param test_info: 測試資訊字典
    """
    try:
        import pandas as pd
        
        # 系統資訊欄位
        system_fields = ['Category', 'Item', 'Value']
        
        # 準備系統資訊數據
        system_data = [
            ['Test Information', 'Test Time', test_info.get('test_time', 'N/A')],
            ['Test Information', 'Product Model', test_info.get('product_model', 'N/A')],
            ['Test Information', 'Test Type', test_info.get('test_type', 'N/A')],
            ['System Information', 'Local System Model', system_info.get('local_model', 'N/A')],
            ['System Information', 'BMC System Model', system_info.get('bmc_model', 'N/A')],
            ['System Information', 'Redfish Version', system_info.get('redfish_version', 'N/A')],
            ['System Information', 'BIOS Version', system_info.get('bios_version', 'N/A')],
            ['Hardware Information', 'CPU Model', system_info.get('cpu_model', 'N/A')],
            ['Hardware Information', 'CPU Cores', system_info.get('cpu_cores', 'N/A')],
            ['Hardware Information', 'Memory Size', system_info.get('memory_size', 'N/A')],
            ['Software Information', 'OS Version', system_info.get('os_version', 'N/A')],
            ['Software Information', 'Kernel Version', system_info.get('kernel_version', 'N/A')]
        ]
        
        # 建立 DataFrame
        df = pd.DataFrame(system_data, columns=system_fields)
        
        # 寫入 Excel 檔案
        try:
            with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='a') as writer:
                df.to_excel(writer, sheet_name='System Info', index=False)
                writer.close()  # 確保文件被正確關閉和保存
            
            print(f"✅ 系統資訊已寫入 Excel 檔案的 'System Info' sheet")
            return True
        except Exception as e:
            print(f"❌ 系統資訊 sheet 寫入失敗: {e}")
            return False
        
    except ImportError:
        print("⚠️ 缺少 pandas 或 openpyxl，無法建立系統資訊 sheet")
        return False
    except Exception as e:
        print(f"❌ 建立系統資訊 sheet 時發生錯誤: {e}")
        return False

def create_summary_sheet(excel_filename, summary_data):
    """
    在 Excel 檔案中建立測試摘要 sheet
    :param excel_filename: Excel 檔案路徑
    :param summary_data: 摘要數據字典
    """
    try:
        import pandas as pd
        
        # 摘要欄位
        summary_fields = ['Item', 'Value']
        
        # 準備摘要數據
        summary_rows = [
            ['Test Start Time', summary_data.get('start_time', 'N/A')],
            ['Test End Time', summary_data.get('end_time', 'N/A')],
            ['Product Model', summary_data.get('product_model', 'N/A')],
            ['Test Type', summary_data.get('test_type', 'N/A')],
            ['Total Execution Time', summary_data.get('execution_time', 'N/A')],
            ['Test Status', summary_data.get('status', 'N/A')],
            ['Number of Tests', summary_data.get('num_tests', 'N/A')],
            ['Total Results', summary_data.get('total_results', 'N/A')],
            ['Passed Tests', summary_data.get('passed_tests', 'N/A')],
            ['Failed Tests', summary_data.get('failed_tests', 'N/A')],
            ['Success Rate', f"{summary_data.get('passed_tests', 'N/A')}/{summary_data.get('total_results', 'N/A')}" if summary_data.get('passed_tests') != 'N/A' and summary_data.get('total_results') != 'N/A' else 'N/A']
        ]
        
        # 建立 DataFrame
        df = pd.DataFrame(summary_rows, columns=summary_fields)
        
        # 寫入 Excel 檔案
        try:
            with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='a') as writer:
                df.to_excel(writer, sheet_name='Summary', index=False)
                writer.close()  # 確保文件被正確關閉和保存
            
            print(f"✅ 測試摘要已寫入 Excel 檔案的 'Summary' sheet")
            return True
        except Exception as e:
            print(f"❌ Summary sheet 寫入失敗: {e}")
            return False
        
    except ImportError:
        print("⚠️ 缺少 pandas 或 openpyxl，無法建立摘要 sheet")
        return False
    except Exception as e:
        print(f"❌ 建立摘要 sheet 時發生錯誤: {e}")
        return False

def sanitize_folder_name(name):
    """
    將資料夾名稱中的所有空白字元轉成底線，並移除前後空白。
    :param name: 原始資料夾名稱
    :return: 處理後的資料夾名稱
    """
    return re.sub(r'\s+', '_', name.strip())

def safe_write_with_backup(filename, data_writer_func, backup_suffix='.backup'):
    """
    安全的文件寫入函數，包含備份和原子寫入
    
    :param filename: 目標文件名
    :param data_writer_func: 寫入數據的函數，接受臨時文件路徑作為參數
    :param backup_suffix: 備份文件後綴
    :return: 是否成功
    """
    import tempfile
    import shutil
    
    try:
        # 創建臨時文件
        temp_dir = os.path.dirname(filename) or '.'
        with tempfile.NamedTemporaryFile(mode='w', dir=temp_dir, delete=False) as temp_file:
            temp_filename = temp_file.name
        
        # 使用臨時文件寫入數據
        if not data_writer_func(temp_filename):
            os.unlink(temp_filename)
            return False
        
        # 如果原文件存在，創建備份
        if os.path.exists(filename):
            backup_filename = filename + backup_suffix
            shutil.copy2(filename, backup_filename)
        
        # 原子性地移動臨時文件到目標位置
        shutil.move(temp_filename, filename)
        
        return True
        
    except Exception as e:
        print(f"❌ 安全寫入失敗: {e}")
        # 清理臨時文件
        if 'temp_filename' in locals() and os.path.exists(temp_filename):
            try:
                os.unlink(temp_filename)
            except:
                pass
        return False

def atomic_csv_append(csv_filename, row, execution_time=None):
    """
    原子性的CSV追加寫入，確保數據完整性
    
    :param csv_filename: CSV文件路徑
    :param row: 要寫入的行數據
    :param execution_time: 執行時間
    :return: 是否成功
    """
    def write_to_temp_file(temp_filename):
        try:
            # 原本 summary 欄位
            orig_fields = ['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime']
            # 新增五欄
            extra_fields = ['Test Name', 'Read IOPS', 'Write IOPS', 'Total IOPS', 'Workload Type']
            # 新增執行時間欄位
            time_fields = ['Total Execution Time'] if execution_time else []
            all_fields = orig_fields + extra_fields + time_fields
            
            file_exists = os.path.exists(csv_filename)
            
            with open(temp_filename, 'w', newline='', buffering=1) as temp_csvfile:
                writer = csv.writer(temp_csvfile)
                
                if file_exists:
                    # 讀取原文件內容並寫入臨時文件
                    with open(csv_filename, 'r', newline='') as orig_csvfile:
                        shutil.copyfileobj(orig_csvfile, temp_csvfile)
                else:
                    # 寫入標題行
                    writer.writerow(all_fields)
                
                # 補齊 row 欄位
                if len(row) < len(all_fields):
                    row = list(row) + [''] * (len(all_fields) - len(row))
                
                # 如果有執行時間，添加到每一行
                if execution_time:
                    row.append(execution_time)
                
                writer.writerow(row)
                temp_csvfile.flush()
                os.fsync(temp_csvfile.fileno())
            
            return True
            
        except Exception as e:
            print(f"❌ 臨時文件寫入失敗: {e}")
            return False
    
    return safe_write_with_backup(csv_filename, write_to_temp_file)

def create_complete_excel_report(excel_filename, performance_data, system_info=None, test_info=None, summary_data=None):
    """
    創建完整的Excel報告，包含所有必要的sheet
    
    :param excel_filename: Excel文件路徑
    :param performance_data: 性能測試數據DataFrame
    :param system_info: 系統信息字典
    :param test_info: 測試信息字典
    :param summary_data: 摘要數據字典
    :return: 是否成功
    """
    writer = None
    try:
        import pandas as pd
        
        # 創建ExcelWriter，使用mode='w'創建新文件
        writer = pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w')
        
        # 1. 寫入Performance Sheet
        if performance_data is not None and not performance_data.empty:
            performance_data.to_excel(writer, sheet_name='Performance', index=False)
            print(f"✅ Performance sheet 已創建")
        
        # 2. 寫入System Info Sheet
        if system_info and test_info:
            system_fields = ['Category', 'Item', 'Value']
            system_data = [
                ['Test Information', 'Test Time', test_info.get('test_time', 'N/A')],
                ['Test Information', 'Product Model', test_info.get('product_model', 'N/A')],
                ['Test Information', 'Test Type', test_info.get('test_type', 'N/A')],
                ['System Information', 'Local System Model', system_info.get('local_model', 'N/A')],
                ['System Information', 'BMC System Model', system_info.get('bmc_model', 'N/A')],
                ['System Information', 'Redfish Version', system_info.get('redfish_version', 'N/A')],
                ['System Information', 'BIOS Version', system_info.get('bios_version', 'N/A')],
                ['Hardware Information', 'CPU Model', system_info.get('cpu_model', 'N/A')],
                ['Hardware Information', 'CPU Cores', system_info.get('cpu_cores', 'N/A')],
                ['Hardware Information', 'Memory Size', system_info.get('memory_size', 'N/A')],
                ['Software Information', 'OS Version', system_info.get('os_version', 'N/A')],
                ['Software Information', 'Kernel Version', system_info.get('kernel_version', 'N/A')]
            ]
            system_df = pd.DataFrame(system_data, columns=system_fields)
            system_df.to_excel(writer, sheet_name='System Info', index=False)
            print(f"✅ System Info sheet 已創建")
        
        # 3. 寫入Summary Sheet
        if summary_data:
            summary_fields = ['Item', 'Value']
            summary_rows = [
                ['Test Start Time', summary_data.get('start_time', 'N/A')],
                ['Test End Time', summary_data.get('end_time', 'N/A')],
                ['Product Model', summary_data.get('product_model', 'N/A')],
                ['Test Type', summary_data.get('test_type', 'N/A')],
                ['Total Execution Time', summary_data.get('execution_time', 'N/A')],
                ['Test Status', summary_data.get('status', 'N/A')],
                ['Number of Tests', summary_data.get('num_tests', 'N/A')],
                ['Total Results', summary_data.get('total_results', 'N/A')],
                ['Passed Tests', summary_data.get('passed_tests', 'N/A')],
                ['Failed Tests', summary_data.get('failed_tests', 'N/A')],
                ['Success Rate', f"{summary_data.get('passed_tests', 'N/A')}/{summary_data.get('total_results', 'N/A')}" if summary_data.get('passed_tests') != 'N/A' and summary_data.get('total_results') != 'N/A' else 'N/A']
            ]
            summary_df = pd.DataFrame(summary_rows, columns=summary_fields)
            summary_df.to_excel(writer, sheet_name='Summary', index=False)
            print(f"✅ Summary sheet 已創建")
        
        # 確保 writer 正確關閉和保存
        writer.close()
        writer = None  # 清除引用
        
        print(f"🎉 完整的Excel報告已成功創建: {excel_filename}")
        return True
        
    except ImportError:
        print("⚠️ 缺少pandas或openpyxl，無法創建Excel報告")
        return False
    except Exception as e:
        print(f"❌ 創建Excel報告時發生錯誤: {e}")
        return False
    finally:
        # 確保 writer 在任何情況下都被正確關閉
        if writer is not None:
            try:
                writer.close()
                print("✅ Excel writer 已安全關閉")
            except Exception as close_error:
                print(f"⚠️ 關閉 Excel writer 時發生錯誤: {close_error}")

def safe_append_to_excel(excel_filename, sheet_name, data, mode='append'):
    """
    安全地追加數據到Excel文件
    
    :param excel_filename: Excel文件路徑
    :param sheet_name: Sheet名稱
    :param data: 要追加的數據DataFrame
    :param mode: 'append' 或 'overwrite'
    :return: 是否成功
    """
    try:
        import pandas as pd
        
        if mode == 'append' and os.path.exists(excel_filename):
            # 追加模式：讀取現有數據並合併
            try:
                existing_df = pd.read_excel(excel_filename, sheet_name=sheet_name)
                combined_df = pd.concat([existing_df, data], ignore_index=True)
                
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='a') as writer:
                    # 刪除現有的sheet
                    if sheet_name in writer.book.sheetnames:
                        idx = writer.book.sheetnames.index(sheet_name)
                        writer.book.remove(writer.book.worksheets[idx])
                    # 寫入新的sheet
                    combined_df.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
                
                print(f"✅ 數據已成功追加到 {sheet_name} sheet")
                return True
                
            except Exception as e:
                print(f"⚠️ 追加模式失敗，使用覆蓋模式: {e}")
                mode = 'overwrite'
        
        if mode == 'overwrite':
            # 覆蓋模式：創建新文件或覆蓋現有sheet
            if os.path.exists(excel_filename):
                # 讀取現有文件，保留其他sheet
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='a') as writer:
                    data.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
            else:
                # 創建新文件
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='w') as writer:
                    data.to_excel(writer, sheet_name=sheet_name, index=False)
                    writer.close()
            
            print(f"✅ 數據已寫入 {sheet_name} sheet")
            return True
        
        return False
        
    except Exception as e:
        print(f"❌ 追加數據到Excel失敗: {e}")
        return False

def cleanup_duplicate_excel_files(base_results_path, model_name, test_type):
    """
    清理重複的Excel文件，只保留測試結果子資料夾中的文件
    
    :param base_results_path: 基礎結果路徑
    :param model_name: 產品型號
    :param test_type: 測試類型
    :return: 清理的文件數量
    """
    try:
        import glob
        import os
        
        # 查找所有匹配的Excel文件
        pattern = f"{model_name}-test-{test_type}_complete_results.xlsx"
        all_files = []
        
        # 在基礎結果路徑中查找
        base_files = glob.glob(os.path.join(base_results_path, "**", pattern), recursive=True)
        all_files.extend(base_files)
        
        # 在測試結果子資料夾中查找
        test_result_files = glob.glob(os.path.join(base_results_path, "**", f"{test_type}_TestResults", pattern), recursive=True)
        all_files.extend(test_result_files)
        
        if len(all_files) <= 1:
            print(f"✅ 沒有發現重複的Excel文件: {pattern}")
            return 0
        
        print(f"🔍 發現 {len(all_files)} 個Excel文件:")
        for i, file_path in enumerate(all_files):
            print(f"   {i+1}. {file_path}")
        
        # 保留測試結果子資料夾中的文件，刪除其他位置的
        files_to_delete = []
        files_to_keep = []
        
        for file_path in all_files:
            if f"{test_type}_TestResults" in file_path:
                files_to_keep.append(file_path)
            else:
                files_to_delete.append(file_path)
        
        if not files_to_keep:
            print(f"⚠️ 沒有找到測試結果子資料夾中的文件，保留所有文件")
            return 0
        
        # 刪除重複文件
        deleted_count = 0
        for file_path in files_to_delete:
            try:
                os.remove(file_path)
                print(f"🗑️ 已刪除重複文件: {file_path}")
                deleted_count += 1
            except Exception as e:
                print(f"❌ 無法刪除文件 {file_path}: {e}")
        
        print(f"✅ 清理完成！保留了 {len(files_to_keep)} 個文件，刪除了 {deleted_count} 個重複文件")
        return deleted_count
        
    except Exception as e:
        print(f"❌ 清理重複文件時發生錯誤: {e}")
        return 0

def find_excel_file_locations(base_results_path, model_name, test_type):
    """
    查找指定Excel文件的所有位置
    
    :param base_results_path: 基礎結果路徑
    :param model_name: 產品型號
    :param test_type: 測試類型
    :return: 文件位置列表
    """
    try:
        import glob
        import os
        
        pattern = f"{model_name}-test-{test_type}_complete_results.xlsx"
        all_files = glob.glob(os.path.join(base_results_path, "**", pattern), recursive=True)
        
        if not all_files:
            print(f"🔍 沒有找到文件: {pattern}")
            return []
        
        print(f"🔍 找到 {len(all_files)} 個文件位置:")
        for i, file_path in enumerate(all_files):
            file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
            file_time = os.path.getmtime(file_path) if os.path.exists(file_path) else 0
            print(f"   {i+1}. {file_path}")
            print(f"      大小: {file_size} bytes")
            print(f"      修改時間: {datetime.fromtimestamp(file_time).strftime('%Y-%m-%d %H:%M:%S')}")
        
        return all_files
        
    except Exception as e:
        print(f"❌ 查找文件位置時發生錯誤: {e}")
        return []

def write_to_excel_robust(excel_filename, sheet_name, row, execution_time=None):
    """
    穩健的 Excel 寫入函數，使用最簡單可靠的方法
    """
    try:
        import pandas as pd
        
        # 原本 summary 欄位
        orig_fields = ['Device', 'Test Name', 'Bandwidth', 'IOPS', 'IO Depth', 'Num Jobs', 'IO Engine', 'Runtime']
        # 新增五欄 - 避免重複的 Test Name
        extra_fields = ['Test Type', 'Read IOPS', 'Write IOPS', 'Total IOPS', 'Workload Type']
        # 新增執行時間欄位
        time_fields = ['Total Execution Time'] if execution_time else []
        all_fields = orig_fields + extra_fields + time_fields
        
        # 補齊 row 欄位
        if len(row) < len(all_fields):
            row = list(row) + [''] * (len(all_fields) - len(row))
        
        # 如果有執行時間，添加到每一行
        if execution_time:
            row.append(execution_time)
        
        # 準備新行數據
        new_row = pd.DataFrame([row], columns=all_fields)
        
        try:
            if os.path.exists(excel_filename):
                # 嘗試讀取現有 Excel 檔案
                try:
                    # 使用更安全的讀取方式
                    existing_df = pd.read_excel(
                        excel_filename, 
                        sheet_name=sheet_name,
                        engine='openpyxl'
                    )
                    
                    # 檢查數據是否有效
                    if existing_df.empty or len(existing_df.columns) == 0:
                        print("⚠️ 現有 Excel 文件為空或無效，創建新文件")
                        new_row.to_excel(excel_filename, sheet_name=sheet_name, index=False, engine='openpyxl')
                        print(f"✅ Excel 新文件創建成功")
                        return True
                    
                    # 檢查列數是否匹配（允許列名略有不同）
                    if len(existing_df.columns) != len(all_fields):
                        print(f"⚠️ 列數不匹配 (現有: {len(existing_df.columns)}, 期望: {len(all_fields)})，創建新文件")
                        new_row.to_excel(excel_filename, sheet_name=sheet_name, index=False, engine='openpyxl')
                        print(f"✅ Excel 新文件創建成功")
                        return True
                    
                    # 合併數據 - 使用最簡單的方法
                    combined_df = pd.concat([existing_df, new_row], ignore_index=True)
                    
                    # 寫入合併後的數據
                    combined_df.to_excel(excel_filename, sheet_name=sheet_name, index=False, engine='openpyxl')
                    print(f"✅ Excel 追加寫入成功，總共 {len(combined_df)} 行數據")
                    return True
                    
                except Exception as e:
                    print(f"⚠️ 讀取現有 Excel 失敗，創建新文件: {e}")
                    # 如果讀取失敗，創建新文件
                    new_row.to_excel(excel_filename, sheet_name=sheet_name, index=False, engine='openpyxl')
                    print(f"✅ Excel 新文件創建成功")
                    return True
            else:
                # 新文件：直接創建
                new_row.to_excel(excel_filename, sheet_name=sheet_name, index=False, engine='openpyxl')
                print(f"✅ Excel 新文件創建成功")
                return True
                
        except Exception as e:
            print(f"⚠️ Excel 寫入過程中發生錯誤: {e}")
            return False
            
    except ImportError:
        # 如果沒有 pandas 或 openpyxl，回退到 CSV 模式
        print("⚠️ 缺少 pandas 或 openpyxl，回退到 CSV 模式")
        csv_filename = excel_filename.replace('.xlsx', '.csv')
        return write_to_csv_fallback(csv_filename, row, execution_time)
    except Exception as e:
        print(f"❌ 寫入 Excel 檔案時發生錯誤: {e}")
        return False

def _prepare_system_data(system_info, test_info):
    """
    準備系統資訊數據，包括 SSD 資訊
    """
    system_data = [
        ['Test Information', 'Test Time', (test_info or {}).get('test_time', 'N/A')],
        ['Test Information', 'Product Model', (test_info or {}).get('product_model', 'N/A')],
        ['Test Information', 'Test Type', (test_info or {}).get('test_type', 'N/A')],
        ['System Information', 'Local System Model', (system_info or {}).get('local_model', 'N/A')],
        ['Hardware Information', 'CPU Model', (system_info or {}).get('cpu_model', 'N/A')],
        ['Hardware Information', 'CPU Cores', (system_info or {}).get('cpu_cores', 'N/A')],
        ['Hardware Information', 'CPU Governor', (system_info or {}).get('cpu_governor', 'N/A')],
        ['Hardware Information', 'Memory Size', (system_info or {}).get('memory_size', 'N/A')],
        ['Software Information', 'OS Version', (system_info or {}).get('os_version', 'N/A')],
        ['Software Information', 'Kernel Version', (system_info or {}).get('kernel_version', 'N/A')]
    ]
    
    # 添加 SSD 資訊
    ssd_devices = (system_info or {}).get('ssd_devices', {})
    if ssd_devices and ssd_devices != 'N/A':
        for device_name, device_info in ssd_devices.items():
            if isinstance(device_info, dict):
                                                system_data.extend([
                                    ['SSD Information', f'{device_name} - BDF', device_info.get('bdf', 'N/A')],
                                    ['SSD Information', f'{device_name} - Model', device_info.get('model', 'N/A')],
                                    ['SSD Information', f'{device_name} - Serial', device_info.get('serial', 'N/A')],
                                    ['SSD Information', f'{device_name} - Firmware', device_info.get('firmware', 'N/A')],
                                    ['SSD Information', f'{device_name} - Capacity', device_info.get('capacity', 'N/A')]
                                ])
    else:
        system_data.append(['SSD Information', 'SSD Devices', 'N/A'])
    
    return system_data

def update_summary_workbook(summary_excel_path, system_info=None, test_info=None, summary_data=None):
    """
    在既有的 summary_results.xlsx 內新增/覆蓋 System Info 與 Summary 兩個 sheets，
    不改動已存在的 Performance sheet。
    若檔案不存在，將自動建立檔案並只寫入提供的 sheets。
    """
    try:
        import pandas as pd
        from openpyxl import load_workbook
        file_exists = os.path.exists(summary_excel_path)

        if file_exists:
            # 以附加模式開啟，覆蓋同名 sheets
            with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
                # 即使 system_info 為空字典也要建立 System Info（避免缺頁）
                if test_info is not None:
                    system_fields = ['Category', 'Item', 'Value']
                    system_data = _prepare_system_data(system_info or {}, test_info)
                    pd.DataFrame(system_data, columns=system_fields).to_excel(writer, sheet_name='System Info', index=False)

                if summary_data:
                    summary_fields = ['Item', 'Value']
                    summary_rows = [
                        ['Test Start Time', (summary_data or {}).get('start_time', 'N/A')],
                        ['Test End Time', (summary_data or {}).get('end_time', 'N/A')],
                        ['Product Model', (summary_data or {}).get('product_model', 'N/A')],
                        ['Test Type', (summary_data or {}).get('test_type', 'N/A')],
                        ['Total Execution Time', (summary_data or {}).get('execution_time', 'N/A')]
                    ]
                    pd.DataFrame(summary_rows, columns=summary_fields).to_excel(writer, sheet_name='Summary', index=False)
            print(f"✅ 已更新 Summary 與 System Info 至: {summary_excel_path}")
            return True
        else:
            # 檔案不存在：新建並只寫入提供的 sheets
            with pd.ExcelWriter(summary_excel_path, engine='openpyxl', mode='w') as writer:
                # 即使 system_info 為空字典也要建立 System Info（避免缺頁）
                if test_info is not None:
                    system_fields = ['Category', 'Item', 'Value']
                    system_data = _prepare_system_data(system_info or {}, test_info)
                    pd.DataFrame(system_data, columns=system_fields).to_excel(writer, sheet_name='System Info', index=False)

                if summary_data:
                    summary_fields = ['Item', 'Value']
                    summary_rows = [
                        ['Test Start Time', (summary_data or {}).get('start_time', 'N/A')],
                        ['Test End Time', (summary_data or {}).get('end_time', 'N/A')],
                        ['Product Model', (summary_data or {}).get('product_model', 'N/A')],
                        ['Test Type', (summary_data or {}).get('test_type', 'N/A')],
                        ['Total Execution Time', (summary_data or {}).get('execution_time', 'N/A')]
                    ]
                    pd.DataFrame(summary_rows, columns=summary_fields).to_excel(writer, sheet_name='Summary', index=False)
            print(f"✅ 已建立新的 summary 檔並寫入 System Info 與 Summary: {summary_excel_path}")
            return True
    except Exception as e:
        print(f"❌ 更新 summary 檔案失敗: {e}")
        return False


# ========== NUMA 基本資訊收集（供 fio_runner 使用） ==========
def collect_numa_info(device: str, enable_numa_binding: bool = False):
    """
    收集單一裝置的 NUMA 資訊，回傳字典供執行/記錄使用。
    欄位：
      - enabled: bool
      - node: int 或 'N/A'
      - cpu_range: str（node 行的 cpus: 後字串）
      - memory_node: 同 node
      - bdf: /sys/block/<dev>/device/address
      - system_topology: numactl --hardware 原文或錯誤
      - detection_method: 'numactl --hardware'
    """
    import subprocess
    info = {
        'enabled': bool(enable_numa_binding),
        'node': 'N/A',
        'cpu_range': '',
        'memory_node': 'N/A',
        'bdf': '',
        'system_topology': '',
        'detection_method': 'numactl --hardware'
    }

    # BDF (僅適用於 NVMe 設備，SATA 設備沒有 PCIe BDF)
    try:
        if device.startswith('nvme'):
            bdf_path = f"/sys/block/{device}/device/address"
            if os.path.exists(bdf_path):
                with open(bdf_path, 'r') as f:
                    info['bdf'] = f.read().strip()
        # SATA 設備沒有 BDF，保持為空字串即可
    except Exception:
        pass

    # numactl --hardware 解析
    try:
        res = subprocess.run(["numactl", "--hardware"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            txt = res.stdout or ''
            info['system_topology'] = txt
            lines = txt.splitlines()
            nodes = []
            node_to_cpu = {}
            current_node = None
            for line in lines:
                line = line.strip()
                if line.startswith('node ') and 'cpus:' in line:
                    parts = line.split()
                    if len(parts) >= 3 and parts[1].isdigit():
                        try:
                            node_id = int(parts[1])
                            cpu_str = line.split(':', 1)[1].strip()
                            node_to_cpu[node_id] = cpu_str
                            if node_id not in nodes:
                                nodes.append(node_id)
                        except Exception:
                            continue
                elif line.startswith('node ') and 'node distances' not in line:
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        try:
                            current_node = int(parts[1])
                            if current_node not in nodes:
                                nodes.append(current_node)
                        except Exception:
                            continue
            selected = 0 if 0 in node_to_cpu or 0 in nodes else (nodes[0] if nodes else 'N/A')
            info['node'] = selected
            info['memory_node'] = selected
            if isinstance(selected, int):
                info['cpu_range'] = node_to_cpu.get(selected, '')
        else:
            info['system_topology'] = res.stderr or ''
    except Exception as e:
        info['system_topology'] = f'numactl --hardware failed: {e}'

    return info


# ========== NUMA 日誌/摘要輸出（供 fio_runner 使用） ==========
def create_device_numa_log(result_folder: str, device: str, numa_info: dict) -> bool:
    """
    為單一裝置輸出 NUMA 綁定詳細日誌到 <result_folder>/<device>_numa_binding.log
    """
    try:
        os.makedirs(result_folder, exist_ok=True)
        log_file = os.path.join(result_folder, f"{device}_numa_binding.log")
        with open(log_file, "w", encoding="utf-8") as f:
            f.write(f"NUMA 綁定詳細資訊 - {device}\n")
            f.write("=" * 60 + "\n")
            f.write(f"檢測時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"NUMA 綁定: {'啟用' if numa_info.get('enabled') else '禁用'}\n")
            f.write(f"NUMA NODE: {numa_info.get('node', 'N/A')}\n")
            f.write(f"CPU 範圍: {numa_info.get('cpu_range', '')}\n")
            f.write(f"BDF: {numa_info.get('bdf', '')}\n")
            f.write(f"檢測方法: {numa_info.get('detection_method', 'N/A')}\n\n")
            f.write("numactl --hardware 輸出:\n")
            f.write("-" * 60 + "\n")
            f.write((numa_info.get('system_topology') or '') + "\n")
        return True
    except Exception as e:
        print(f"❌ 建立 {device} NUMA 日誌失敗: {e}")
        return False


def create_tested_devices_numa_summary(result_folder: str, tested_devices_info: dict) -> bool:
    """
    建立所有被測試裝置的 NUMA 綁定摘要到 <result_folder>/tested_devices_numa_summary.txt
    tested_devices_info 形如 { device: numa_info_dict }
    """
    try:
        os.makedirs(result_folder, exist_ok=True)
        summary_file = os.path.join(result_folder, "tested_devices_numa_summary.txt")
        with open(summary_file, "w", encoding="utf-8") as f:
            f.write("被測試設備 NUMA 綁定摘要\n")
            f.write("=" * 60 + "\n")
            f.write(f"測試時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            for device, info in (tested_devices_info or {}).items():
                f.write(f"設備: {device}\n")
                f.write(f"  綁定: {'啟用' if info.get('enabled') else '禁用'}\n")
                f.write(f"  NUMA NODE: {info.get('node', 'N/A')}\n")
                f.write(f"  CPU 範圍: {info.get('cpu_range', '')}\n")
                if info.get('bdf'):
                    f.write(f"  BDF: {info.get('bdf')}\n")
                f.write("\n")
        return True
    except Exception as e:
        print(f"❌ 建立 NUMA 摘要失敗: {e}")
        return False


def create_precondition_settings_sheet(excel_filename, test_folder_path, selected_devices, 
                                       skip_format=False, enable_numa_binding=False, 
                                       cpu_power_status=None, numa_info_dict=None, enable_mpstat=False, disable_irq=False):
    """
    創建前置設定 Excel sheet，記錄所有測試前的配置資訊
    :param excel_filename: Excel 檔案路徑
    :param test_folder_path: 測試資料夾路徑（用於讀取日誌文件）
    :param selected_devices: 選定的設備列表
    :param skip_format: 是否跳過格式化
    :param enable_numa_binding: 是否啟用 NUMA 綁定
    :param cpu_power_status: CPU Power 設定狀態
    :param numa_info_dict: NUMA 資訊字典 {device: numa_info}
    :param enable_mpstat: 是否啟用 mpstat 監控
    :param disable_irq: 是否禁用 IRQ
    :return: 是否成功
    """
    try:
        import pandas as pd
        import re
        
        logging.info(f"Starting to create Precondition Settings sheet")
        logging.info(f"  Excel file: {excel_filename}")
        logging.info(f"  Test folder: {test_folder_path}")
        logging.info(f"  Selected devices: {selected_devices}")
        logging.info(f"  Skip format: {skip_format}")
        logging.info(f"  NUMA binding: {enable_numa_binding}")
        logging.info(f"  IRQ disable: {disable_irq}")
        
        # 準備數據列表
        settings_data = []
        
        # 1. Format SSD 設定 (Security Erase)
        # skip_format=True 表示跳過了格式化，False 表示執行了格式化
        format_status = 'Skipped' if skip_format else 'Performed'
        settings_data.append({
            'Category': 'Format SSD',
            'Setting': 'Format Device (Security Erase)',
            'Value': format_status,
            'Device': 'N/A'
        })
        
        # 2. CPU Power 設定
        cpu_power_value = 'N/A'
        if cpu_power_status:
            if isinstance(cpu_power_status, dict):
                cpu_power_value = cpu_power_status.get('status', 'N/A')
            elif isinstance(cpu_power_status, str):
                cpu_power_value = cpu_power_status
        settings_data.append({
            'Category': 'CPU Power',
            'Setting': 'CPU Governor',
            'Value': cpu_power_value,
            'Device': 'N/A'
        })
        
        # 3. NUMA Binding 設定
        settings_data.append({
            'Category': 'NUMA Binding',
            'Setting': 'NUMA Binding',
            'Value': 'Enabled' if enable_numa_binding else 'Disabled',
            'Device': 'N/A'
        })
        
        # 3a. IRQ Disable 設定
        settings_data.append({
            'Category': 'IRQ Settings',
            'Setting': 'IRQ Disable',
            'Value': 'Disabled' if disable_irq else 'Enabled',
            'Device': 'N/A'
        })
        
        # 添加每個設備的 NUMA 資訊
        if numa_info_dict and enable_numa_binding:
            for device, numa_info in numa_info_dict.items():
                settings_data.append({
                    'Category': 'NUMA Binding',
                    'Setting': f'NUMA Node ({device})',
                    'Value': numa_info.get('node', 'N/A') if numa_info else 'N/A',
                    'Device': device
                })
        
        # 4. Interrupt Coalescing (IC) 設定 - 從日誌文件讀取
        ic_log_path = os.path.join(test_folder_path, "interrupt_coalescing.txt")
        logging.info(f"Checking IC log file: {ic_log_path}, exists: {os.path.exists(ic_log_path)}")
        if os.path.exists(ic_log_path):
            try:
                with open(ic_log_path, 'r', encoding='utf-8') as f:
                    ic_content = f.read()
                    # 解析每個設備的 IC 設定
                    for device in selected_devices:
                        if device.startswith("nvme"):
                            # 尋找該設備的最終設定
                            device_base = re.match(r"^(nvme\d+)", device)
                            if device_base:
                                device_base = device_base.group(1)
                                # 尋找最後一次設定的記錄
                                pattern = rf"{device_base}:\s*([^\n]+)"
                                matches = re.findall(pattern, ic_content)
                                if matches:
                                    final_setting = matches[-1].strip()
                                    settings_data.append({
                                        'Category': 'Interrupt Coalescing',
                                        'Setting': 'IC Threshold',
                                        'Value': final_setting,
                                        'Device': device
                                    })
                                else:
                                    settings_data.append({
                                        'Category': 'Interrupt Coalescing',
                                        'Setting': 'IC Threshold',
                                        'Value': 'Not Set',
                                        'Device': device
                                    })
            except Exception as e:
                logging.warning(f"Unable to read IC settings: {e}")
        
        # 5. MRRS 設定 - 從日誌文件讀取
        mrrs_log_path = os.path.join(test_folder_path, "mrrs_settings.txt")
        logging.info(f"Checking MRRS log file: {mrrs_log_path}, exists: {os.path.exists(mrrs_log_path)}")
        if os.path.exists(mrrs_log_path):
            try:
                with open(mrrs_log_path, 'r', encoding='utf-8') as f:
                    mrrs_content = f.read()
                    # 解析每個設備的 MRRS 設定
                    for device in selected_devices:
                        if device.startswith("nvme"):
                            # 尋找該設備的最終 MRRS 設定
                            pattern = rf"{device}\s*\([^)]+\)\s*MRRS final:\s*([^\n]+)"
                            matches = re.findall(pattern, mrrs_content)
                            if matches:
                                final_mrrs = matches[-1].strip()
                                settings_data.append({
                                    'Category': 'MRRS',
                                    'Setting': 'MRRS Value',
                                    'Value': final_mrrs,
                                    'Device': device
                                })
                            else:
                                settings_data.append({
                                    'Category': 'MRRS',
                                    'Setting': 'MRRS Value',
                                    'Value': 'Not Set',
                                    'Device': device
                                })
            except Exception as e:
                logging.warning(f"Unable to read MRRS settings: {e}")
        
        # 6. mpstat Monitoring 設定
        mpstat_status = 'Enabled' if enable_mpstat else 'Disabled'
        mpstat_command = 'N/A'
        
        # 從日誌文件讀取實際使用的命令
        mpstat_log_path = os.path.join(test_folder_path, "mpstat_settings.txt")
        if enable_mpstat and os.path.exists(mpstat_log_path):
            try:
                with open(mpstat_log_path, 'r', encoding='utf-8') as f:
                    mpstat_content = f.read()
                    # 查找所有實際執行的命令（使用 ACTUAL_CMD 標記）
                    # 格式: ACTUAL_CMD: <command>
                    actual_cmd_pattern = r"ACTUAL_CMD:\s*(mpstat[^\n]+)"
                    command_matches = re.findall(actual_cmd_pattern, mpstat_content)
                    
                    if command_matches:
                        # 取得第一個實際執行的命令
                        mpstat_command = command_matches[0].strip()
                        # 如果有多個命令，顯示第一個並提示
                        if len(command_matches) > 1:
                            mpstat_command = f"{mpstat_command} (first of {len(command_matches)} commands, see log for all)"
                        logging.info(f"Found actual mpstat command in log: {mpstat_command}")
                    else:
                        # 如果沒有找到 ACTUAL_CMD，嘗試舊格式
                        old_pattern = r"Command executed for [^\n]+:\s*\n\s*(mpstat[^\n]+)"
                        old_matches = re.findall(old_pattern, mpstat_content)
                        if old_matches:
                            mpstat_command = old_matches[0].strip()
                            logging.info(f"Found mpstat command in old format: {mpstat_command}")
                        else:
                            # 如果沒有找到具體命令，嘗試讀取命令模板
                            template_match = re.search(r"Command Template:\s*([^\n]+)", mpstat_content)
                            if template_match:
                                mpstat_command = f"Template: {template_match.group(1).strip()} (actual commands in log)"
                                logging.info(f"Using mpstat command template: {mpstat_command}")
                            else:
                                mpstat_command = "See mpstat_settings.txt for actual commands"
            except Exception as e:
                logging.warning(f"Unable to read mpstat command from log: {e}")
                mpstat_command = "Command logged in mpstat_settings.txt"
        
        settings_data.append({
            'Category': 'mpstat Monitoring',
            'Setting': 'mpstat Monitoring',
            'Value': mpstat_status,
            'Device': 'N/A'
        })
        
        # 如果啟用，也記錄命令
        if enable_mpstat and mpstat_command != 'N/A':
            settings_data.append({
                'Category': 'mpstat Monitoring',
                'Setting': 'mpstat Command',
                'Value': mpstat_command,
                'Device': 'N/A'
            })
        
        # 7. I/O Polling 設定 - 從日誌文件讀取實際執行結果
        io_polling_log_path = os.path.join(test_folder_path, "io_polling_settings.txt")
        logging.info(f"Checking I/O Polling log file: {io_polling_log_path}, exists: {os.path.exists(io_polling_log_path)}")
        if os.path.exists(io_polling_log_path):
            try:
                with open(io_polling_log_path, 'r', encoding='utf-8') as f:
                    io_polling_content = f.read()
                    
                    for device in selected_devices:
                        if device.startswith("nvme"):
                            polling_status = "Not Configured"
                            error_details = ""
                            
                            # 查找該設備的 Result 行（最新的結果）
                            # 格式: [device] Result: SUCCESS/FAILED/WARNING/NOT SUPPORTED/SKIPPED
                            result_pattern = rf"\[{device}\].*?Result:\s*([^\n]+)"
                            result_matches = re.findall(result_pattern, io_polling_content)
                            
                            if result_matches:
                                # 取得最後一個結果（最新的）
                                last_result = result_matches[-1].strip()
                                
                                # 解析結果類型
                                if "SUCCESS" in last_result:
                                    # 提取成功信息，例如: SUCCESS - ENABLED (before: 0, after: 1)
                                    if "ENABLED" in last_result:
                                        polling_status = "Enabled (Success)"
                                    elif "DISABLED" in last_result:
                                        polling_status = "Disabled (Success)"
                                    else:
                                        polling_status = f"Success: {last_result}"
                                elif "FAILED" in last_result:
                                    # 提取失敗信息和錯誤詳情
                                    # 格式可能是: FAILED - Command execution failed (return code: X, error: ...)
                                    # 或: FAILED - ...
                                    polling_status = "Failed"
                                    
                                    # 嘗試提取錯誤訊息（多種可能格式）
                                    # 格式1: error: xxx
                                    error_match = re.search(r'error:\s*([^\)\n]+)', last_result, re.IGNORECASE)
                                    if error_match:
                                        error_details = error_match.group(1).strip()
                                        # 清理多餘的空白
                                        error_details = re.sub(r'\s+', ' ', error_details)
                                        if error_details:
                                            # 截斷過長的錯誤訊息（保留前100字符）
                                            if len(error_details) > 100:
                                                error_details = error_details[:100] + "..."
                                            polling_status = f"Failed: {error_details}"
                                    else:
                                        # 如果沒有找到 error:，嘗試提取整個 FAILED 後面的內容
                                        failed_match = re.search(r'FAILED\s*-\s*(.+)', last_result)
                                        if failed_match:
                                            error_details = failed_match.group(1).strip()
                                            if len(error_details) > 100:
                                                error_details = error_details[:100] + "..."
                                            polling_status = f"Failed: {error_details}"
                                elif "ERROR" in last_result:
                                    # 處理 ERROR 情況（驗證失敗等）
                                    polling_status = "Error"
                                    error_match = re.search(r'error:\s*([^\)\n]+)', last_result, re.IGNORECASE)
                                    if error_match:
                                        error_details = error_match.group(1).strip()
                                        error_details = re.sub(r'\s+', ' ', error_details)
                                        if error_details:
                                            if len(error_details) > 100:
                                                error_details = error_details[:100] + "..."
                                            polling_status = f"Error: {error_details}"
                                elif "NOT SUPPORTED" in last_result:
                                    polling_status = "Not Supported"
                                elif "WARNING" in last_result:
                                    polling_status = f"Warning: {last_result}"
                                elif "SKIPPED" in last_result:
                                    polling_status = "Skipped"
                                else:
                                    polling_status = last_result
                            
                            # 如果沒有找到 Result，嘗試查找狀態信息
                            if polling_status == "Not Configured":
                                # 查找初始狀態
                                status_pattern = rf"{device}:.*?status\s*=\s*([^\n\(]+)"
                                status_matches = re.findall(status_pattern, io_polling_content, re.IGNORECASE)
                                if status_matches:
                                    polling_status = status_matches[-1].strip()
                            
                            settings_data.append({
                                'Category': 'I/O Polling',
                                'Setting': 'I/O Polling Status',
                                'Value': polling_status,
                                'Device': device
                            })
                            
            except Exception as e:
                logging.warning(f"Unable to read I/O Polling settings: {e}")
                # 如果讀取失敗，至少記錄設備信息
                for device in selected_devices:
                    if device.startswith("nvme"):
                        settings_data.append({
                            'Category': 'I/O Polling',
                            'Setting': 'I/O Polling Status',
                            'Value': f'Error reading log: {str(e)[:50]}',
                            'Device': device
                        })
        else:
            # 即使日誌文件不存在，也記錄設備信息
            for device in selected_devices:
                if device.startswith("nvme"):
                    settings_data.append({
                        'Category': 'I/O Polling',
                        'Setting': 'I/O Polling Status',
                        'Value': 'Log file not found',
                        'Device': device
                    })
        
        logging.info(f"Collected precondition settings data count: {len(settings_data)}")
        
        # 創建 DataFrame
        if settings_data:
            df = pd.DataFrame(settings_data)
            logging.info(f"Preparing to write precondition settings data, total {len(df)} records")
            logging.debug(f"Precondition settings data content:\n{df.to_string()}")
            
            # 寫入 Excel
            file_exists = os.path.exists(excel_filename)
            logging.info(f"Excel file exists: {file_exists}, path: {excel_filename}")
            
            try:
                # 如果文件存在，先確保文件完全關閉（給之前的操作一點時間完成）
                import time
                if file_exists:
                    time.sleep(0.2)  # 短暫等待，確保之前的 Excel writer 完全釋放文件
                
                # 使用 with 語句確保文件正確關閉
                # 使用 mode='a' 來追加 sheet，如果文件不存在則創建
                with pd.ExcelWriter(excel_filename, engine='openpyxl', mode='a' if file_exists else 'w', 
                                   if_sheet_exists='replace' if file_exists else None) as writer:
                    df.to_excel(writer, sheet_name='Precondition Settings', index=False)
                    # writer 會在使用 with 語句結束時自動保存和關閉
                
                # 驗證文件是否成功寫入
                if os.path.exists(excel_filename):
                    # 短暫等待確保文件寫入完成
                    time.sleep(0.1)
                    # 嘗試讀取以驗證
                    try:
                        verify_df = pd.read_excel(excel_filename, sheet_name='Precondition Settings', engine='openpyxl')
                        logging.info(f"Verification successful: Precondition Settings sheet contains {len(verify_df)} records")
                    except Exception as e:
                        logging.warning(f"Unable to verify if sheet was successfully written: {e}")
                
                print(f"✅ Precondition settings written to Excel file 'Precondition Settings' sheet")
                logging.info(f"Precondition settings written to Excel: {excel_filename}")
                return True
            except Exception as e:
                logging.error(f"Error writing to Excel: {e}")
                import traceback
                logging.error(traceback.format_exc())
                raise
        else:
            print("⚠️ No precondition settings data to write")
            logging.warning("No precondition settings data to write, settings_data is empty")
            return False
            
    except ImportError:
        print("⚠️ Missing pandas or openpyxl, cannot create Precondition Settings sheet")
        return False
    except Exception as e:
        print(f"❌ Error creating Precondition Settings sheet: {e}")
        logging.error(f"Error creating Precondition Settings sheet: {e}")
        return False
