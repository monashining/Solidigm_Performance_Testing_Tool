#!/usr/bin/env python3

import os
import sys
import re
import json
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Border, Side
from datetime import datetime

# ✅ 讓 script 可以跨平台使用相對路徑
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, project_root)
from utils.file_utils import find_latest_test_folder, get_spec_json_path_by_product, find_latest_file

# ✅ 自動設定根目錄與 Spec 資料夾路徑
base_folder = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
spec_folder = os.path.join(base_folder, "spec_reference")
family_mapping_file = os.path.join(spec_folder, "family_mapping.json")

# ---------- 比對 & 分析 ----------
def analyze_results(file_path, spec_json_path):
    """
    分析測試結果檔案（支援 CSV 和 Excel 格式）
    """
    try:
        # 檢查檔案類型並讀取
        if file_path.endswith('.xlsx'):
            # 讀取 Excel 檔案的 Performance sheet
            try:
                df = pd.read_excel(file_path, sheet_name='Performance')
                print(f"✅ 成功讀取 Excel 檔案: {file_path}")
            except Exception as excel_e:
                print(f"⚠️ 無法讀取 Excel 檔案的 Performance sheet: {excel_e}")
                print(f"⚠️ 嘗試讀取第一個 sheet...")
                try:
                    df = pd.read_excel(file_path, sheet_name=0)
                    print(f"✅ 成功讀取 Excel 檔案的第一個 sheet")
                except Exception as e:
                    print(f"❌ 無法讀取 Excel 檔案: {e}")
                    return
        else:
            # 讀取 CSV 檔案
            df = pd.read_csv(file_path)
            print(f"✅ 成功讀取 CSV 檔案: {file_path}")
    except Exception as e:
        print(f"❌ 無法讀取檔案: {e}")
        return

    try:
        with open(spec_json_path, "r") as f:
            spec_data = json.load(f)
    except Exception as e:
        print(f"❌ 無法讀取 SPEC JSON 檔案: {e}")
        return

    # 處理檔案名稱（支援 CSV 和 Excel）
    file_basename = os.path.basename(file_path)
    if file_path.endswith('.xlsx'):
        # 如果是 Excel 檔案，嘗試從檔案名稱推斷產品名稱
        product_name = file_basename.replace('_complete_results.xlsx', '')
        print(f"🔍 處理的 Excel 檔案名稱: {file_basename}")
        print(f"🔍 推斷的產品名稱: {product_name}")
    else:
        # CSV 檔案
        product_name = file_basename
        print(f"🔍 處理的 CSV 檔案名稱: {product_name}")
    family_key = product_name.split("-")[0] + "-" + product_name.split("-")[1]
    print(f"🔍 原始 family_key: {family_key}")
    if family_key.startswith("PS1010"):
        family_key = family_key.replace("PS1010", "P1010")
        print(f"🔍 修正後的 family_key: {family_key}")
    print(f"🔍 最終使用的 family_key: {family_key}")

    # 用正則表達式自動抓容量（支援 GB 和 TB）
    m_tb = re.search(r'(\d+(?:\.\d+)?)\s*TB', product_name, re.IGNORECASE)
    m_gb = re.search(r'(\d+(?:\.\d+)?)\s*GB', product_name, re.IGNORECASE)
    
    if m_tb:
        capacity_value = float(m_tb.group(1))
        capacity = f"{capacity_value:.2f}TB"
        capacity_in_gb = capacity_value * 1024
        print(f"📌 判斷出的容量名稱為: {capacity}")
    elif m_gb:
        capacity_value = float(m_gb.group(1))
        capacity = f"{capacity_value:.0f}GB"
        capacity_in_gb = capacity_value
        print(f"📌 判斷出的容量名稱為: {capacity}")
    else:
        print(f"❌ 找不到容量資訊，請確認檔名格式包含 'xxGB' 或 'xx.xxTB'")
        return

    def parse_capacity_string(cap_str):
        """將容量字串轉換為 GB 數值（統一單位）"""
        cap_str = cap_str.strip().upper()
        if 'TB' in cap_str:
            value = float(cap_str.replace("TB", "").strip())
            return value * 1024  # 轉換為 GB
        elif 'GB' in cap_str:
            value = float(cap_str.replace("GB", "").strip())
            return value
        else:
            # 如果沒有單位，假設為 GB
            return float(cap_str)

    capacity_index = -1
    
    # 嘗試模糊匹配 family_key
    matched_family_key = None
    if family_key in spec_data:
        matched_family_key = family_key
        print(f"✅ 精確匹配到 Spec 型號: {matched_family_key}")
    else:
        # 嘗試模糊匹配（例如 P1010-E3S -> P1010-E3）
        possible_keys = []
        
        # 如果 family_key 以 S 結尾，嘗試移除 S
        if family_key.endswith('S'):
            possible_keys.append(family_key[:-1])
        
        # 嘗試其他變體（例如移除最後一個部分）
        parts = family_key.split('-')
        if len(parts) >= 2:
            # 嘗試前兩部分
            possible_keys.append(f"{parts[0]}-{parts[1]}")
            # 如果第二部分以 S 結尾，嘗試移除 S
            if parts[1].endswith('S'):
                possible_keys.append(f"{parts[0]}-{parts[1][:-1]}")
        
        # 在所有可能的 key 中查找
        for key in possible_keys:
            if key in spec_data:
                matched_family_key = key
                print(f"✅ 模糊匹配到 Spec 型號: {family_key} -> {matched_family_key}")
                break
    
    if not matched_family_key:
        print(f"❌ 找不到型號 {family_key} 的 spec")
        print(f"🔍 可用的 spec keys: {list(spec_data.keys())}")
        return
    
    # 使用匹配到的 family_key 查找容量
    if matched_family_key in spec_data:
        available_caps = spec_data[matched_family_key]["Capacity"]
        # 將所有容量統一轉換為 GB 進行比對
        cap_diffs = [abs(parse_capacity_string(c) - capacity_in_gb) for c in available_caps]
        min_diff = min(cap_diffs)
        # 對於 GB 級別的容量，誤差容忍度改為 50GB；對於 TB 級別，保持 0.5TB (512GB)
        tolerance = 50 if capacity_in_gb < 1000 else 512
        if min_diff <= tolerance:
            capacity_index = cap_diffs.index(min_diff)
            print(f"📌 自動對應容量: {available_caps[capacity_index]}")
        else:
            print(f"❌ 找不到接近 {capacity} 的容量（誤差 > {tolerance}GB）")
            return
    else:
        print(f"❌ 找不到型號 {matched_family_key} 的 spec")
        return
    
    # 更新 family_key 為匹配到的值，後續使用
    family_key = matched_family_key

    def check_pass(row):
        # 名稱對應表，請依實際測項補齊
        name_map = {
            "128KB_Sec_Read": "128KB Seq Read (MB/s)",
            "128KB_Seq_Read": "128KB Seq Read (MB/s)",
            "128KB_Sec_Write": "128KB Seq Write (MB/s)",
            "128KB_Seq_Write": "128KB Seq Write (MB/s)",
            "32KB_Random_Read": "32KB Random Read (IOPS)",
            "32KB_Random_Write": "32KB Random Write (IOPS)",
            "32KB_RandRW_70R_30W": "32KB Random Mixed 70/30 RR/RW (IOPS)",
            "16KB_Random_Read": "16KB Random Read (IOPS)",
            "16KB_Random_Write": "16KB Random Write (IOPS)",
            "16KB_RandRW_70R_30W": "16KB Random Mixed 70/30 RR/RW (IOPS)",
            "4KB_Random_Read": "4KB Random Read (IOPS)",
            "4KB_Random_Write": "4KB Random Write (IOPS)",
            "4KB_RandRW_70R_30W": "4KB Random Mixed 70/30 RR/RW (IOPS)",
            "8KB_Random_Read": "8KB Random Read (IOPS)",
            "8KB_Random_Write": "8KB Random Write (IOPS)",
            "8KB_RandRW_70R_30W": "8KB Random Mixed 70/30 RR/RW (IOPS)",
        }
        name = row["Test Name"]
        
        # 檢查是否為 prefill_only test case
        # 優先檢查測試名稱是否包含 "Prefill" 或 "prefill"
        is_prefill_test = "prefill" in name.lower() or "Prefill" in name
        
        # 檢查 Bandwidth 和 IOPS 是否明確標記為 "Prefill Only"
        bandwidth_str = str(row.get("Bandwidth", ""))
        iops_str = str(row.get("IOPS", ""))
        is_explicit_prefill = (bandwidth_str == "Prefill Only" or iops_str == "Prefill Only")
        
        # 對於 random 測試（IOPS 測試），Bandwidth 可能為空是正常的
        # 只有在以下情況才標記為 Prefill Only：
        # 1. 測試名稱包含 prefill
        # 2. Bandwidth 和 IOPS 都明確標記為 "Prefill Only"
        # 3. Bandwidth 和 IOPS 都為空或無效（且不是 random 測試）
        is_random_test = "Random" in name or "random" in name.lower()
        
        if is_prefill_test or is_explicit_prefill:
            return pd.Series(["Prefill Only", "GRAY", "N/A", "N/A"])
        
        # 對於 random 測試，如果 IOPS 有值，即使 Bandwidth 為空也不應該標記為 Prefill Only
        if is_random_test:
            # 檢查 IOPS 是否有有效值
            total_iops = row.get("Total IOPS", 0)
            read_iops = row.get("Read IOPS", 0)
            write_iops = row.get("Write IOPS", 0)
            has_valid_iops = (total_iops and total_iops > 0) or (read_iops and read_iops > 0) or (write_iops and write_iops > 0)
            
            # 如果 random 測試有有效的 IOPS，即使 Bandwidth 為空也繼續處理
            if has_valid_iops:
                pass  # 繼續處理，不返回 Prefill Only
            elif (bandwidth_str.strip() == "" or bandwidth_str == "nan") and (iops_str.strip() == "" or iops_str == "nan" or iops_str == "0"):
                # 如果 Bandwidth 和 IOPS 都為空，才標記為 Prefill Only
                return pd.Series(["Prefill Only", "GRAY", "N/A", "N/A"])
        else:
            # 對於非 random 測試，如果 Bandwidth 和 IOPS 都為空，標記為 Prefill Only
            if ((bandwidth_str.strip() == "" or bandwidth_str == "nan") and 
                (iops_str.strip() == "" or iops_str == "nan" or iops_str == "0")):
                return pd.Series(["Prefill Only", "GRAY", "N/A", "N/A"])
        
        if name in name_map:
            name = name_map[name]
            print(f"🔍 測試名稱對應: {row['Test Name']} -> {name}")
        else:
            print(f"⚠️ 找不到對應: {row['Test Name']}")
        
        # 優先使用 Total IOPS，如果沒有則使用 Read IOPS 或 Write IOPS
        total_iops = row.get("Total IOPS", 0)
        read_iops = row.get("Read IOPS", 0)
        write_iops = row.get("Write IOPS", 0)
        
        # 選擇有效的 IOPS 值
        if total_iops and total_iops > 0:
            iops = total_iops
        elif read_iops and read_iops > 0:
            iops = read_iops
        elif write_iops and write_iops > 0:
            iops = write_iops
        else:
            iops = 0
            
        spec_percent = None
        if name in spec_data[family_key]:
            print(f"✅ 找到 spec: {name}")
            spec_val = spec_data[family_key][name][capacity_index]
            
            if "MB/s" in name:
                # 解析 Bandwidth 欄位，若來源是 MiB/s 但標示為 MB/s，需換算
                bandwidth_str = str(row["Bandwidth"])
                if bandwidth_str == "Prefill Only":
                    return pd.Series(["Prefill Only", "GRAY", "N/A", "N/A"])
                
                # 處理 Bandwidth 為空的情況
                if bandwidth_str.strip() == "" or bandwidth_str == "nan":
                    return pd.Series(["N/A", "GRAY", f"{spec_val} (MB/s)", "N/A"])
                
                try:
                    actual_val = float(bandwidth_str.replace("MB/s", "").strip())
                    actual = actual_val
                    unit = "MB/s"
                except (ValueError, TypeError):
                    return pd.Series(["N/A", "GRAY", f"{spec_val} (MB/s)", "N/A"])
            else:
                iops_str = str(iops)
                if iops_str == "Prefill Only" or iops_str == "0" or iops_str == "":
                    return pd.Series(["Prefill Only", "GRAY", "N/A", "N/A"])
                actual = float(iops)
                unit = "IOPS"
            
            # 檢查數值有效性
            if spec_val == 0 or actual == 0 or not isinstance(actual, (int, float)) or not isinstance(spec_val, (int, float)):
                return pd.Series(["N/A", "GRAY", f"{spec_val} ({unit})", "N/A"])
            
            # 計算 90%、100%、110% 和 120% 的邊界
            lower_bound = spec_val * 0.9
            lower_bound_pass = spec_val * 1.0  # 100% 下限
            upper_bound_pass = spec_val * 1.1  # 110% 上限
            upper_bound_excessive = spec_val * 1.2  # 120% 上限
            
            if actual >= lower_bound and actual < lower_bound_pass:
                # 90% ~ 100% 範圍內顯示為黃色 +-10% PASS
                result = "+-10% PASS"
                color = "YELLOW"
            elif actual >= lower_bound_pass and actual <= upper_bound_pass:
                # 100% ~ 110% 範圍內顯示為綠色 PASS
                result = "PASS"
                color = "GREEN"
            elif actual > upper_bound_pass and actual <= upper_bound_excessive:
                # 110% ~ 120% 範圍內顯示為黃色 +-10% PASS
                result = "+-10% PASS"
                color = "YELLOW"
            elif actual > upper_bound_excessive:
                # 超過 120%，性能過高，顯示為橘色 EXCESSIVE
                result = "EXCESSIVE"
                color = "ORANGE"
            else:
                # 低於 90%，性能不足，顯示為紅色
                result = "FAIL"
                color = "RED"
            
            # 安全計算百分比
            try:
                percent_diff = (actual / spec_val - 1) * 100
                spec_percent = f"{percent_diff:+.1f}%"
            except (ZeroDivisionError, ValueError, TypeError):
                spec_percent = "N/A"
            
            return pd.Series([result, color, f"{spec_val} ({unit})", spec_percent])
        else:
            print(f"❌ 找不到 spec: {name} in {family_key}")
            print(f"🔍 可用的 spec keys: {list(spec_data[family_key].keys())}")
            return pd.Series(["N/A", "GRAY", None, None])

    df[["Result", "Color", "Spec Value", "Spec %"]] = df.apply(lambda row: check_pass(row), axis=1)
    
    # 重新命名欄位標題，讓它們更清楚
    column_rename_map = {
        "Result": "Test Result",
        "Spec Value": "Spec Value", 
        "Spec %": "Performance vs Target"
    }
    df = df.rename(columns=column_rename_map)

    # 直接在現有 Excel 檔案中添加分析結果
    if file_path.endswith('.xlsx'):
        # 如果是 Excel 檔案，直接在原檔案中添加分析結果
        print(f"📝 將在現有 Excel 檔案中添加分析結果: {file_path}")
        
        # 讀取現有 Excel 檔案
        from openpyxl import load_workbook
        wb = load_workbook(file_path)
        
        # 檢查是否已有 Performance sheet
        if 'Performance' in wb.sheetnames:
            # 更新現有的 Performance sheet
            ws = wb['Performance']
            
            # 清除現有內容（保留標題行）
            for row in range(ws.max_row, 1, -1):
                ws.delete_rows(row)
            
            # 寫入標題行
            headers = list(df.drop(columns=["Color"]).columns)
            for col_idx, header in enumerate(headers, start=1):
                cell = ws.cell(row=1, column=col_idx, value=header)
                # 設定粗體和邊框
                cell.font = Font(bold=True)
                cell.border = Border(
                    left=Side(style='thin'),
                    right=Side(style='thin'),
                    top=Side(style='thin'),
                    bottom=Side(style='thin')
                )
            
            # 寫入新的數據（包含分析結果）
            for idx, row_data in enumerate(df.drop(columns=["Color"]).values, start=2):
                for col_idx, value in enumerate(row_data, start=1):
                    ws.cell(row=idx, column=col_idx, value=value)
            
            print(f"✅ 已更新現有 Excel 檔案的 Performance sheet")
        else:
            # 如果沒有 Performance sheet，創建新的
            ws = wb.create_sheet('Performance')
            
            # 寫入標題行
            headers = list(df.drop(columns=["Color"]).columns)
            for col_idx, header in enumerate(headers, start=1):
                cell = ws.cell(row=1, column=col_idx, value=header)
                # 設定粗體和邊框
                cell.font = Font(bold=True)
                cell.border = Border(
                    left=Side(style='thin'),
                    right=Side(style='thin'),
                    top=Side(style='thin'),
                    bottom=Side(style='thin')
                )
            
            # 寫入數據
            for idx, row_data in enumerate(df.drop(columns=["Color"]).values, start=2):
                for col_idx, value in enumerate(row_data, start=1):
                    ws.cell(row=idx, column=col_idx, value=value)
            
            print(f"✅ 已在現有 Excel 檔案中創建 Performance sheet")
        
        # 保存檔案
        wb.save(file_path)
        perf_output_path = file_path
        
    else:
        # 如果是 CSV 檔案，建立 Excel 分析報告
        if '_fio_summary_results.csv' in file_path:
            perf_output_path = file_path.replace("_fio_summary_results.csv", "_analyzed.xlsx")
        elif '_Bandwidth_summary_results.csv' in file_path:
            perf_output_path = file_path.replace("_Bandwidth_summary_results.csv", "_analyzed.xlsx")
        else:
            # 其他 CSV 檔案，替換為 _analyzed.xlsx
            perf_output_path = file_path.replace(".csv", "_analyzed.xlsx")
        
        print(f"📝 CSV 檔案分析報告將儲存到: {perf_output_path}")
        df.drop(columns=["Color"]).to_excel(perf_output_path, index=False, sheet_name="Performance")

    # 嘗試自動尋找延遲報表
    if file_path.endswith('.xlsx'):
        # 如果是 Excel 檔案，嘗試從同一個 Excel 檔案讀取 Latency sheet
        try:
            latency_df = pd.read_excel(file_path, sheet_name='Latency')
            # 直接在現有 Excel 檔案中更新或創建 Latency sheet
            if 'Latency' in wb.sheetnames:
                # 更新現有的 Latency sheet
                ws_latency = wb['Latency']
                # 清除現有內容
                for row in range(ws_latency.max_row, 0, -1):
                    ws_latency.delete_rows(row)
                # 寫入新數據
                for idx, row_data in enumerate(latency_df.values, start=1):
                    for col_idx, value in enumerate(row_data, start=1):
                        ws_latency.cell(row=idx, column=col_idx, value=value)
            else:
                # 創建新的 Latency sheet
                ws_latency = wb.create_sheet('Latency')
                # 寫入標題行
                headers = list(latency_df.columns)
                for col_idx, header in enumerate(headers, start=1):
                    ws_latency.cell(row=1, column=col_idx, value=header)
                # 寫入數據
                for idx, row_data in enumerate(latency_df.values, start=2):
                    for col_idx, value in enumerate(row_data, start=1):
                        ws_latency.cell(row=idx, column=col_idx, value=value)
            
            print(f"✅ 已在現有 Excel 檔案中更新/創建 Latency sheet")
            # 保存檔案
            wb.save(file_path)
            
        except Exception as e:
            # 如果沒有 Latency sheet，嘗試尋找獨立的延遲 CSV 檔案
            print(f"⚠️ 無法讀取 Latency sheet: {e}")
            latency_csv = file_path.replace("_complete_results.xlsx", "_latency_summary.csv")
            if os.path.exists(latency_csv):
                try:
                    latency_df = pd.read_csv(latency_csv)
                    # 在現有 Excel 檔案中創建 Latency sheet
                    ws_latency = wb.create_sheet('Latency')
                    # 寫入標題行
                    headers = list(latency_df.columns)
                    for col_idx, header in enumerate(headers, start=1):
                        ws_latency.cell(row=1, column=col_idx, value=header)
                    # 寫入數據
                    for idx, row_data in enumerate(latency_df.values, start=2):
                        for col_idx, value in enumerate(row_data, start=1):
                            ws_latency.cell(row=idx, column=col_idx, value=value)
                    
                    print(f"✅ 已在現有 Excel 檔案中創建 Latency sheet")
                    # 保存檔案
                    wb.save(file_path)
                except Exception as csv_e:
                    print(f"⚠️ 無法讀取延遲 CSV 檔案: {csv_e}")
                    print(f"⚠️ 找不到延遲報表，僅匯出效能結果。")
            else:
                print(f"⚠️ 找不到延遲報表，僅匯出效能結果。")
    else:
        # 如果是 CSV 檔案，尋找延遲 CSV 檔案
        latency_csv = file_path.replace("_fio_summary_results.csv", "_latency_summary.csv")
        if os.path.exists(latency_csv):
            try:
                latency_df = pd.read_csv(latency_csv)
                with pd.ExcelWriter(perf_output_path, engine="openpyxl", mode='a') as writer:
                    latency_df.to_excel(writer, sheet_name="Latency", index=False)
                print(f"✅ 已合併延遲報表到 {perf_output_path}")
            except Exception as e:
                print(f"⚠️ 無法讀取延遲 CSV 檔案: {e}")
                print(f"⚠️ 找不到延遲報表，僅匯出效能結果。")
        else:
            print(f"⚠️ 找不到延遲報表 {latency_csv}，僅匯出效能結果。")

    # 加色（直接在現有 Excel 檔案中處理）
    if file_path.endswith('.xlsx'):
        # 如果處理的是 Excel 檔案，直接在現有檔案中加色
        ws = wb["Performance"]
        fill_colors = {
            "GREEN": PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"),
            "RED": PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid"),
            "YELLOW": PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid"),
            "ORANGE": PatternFill(start_color="FFB366", end_color="FFB366", fill_type="solid"),
            "GRAY": PatternFill(start_color="DDDDDD", end_color="DDDDDD", fill_type="solid")
        }
        for row in range(2, ws.max_row + 1):
            color = df.loc[row - 2, "Color"]
            if color in fill_colors:
                for col in range(1, ws.max_column + 1):
                    ws.cell(row=row, column=col).fill = fill_colors[color]
        
        # 保存檔案
        wb.save(file_path)
        print(f"✅ 分析結果已添加到現有 Excel 檔案: {file_path}")
    else:
        # 如果處理的是 CSV 檔案，在新建的 Excel 檔案中加色
        wb = load_workbook(perf_output_path)
        ws = wb["Performance"]
        
        # 為標題行設定粗體和邊框
        for col_idx in range(1, ws.max_column + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = Font(bold=True)
            cell.border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
        
        fill_colors = {
            "GREEN": PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid"),
            "RED": PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid"),
            "YELLOW": PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid"),
            "ORANGE": PatternFill(start_color="FFB366", end_color="FFB366", fill_type="solid"),
            "GRAY": PatternFill(start_color="DDDDDD", end_color="DDDDDD", fill_type="solid")
        }
        for row in range(2, ws.max_row + 1):
            color = df.loc[row - 2, "Color"]
            if color in fill_colors:
                for col in range(1, ws.max_column + 1):
                    ws.cell(row=row, column=col).fill = fill_colors[color]
        wb.save(perf_output_path)
        print(f"✅ 分析報告已儲存到: {perf_output_path}")

# ---------- 主流程 ----------
def main():
    results_dir = os.path.join(base_folder, "results")  # 使用絕對路徑
    
    # 使用 find_latest_test_folder 來選擇要分析的資料夾
    selected_folder = find_latest_test_folder()
    if not selected_folder:
        return
        
    # 優先尋找 Excel 檔案，如果沒有則尋找 CSV 檔案
    perf_file = (
        find_latest_file(selected_folder, '_complete_results.xlsx') or
        find_latest_file(selected_folder, '_Bandwidth_summary_results.xlsx') or
        find_latest_file(selected_folder, '_fio_summary_results.csv') or
        find_latest_file(selected_folder, '_Bandwidth_summary_results.csv')
    )
    
    if not perf_file:
        print("❌ 找不到效能結果檔案")
        return
    
    print(f"📁 找到效能結果檔案: {perf_file}")
    
    # 取得對應的 spec JSON 檔案路徑
    if perf_file.endswith('.xlsx'):
        # Excel 檔案，從檔案名稱推斷產品名稱
        if '_complete_results.xlsx' in perf_file:
            product_name = os.path.basename(perf_file).replace('_complete_results.xlsx', '')
        elif '_Bandwidth_summary_results.xlsx' in perf_file:
            product_name = os.path.basename(perf_file).replace('_Bandwidth_summary_results.xlsx', '')
        else:
            product_name = os.path.basename(perf_file).replace('.xlsx', '')
    else:
        # CSV 檔案，從檔案名稱推斷產品名稱
        if '_fio_summary_results.csv' in perf_file:
            product_name = os.path.basename(perf_file).split('_fio_summary_results.csv')[0]
        elif '_Bandwidth_summary_results.csv' in perf_file:
            product_name = os.path.basename(perf_file).split('_Bandwidth_summary_results.csv')[0]
        else:
            product_name = os.path.basename(perf_file).split('.csv')[0]
    
    print(f"🔍 提取的產品名稱: {product_name}")
    
    spec_json_path = get_spec_json_path_by_product(product_name)
    if not spec_json_path:
        return
        
    # 分析效能結果
    analyze_results(perf_file, spec_json_path)
    
    # 如果有延遲結果，也進行分析
    if perf_file.endswith('.xlsx'):
        # 檢查 Excel 檔案是否有 Latency sheet
        try:
            latency_df = pd.read_excel(perf_file, sheet_name='Latency')
            print(f"✅ 找到延遲結果：Excel 檔案的 Latency sheet")
            # 這裡可以添加延遲結果的分析邏輯
        except:
            # 嘗試尋找獨立的延遲 CSV 檔案
            latency_csv = (
                find_latest_file(selected_folder, '_latency_summary.csv') or
                find_latest_file(selected_folder, '_Latency_summary_results.csv')
            )
            if latency_csv:
                print(f"✅ 找到延遲結果：{latency_csv}")
                # 這裡可以添加延遲結果的分析邏輯
            else:
                print("⚠️ 找不到延遲結果")
    else:
        # CSV 檔案，尋找延遲 CSV 檔案
        latency_csv = (
            find_latest_file(selected_folder, '_latency_summary.csv') or
            find_latest_file(selected_folder, '_Latency_summary_results.csv')
        )
        if latency_csv:
            print(f"✅ 找到延遲結果：{latency_csv}")
            # 這裡可以添加延遲結果的分析邏輯
        else:
            print("⚠️ 找不到延遲結果")

if __name__ == "__main__":
    main()
