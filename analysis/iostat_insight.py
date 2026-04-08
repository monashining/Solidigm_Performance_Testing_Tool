#!/usr/bin/env python3
"""
IOStat Insight - 分析 iostat 監控結果並生成 Excel 報告

此腳本會掃描測試結果資料夾中的所有 iostat 輸出文件，
解析並整理成結構化的 Excel 報告。
"""

import os
import sys
import re
import glob
import json
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Border, Side, Alignment
from openpyxl.utils import get_column_letter
from datetime import datetime

# 讓 script 可以跨平台使用相對路徑
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, project_root)
from utils.file_utils import find_latest_test_folder, get_spec_json_path_by_product, get_spec_value

# 自動設定根目錄
base_folder = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
results_dir = os.path.join(base_folder, "results")

# 常量配置
EXPECTED_HEADERS = ['Device', 'r/s', 'w/s', 'rMB/s', 'wMB/s', 'rrqm/s', 'wrqm/s', 
                    '%rrqm', '%wrqm', 'r_await', 'w_await', 'aqu-sz', 'rareq-sz', 
                    'wareq-sz', 'svctm', '%util']

# 合理的延遲範圍（微秒）
REASONABLE_LATENCY = {
    4: 200,
    8: 300,
    128: 1000
}

# PCIe 理論頻寬（每通道，GB/s）
PCIE_BW_PER_LANE_GBPS = {
    3: 0.985,
    4: 1.969,
    5: 3.938
}

# 診斷閾值
UTIL_THRESHOLD_LOW = 50
UTIL_THRESHOLD_MEDIUM = 80
UTIL_THRESHOLD_HIGH = 95
QUEUE_DEPTH_WARNING = 32
QUEUE_DEPTH_CRITICAL = 64
STD_PERCENTAGE_THRESHOLD = 10
SPEC_TOLERANCE = 0.95  # 允許 5% 誤差
STEADY_STATE_RATIO = 0.2  # 最後 20% 作為穩態
MIN_STEADY_STATE_POINTS = 10


def parse_iostat_file(file_path):
    """
    解析 iostat 輸出文件
    
    iostat -x -d -m 1 的輸出格式：
    Linux X.X.X (hostname)  MM/DD/YYYY  _HH:MM:SS_  
    avg-cpu:  %user   %nice %system %iowait  %steal   %idle
    Device            r/s     w/s     rMB/s     wMB/s   rrqm/s   wrqm/s  %rrqm  %wrqm r_await w_await aqu-sz rareq-sz wareq-sz  svctm  %util
    nvme0n1      0.00   0.00    0.00    0.00     0.00     0.00   0.00   0.00    0.00    0.00    0.00     0.00     0.00   0.00   0.00
    
    Returns:
        list: 包含所有時間點的數據字典列表
    """
    data_points = []
    
    try:
        # 使用迭代器逐行讀取，避免一次性載入整個文件到記憶體
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            # 使用全局常量
            expected_headers = EXPECTED_HEADERS
            
            headers = None
            in_data_section = False
            timestamp = None
            
            for line_num, line in enumerate(f, 1):
                original_line = line
                line = line.strip()
                
                if not line:
                    in_data_section = False
                    continue
                
                # 檢查時間戳（某些版本的 iostat 會在每組數據前輸出時間）
                time_match = re.search(r'(\d{2}:\d{2}:\d{2})', line)
                if time_match:
                    timestamp = time_match.group(1)
                
                # 跳過系統信息行
                if any(keyword in line for keyword in ['Linux', 'avg-cpu', 'Time:']):
                    continue
                
                # 查找標題行
                if 'Device' in line and ('r/s' in line or 'rrqm/s' in line or 'rMB/s' in line):
                    # 解析標題行
                    # 標題可能是固定寬度或空格分隔
                    headers = line.split()
                    
                    # 驗證標題是否合理
                    if len(headers) < 5:
                        # 如果解析失敗，使用預期標題
                        headers = expected_headers
                    else:
                        # 確保第一個是 Device
                        if headers[0] != 'Device':
                            headers.insert(0, 'Device')
                    
                    in_data_section = True
                    continue
                
                # 解析數據行
                if in_data_section and headers:
                    # 跳過空行或標題行
                    if not line or 'Device' in line:
                        continue
                    
                    # 解析數據行（按空格分割）
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    
                    device = parts[0]
                    
                    # 跳過無效行
                    if device.lower() in ['avg', 'average', '']:
                        continue
                    
                    # 如果設備名稱是純數字且有很多欄位，可能是平均值行
                    if device.replace('.', '').isdigit() and len(parts) > 10:
                        continue
                    
                    # 創建數據字典
                    data_dict = {
                        'Device': device,
                        'Timestamp': timestamp,
                        'Row_Number': line_num
                    }
                    
                    # 解析數值欄位
                    if len(headers) > 1:
                        for i, header in enumerate(headers[1:], 1):  # 跳過 Device
                            if i < len(parts):
                                value_str = parts[i]
                                try:
                                    # 嘗試轉換為浮點數
                                    value = float(value_str)
                                    data_dict[header] = value
                                except (ValueError, TypeError):
                                    # 如果轉換失敗，保留原始字串
                                    data_dict[header] = value_str
                            else:
                                data_dict[header] = None
                    
                    # 添加文件信息
                    data_dict['Source_File'] = os.path.basename(file_path)
                    data_dict['File_Path'] = file_path
                    
                    data_points.append(data_dict)
    
    except Exception as e:
        print(f"[WARNING] 解析文件 {file_path} 時發生錯誤: {e}")
        import traceback
        traceback.print_exc()
    
    return data_points


def find_iostat_files(test_folder):
    """
    在測試結果資料夾中查找所有 iostat 輸出文件
    
    Returns:
        list: iostat 文件路徑列表（排除 settings 文件）
    """
    iostat_files = []
    
    # 查找所有 iostat 相關的資料夾和文件
    patterns = [
        "**/*_iostat_log/iostat_*.txt",
        "**/iostat_*.txt",
        "**/*iostat*.txt"
    ]
    
    for pattern in patterns:
        files = glob.glob(os.path.join(test_folder, pattern), recursive=True)
        iostat_files.extend(files)
    
    # 過濾掉 settings 文件，只保留實際的數據文件
    iostat_files = [f for f in iostat_files if 'settings' not in os.path.basename(f).lower()]
    
    # 去重並排序
    iostat_files = sorted(list(set(iostat_files)))
    
    return iostat_files


def extract_test_info_from_path(file_path):
    """
    從文件路徑中提取測試信息
    
    路徑格式通常是：
    {device}_{test_name}_{stage_name}_iostat_log/iostat_{device}_{test_name}_{stage_name}.txt
    
    Returns:
        dict: 包含 device, test_name, stage_name 的字典
    """
    info = {
        'device': 'Unknown',
        'test_name': 'Unknown',
        'stage_name': 'Unknown'
    }
    
    # 從文件路徑中提取信息
    path_parts = file_path.split(os.sep)
    
    # 查找包含 iostat_log 的資料夾名稱
    for part in path_parts:
        if '_iostat_log' in part:
            # 格式：{device}_{test_name}_{stage_name}_iostat_log
            base_name = part.replace('_iostat_log', '')
            parts = base_name.split('_')
            if len(parts) >= 2:
                info['device'] = parts[0]
                if len(parts) >= 3:
                    info['test_name'] = parts[1]
                    if len(parts) >= 4:
                        info['stage_name'] = '_'.join(parts[2:])
                    else:
                        info['stage_name'] = 'Main_Test'
                else:
                    info['test_name'] = 'Unknown'
            break
    
    # 從文件名中提取信息（作為備用）
    filename = os.path.basename(file_path)
    if filename.startswith('iostat_'):
        # 格式：iostat_{device}_{test_name}_{stage_name}.txt
        name_parts = filename.replace('iostat_', '').replace('.txt', '').split('_')
        if len(name_parts) >= 2:
            info['device'] = name_parts[0]
            if len(name_parts) >= 3:
                info['test_name'] = name_parts[1]
                if len(name_parts) >= 4:
                    info['stage_name'] = '_'.join(name_parts[2:])
                else:
                    info['stage_name'] = 'Main_Test'
    
    return info


def load_test_cases_config(test_folder):
    """
    從 test_cases 資料夾載入測試配置
    
    Args:
        test_folder: 測試結果資料夾路徑
    
    Returns:
        dict: {product_model: {test_case_name: {bs, rw, iodepth, numjobs, ...}}}
    """
    test_cases_dir = os.path.join(base_folder, "test_cases")
    config_map = {}
    
    if not os.path.exists(test_cases_dir):
        return config_map
    
    # 從資料夾名稱提取產品型號（嘗試匹配）
    folder_name = os.path.basename(test_folder)
    
    # 查找所有 JSON 文件
    json_files = glob.glob(os.path.join(test_cases_dir, "*.json"))
    
    for json_file in json_files:
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                content = f.read()
                
                # 嘗試解析 JSON
                test_config = None
                try:
                    test_config = json.loads(content)
                except json.JSONDecodeError as json_err:
                    # 嘗試修復常見的 JSON 語法錯誤
                    print(f"   [WARNING] 讀取測試配置文件 {json_file} 時發現 JSON 語法錯誤，嘗試自動修復...")
                    print(f"      錯誤位置: line {json_err.lineno}, column {json_err.colno}")
                    print(f"      錯誤信息: {json_err.msg}")
                    
                    # 修復策略1: 移除尾隨逗號（在 } 或 ] 之前的逗號）
                    # 使用正則表達式移除尾隨逗號: "key": value, } -> "key": value }
                    # 匹配模式：逗號後跟可選空白字符，然後是 } 或 ]
                    fixed_content = re.sub(r',(\s*[}\]])', r'\1', content)
                    
                    # 修復策略1b: 處理多行尾隨逗號的情況（逗號在行尾，} 或 ] 在下一行）
                    # 匹配：行尾的逗號，後跟換行和空白，然後是 } 或 ]
                    fixed_content = re.sub(r',(\s*\n\s*[}\]])', r'\1', fixed_content)
                    
                    # 修復策略2: 如果文件為空或只有空白，跳過
                    if not fixed_content.strip():
                        print(f"   [WARNING] 文件 {json_file} 為空，跳過")
                        continue
                    
                    # 再次嘗試解析修復後的內容
                    try:
                        test_config = json.loads(fixed_content)
                        print(f"   [OK] 成功修復並讀取配置文件 {json_file}")
                    except json.JSONDecodeError as json_err2:
                        # 如果修復後仍然失敗，顯示詳細錯誤信息
                        print(f"   [WARNING] 自動修復失敗，無法讀取配置文件 {json_file}")
                        print(f"      修復後錯誤位置: line {json_err2.lineno}, column {json_err2.colno}")
                        print(f"      修復後錯誤信息: {json_err2.msg}")
                        # 嘗試顯示錯誤附近的內容
                        lines = fixed_content.split('\n')
                        if json_err2.lineno <= len(lines):
                            error_line = lines[json_err2.lineno - 1]
                            print(f"      問題行內容: {error_line[:200]}")  # 只顯示前200個字符
                        continue
                
                if test_config is None:
                    continue
            
            # 確保 test_config 是字典類型
            if not isinstance(test_config, dict):
                print(f"   [WARNING] 測試配置文件 {json_file} 格式不正確（不是字典格式）")
                continue
            
            # 遍歷所有產品型號
            for product_model, product_config in test_config.items():
                if product_model.startswith('_'):
                    continue
                
                if not isinstance(product_config, dict):
                    continue
                
                if 'test_cases' not in product_config:
                    continue
                
                # 建立測試案例映射
                if product_model not in config_map:
                    config_map[product_model] = {}
                
                for test_case in product_config.get('test_cases', []):
                    if not isinstance(test_case, dict):
                        continue
                    test_name = test_case.get('name', '')
                    if test_name:
                        config_map[product_model][test_name] = {
                            'bs': test_case.get('bs', ''),
                            'rw': test_case.get('rw', ''),
                            'iodepth': test_case.get('iodepth', 0),
                            'numjobs': test_case.get('numjobs', 0)
                        }
                
                # 也處理 precondition 中的配置
                if 'precondition' in product_config and isinstance(product_config['precondition'], dict):
                    for prefill_key, prefill_config in product_config['precondition'].items():
                        if not isinstance(prefill_config, dict):
                            continue
                        # 為 prefill 建立特殊的映射
                        prefill_name = prefill_key.replace('-', '_')
                        config_map[product_model][prefill_name] = {
                            'bs': prefill_config.get('bs', ''),
                            'rw': prefill_config.get('rw', ''),
                            'iodepth': prefill_config.get('iodepth', 0),
                            'numjobs': prefill_config.get('numjobs', 0)
                        }
        except FileNotFoundError:
            print(f"   [WARNING] 測試配置文件 {json_file} 不存在")
            continue
        except PermissionError:
            print(f"   [WARNING] 無法讀取測試配置文件 {json_file}（權限不足）")
            continue
        except Exception as e:
            print(f"   [WARNING] 讀取測試配置文件 {json_file} 失敗: {type(e).__name__}: {e}")
            continue
    
    return config_map


def find_matching_test_case(stage_name, test_name, config_map):
    """
    從配置中查找匹配的測試案例
    
    Args:
        stage_name: 階段名稱
        test_name: 測試名稱
        config_map: 測試配置映射
    
    Returns:
        dict: 匹配的測試配置，如果找不到則返回 None
    """
    # 嘗試多種匹配方式（按優先級排序）
    search_names = []
    
    # 1. 組合 test_name 和 stage_name（最優先）
    # 例如: test_name="4KB", stage_name="Random_Read" -> "4KB_Random_Read"
    if test_name and test_name != "Unknown" and stage_name and stage_name != "Unknown":
        combined = f"{test_name}_{stage_name}"
        search_names.append(combined)
        # 也嘗試不帶下劃線的組合
        search_names.append(f"{test_name}{stage_name}")
    
    # 2. 處理 Prefill 的特殊情況（優先級高）
    if "Prefill" in stage_name:
        # 例如: "4K_Random_Prefill_Random_Prefill" -> "Only_4K_Random_Prefill"
        # 提取 Block Size 和類型
        if "4K" in stage_name or "4k" in stage_name.lower():
            search_names.append("Only_4K_Random_Prefill")
            search_names.append("4KB-rnd-write")  # precondition key
        if "8K" in stage_name or "8k" in stage_name.lower():
            search_names.append("Only_8K_Random_Prefill")
            search_names.append("8KB-rnd-write")  # precondition key
        
        # 移除重複部分
        prefill_match = re.search(r'(.+?Prefill)', stage_name)
        if prefill_match:
            search_names.append(prefill_match.group(1))
    
    # 3. 處理 Sequential Prefill 和 2-loop
    if "Sequential" in stage_name or "Seq" in stage_name:
        if "Prefill" in stage_name:
            search_names.append("Sequential_Prefill")
        if "2-loop" in stage_name or "2_loop" in stage_name:
            search_names.append("2-loop_Sequential_Write")
    
    # 4. 直接使用 stage_name
    if stage_name and stage_name != "Unknown":
        search_names.append(stage_name)
    
    # 5. 使用 test_name
    if test_name and test_name != "Unknown":
        search_names.append(test_name)
    
    # 6. 從 stage_name 中提取可能的測試名稱
    if stage_name and stage_name != "Unknown":
        parts = stage_name.split('_')
        if len(parts) > 1:
            # 嘗試不同的組合（從長到短）
            for i in range(len(parts), 0, -1):
                candidate = '_'.join(parts[:i])
                if candidate not in search_names:
                    search_names.append(candidate)
    
    # 在所有產品配置中查找
    for product_model, test_cases in config_map.items():
        for search_name in search_names:
            # 精確匹配（優先）
            if search_name in test_cases:
                return test_cases[search_name]
        
        # 部分匹配（作為備選，但要更嚴格）
        for search_name in search_names:
            for tc_name, tc_config in test_cases.items():
                # 更嚴格的匹配：確保關鍵部分匹配
                search_lower = search_name.lower()
                tc_lower = tc_name.lower()
                
                # 如果 search_name 是 tc_name 的子串，或者相反
                if search_lower == tc_lower:
                    return tc_config
                # 如果包含關鍵字（Block Size 和類型）
                if len(search_lower) > 2 and search_lower in tc_lower:
                    # 檢查 Block Size 是否匹配
                    bs_match_search = re.search(r'(\d+)k', search_lower)
                    bs_match_tc = re.search(r'(\d+)k', tc_lower)
                    if bs_match_search and bs_match_tc:
                        if bs_match_search.group(1) == bs_match_tc.group(1):
                            return tc_config
    
    return None


def categorize_test_step(stage_name, test_name=None, test_config_map=None):
    """
    從 stage_name 或測試配置中提取測試分類信息
    
    Args:
        stage_name: 階段名稱
        test_name: 測試名稱（可選）
        test_config_map: 測試配置映射（可選）
    
    Returns:
        tuple: (Block_Size, Workload_Type, Direction, iodepth, numjobs)
    """
    bs = "Unknown"
    workload_type = "Unknown"
    direction = "Unknown"
    iodepth = None
    numjobs = None
    
    # 首先從 test_name 或 stage_name 提取 Block_Size（作為驗證基準）
    extracted_bs = None
    if test_name and test_name != "Unknown":
        bs_match = re.search(r'(\d+)K', test_name, re.IGNORECASE)
        if bs_match:
            extracted_bs = f"{bs_match.group(1)}K"
    
    if not extracted_bs and stage_name and stage_name != "Unknown":
        bs_match = re.search(r'(\d+)K', stage_name, re.IGNORECASE)
        if bs_match:
            extracted_bs = f"{bs_match.group(1)}K"
    
    # 嘗試從測試配置中獲取
    if test_config_map:
        matched_config = find_matching_test_case(stage_name, test_name, test_config_map)
        if matched_config:
            bs_raw = matched_config.get('bs', '')
            if bs_raw:
                # 轉換 "128k" -> "128K", "4k" -> "4K"
                bs_match = re.search(r'(\d+)k?', bs_raw, re.IGNORECASE)
                if bs_match:
                    config_bs = f"{bs_match.group(1)}K"
                    # 驗證：如果配置中的 Block_Size 與提取的不一致，使用提取的值
                    if extracted_bs and config_bs != extracted_bs:
                        print(f"   [WARNING] Block_Size 不匹配：配置={config_bs}, 提取={extracted_bs}, 使用提取值")
                        bs = extracted_bs
                    else:
                        bs = config_bs
            else:
                # 如果配置中沒有 bs，使用提取的值
                if extracted_bs:
                    bs = extracted_bs
            
            rw = matched_config.get('rw', '')
            if rw:
                if 'read' in rw.lower():
                    direction = "Read"
                elif 'write' in rw.lower():
                    direction = "Write"
                
                if 'rand' in rw.lower():
                    workload_type = "Random"
                elif 'seq' in rw.lower() or 'write' in rw.lower() or 'read' in rw.lower():
                    workload_type = "Sequential"
            
            iodepth = matched_config.get('iodepth')
            numjobs = matched_config.get('numjobs')
        else:
            # 如果匹配不到配置，使用提取的值
            if extracted_bs:
                bs = extracted_bs
    
    # 如果從配置中沒有獲取到，則從 stage_name 解析
    if bs == "Unknown" and stage_name and stage_name != "Unknown":
        bs_match = re.search(r'(\d+)K', stage_name, re.IGNORECASE)
        if bs_match:
            bs = f"{bs_match.group(1)}K"
    
    if workload_type == "Unknown" and stage_name and stage_name != "Unknown":
        if "Random" in stage_name or "rand" in stage_name.lower():
            workload_type = "Random"
        elif "Sequential" in stage_name or "Seq" in stage_name:
            workload_type = "Sequential"
    
    if direction == "Unknown" and stage_name and stage_name != "Unknown":
        if "Read" in stage_name or "read" in stage_name.lower():
            direction = "Read"
        elif "Write" in stage_name or "write" in stage_name.lower():
            direction = "Write"
        elif "Prefill" in stage_name:
            direction = "Write"  # Prefill 通常是寫入
    
    return bs, workload_type, direction, iodepth, numjobs


def create_kpi_report(summary_df):
    """
    將複雜的統計表轉換為直觀的 KPI 報告（測試案例主視圖）
    
    Args:
        summary_df: 完整的摘要統計 DataFrame
    
    Returns:
        DataFrame: 只包含關鍵性能指標的簡化視圖
    """
    if summary_df.empty:
        return pd.DataFrame()
    
    # 定義我們要顯示的核心 KPI 映射
    kpi_mapping = {
        'Device': 'Device',
        'test_name': 'Test Case',
        'stage_name': 'Stage',
        'Block_Size': 'BS',
        'Workload_Type': 'Type',
        'Direction': 'RW',
        'Pass_Status': 'Status',
        'rMB/s_steady_avg': 'Read BW (MB/s)',
        'wMB/s_steady_avg': 'Write BW (MB/s)',
        'r/s_steady_avg': 'Read IOPS',
        'w/s_steady_avg': 'Write IOPS',
        'r_await_steady_avg': 'R-Lat (us)',
        'w_await_steady_avg': 'W-Lat (us)',
        'aqu-sz_steady_avg': 'Queue Size',
        '%util_steady_avg': 'Util (%)',
        'Diagnostic_Insight': 'Insight'
    }
    
    # 只選取存在的欄位並重新命名
    existing_cols = [col for col in kpi_mapping.keys() if col in summary_df.columns]
    kpi_df = summary_df[existing_cols].copy()
    kpi_df = kpi_df.rename(columns={col: kpi_mapping[col] for col in existing_cols})
    
    # 格式化數值（保留小數點）
    numeric_cols = ['Read BW (MB/s)', 'Write BW (MB/s)', 'Read IOPS', 'Write IOPS', 
                   'R-Lat (us)', 'W-Lat (us)', 'Queue Size', 'Util (%)']
    for col in numeric_cols:
        if col in kpi_df.columns:
            kpi_df[col] = pd.to_numeric(kpi_df[col], errors='coerce')
            # 根據欄位類型決定小數位數
            if 'IOPS' in col:
                kpi_df[col] = kpi_df[col].round(0).astype('Int64')
            elif 'Lat' in col:
                kpi_df[col] = kpi_df[col].round(1)
            elif 'BW' in col:
                kpi_df[col] = kpi_df[col].round(1)
            elif 'Queue Size' in col or 'Util' in col:
                kpi_df[col] = kpi_df[col].round(1)
    
    return kpi_df


def create_executive_summary(summary_df):
    """
    創建 Executive Summary（每個 Test Case 最重要的結果）
    
    Args:
        summary_df: 完整的摘要統計 DataFrame
    
    Returns:
        DataFrame: Executive Summary 視圖
    """
    if summary_df.empty:
        return pd.DataFrame()
    
    # 為每個 test_name 選擇最重要的 stage（通常是正式測試，排除 Prefill）
    executive_data = []
    
    for test_name in summary_df['test_name'].unique():
        test_df = summary_df[summary_df['test_name'] == test_name].copy()
        
        # 優先選擇非 Prefill 的階段
        non_prefill = test_df[~test_df['stage_name'].str.contains('Prefill', case=False, na=False)]
        if not non_prefill.empty:
            # 選擇第一個非 Prefill 階段
            selected = non_prefill.iloc[0]
        else:
            # 如果都是 Prefill，選擇第一個
            selected = test_df.iloc[0]
        
        executive_data.append(selected.to_dict())
    
    exec_df = pd.DataFrame(executive_data)
    
    # 使用 KPI 映射創建簡化視圖
    return create_kpi_report(exec_df)


def apply_excel_styling(wb, sheet_name, spec_map=None):
    """
    使用 openpyxl 為 Excel 加入顏色與格式
    
    Args:
        wb: openpyxl Workbook 對象
        sheet_name: 工作表名稱
        spec_map: Spec 映射（用於條件格式）
    """
    if sheet_name not in wb.sheetnames:
        return
    
    ws = wb[sheet_name]
    
    # 設定標題顏色
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # 格式化標題行
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    
    # 定義顏色
    warning_font = Font(color="FF0000", bold=True)  # 紅色粗體
    info_font = Font(color="0066CC")  # 藍色
    success_font = Font(color="008000")  # 綠色
    fail_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    pass_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    warning_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
    
    # 查找關鍵欄位的位置
    status_col = None
    insight_col = None
    pass_status_col = None
    
    for idx, cell in enumerate(ws[1], 1):
        if cell.value:
            cell_str = str(cell.value)
            if 'Status' in cell_str and 'Pass' in cell_str:
                pass_status_col = idx
            elif 'Status' in cell_str:
                status_col = idx
            elif 'Insight' in cell_str or 'Diagnostic' in cell_str:
                insight_col = idx
    
    # 為數據行應用格式
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
        for cell in row:
            cell.border = border
            
            # 格式化 Status 欄位
            if pass_status_col and cell.column == pass_status_col:
                cell_value = str(cell.value) if cell.value else ""
                if cell_value == "FAIL":
                    cell.font = warning_font
                    cell.fill = fail_fill
                elif cell_value == "PASS":
                    cell.font = success_font
                    cell.fill = pass_fill
            
            # 格式化 Insight 欄位
            if insight_col and cell.column == insight_col:
                cell_value = str(cell.value) if cell.value else ""
                if "[FAIL]" in cell_value or "FAIL" in cell_value:
                    cell.font = warning_font
                    if not cell.fill.start_color or cell.fill.start_color.rgb == "00000000":
                        cell.fill = fail_fill
                elif "[WARNING]" in cell_value:
                    cell.font = warning_font
                    if not cell.fill.start_color or cell.fill.start_color.rgb == "00000000":
                        cell.fill = warning_fill
                elif "[PASS]" in cell_value or "PASS" in cell_value:
                    cell.font = success_font
                    if not cell.fill.start_color or cell.fill.start_color.rgb == "00000000":
                        cell.fill = pass_fill
                elif "[INFO]" in cell_value:
                    cell.font = info_font
    
    # 自動調整列寬
    for column in ws.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 80)
        ws.column_dimensions[column_letter].width = adjusted_width


def extract_pcie_info(product_name):
    """
    從產品名稱中提取 PCIe 信息
    
    Args:
        product_name: 產品名稱，例如 "P1010-E1S-PCIE5-7.68TB"
    
    Returns:
        tuple: (pcie_gen, pcie_lanes, theoretical_bw_mbps)
        - pcie_gen: PCIe 世代 (3, 4, 5, 或 None)
        - pcie_lanes: PCIe 通道數 (通常為 4, 或 None)
        - theoretical_bw_mbps: 理論頻寬 (MB/s)
    """
    if not product_name:
        return None, None, None
    
    # 提取 PCIe 世代
    pcie_gen = None
    pcie_lanes = 4  # 默認 x4
    
    # 匹配 PCIE5, PCIE4, PCIE3 等
    pcie_match = re.search(r'PCIE?(\d+)', product_name, re.IGNORECASE)
    if pcie_match:
        pcie_gen = int(pcie_match.group(1))
    else:
        # 嘗試匹配 Gen5, Gen4 等格式
        gen_match = re.search(r'Gen(\d+)', product_name, re.IGNORECASE)
        if gen_match:
            pcie_gen = int(gen_match.group(1))
    
    # 提取通道數（x4, x8, x16）
    lanes_match = re.search(r'[xX](\d+)', product_name)
    if lanes_match:
        pcie_lanes = int(lanes_match.group(1))
    
    # 計算理論頻寬（MB/s）
    # PCIe 理論頻寬（單向，考慮編碼開銷）
    # 實際可用頻寬約為理論值的 90-95%（考慮協議開銷）
    
    theoretical_bw_mbps = None
    if pcie_gen and pcie_gen in PCIE_BW_PER_LANE_GBPS:
        # 轉換為 MB/s，並考慮實際可用性（約 92%）
        theoretical_bw_gbps = PCIE_BW_PER_LANE_GBPS[pcie_gen] * pcie_lanes
        theoretical_bw_mbps = theoretical_bw_gbps * 1000 * 0.92  # 92% 實際可用性
    
    return pcie_gen, pcie_lanes, theoretical_bw_mbps


def safe_get_value(row, key_priority_list, default=0):
    """
    安全地從 DataFrame row 中獲取值，按優先級嘗試多個鍵名
    
    Args:
        row: DataFrame 的一行
        key_priority_list: 鍵名優先級列表，例如 ['%util_steady_avg', '%util_last10_avg', '%util_overall_avg']
        default: 如果所有鍵都不存在時的默認值
    
    Returns:
        轉換後的數值（處理 NaN）
    """
    for key in key_priority_list:
        if key in row:
            value = row[key]
            if not pd.isna(value):
                try:
                    return float(value)
                except (ValueError, TypeError):
                    continue
    return default


def get_pcie_bottleneck_insight(total_bw, rareq, wareq, product_name=None, spec_map=None):
    """
    判斷 PCIe 頻寬瓶頸（動態版本）
    
    Args:
        total_bw: 總頻寬 (MB/s)
        rareq: 讀取請求大小 (KB)
        wareq: 寫入請求大小 (KB)
        product_name: 產品名稱（可選）
        spec_map: Spec 映射（可選，未來可從中讀取 PCIe 信息）
    
    Returns:
        str: 瓶頸診斷信息，如果沒有瓶頸則返回 None
    """
    # 檢查是否為大塊請求（可能觸及頻寬瓶頸）
    if rareq < 120 and wareq < 120:
        return None
    
    # 嘗試從產品名稱提取 PCIe 信息
    pcie_gen, pcie_lanes, theoretical_bw = extract_pcie_info(product_name)
    
    # 如果無法從產品名稱提取，使用默認值（根據頻寬推斷）
    if not pcie_gen:
        if total_bw >= 13000:
            pcie_gen = 5
            pcie_lanes = 4
            theoretical_bw = 14000  # ~14GB/s
        elif total_bw >= 6500:
            pcie_gen = 4
            pcie_lanes = 4
            theoretical_bw = 7000  # ~7GB/s
        else:
            # 可能是 Gen3 或其他
            return f"[WARNING] 頻寬瓶頸：請求大小 >= 120KB，總頻寬 {total_bw:.0f} MB/s"
    
    # 判斷是否接近或達到 PCIe 極限（允許 5% 誤差）
    if theoretical_bw and total_bw >= theoretical_bw * SPEC_TOLERANCE:
        return f"[WARNING] PCIe Gen{pcie_gen} x{pcie_lanes} 頻寬瓶頸：已達物理極限（~{theoretical_bw/1000:.1f}GB/s，實際 {total_bw/1000:.1f}GB/s）"
    elif theoretical_bw and total_bw >= theoretical_bw * 0.85:
        return f"[WARNING] PCIe Gen{pcie_gen} x{pcie_lanes} 接近頻寬瓶頸：理論極限 ~{theoretical_bw/1000:.1f}GB/s，實際 {total_bw/1000:.1f}GB/s（{total_bw/theoretical_bw*100:.1f}%）"
    else:
        return f"[WARNING] 頻寬瓶頸：請求大小 >= 120KB，總頻寬 {total_bw:.0f} MB/s（PCIe Gen{pcie_gen} x{pcie_lanes} 理論極限 ~{theoretical_bw/1000:.1f}GB/s）"


def get_bottleneck_insight(row, spec_map=None, test_params=None, product_name=None):
    """
    根據 iostat 數據特徵給予瓶頸診斷建議（增強版）
    
    Args:
        row: DataFrame 的一行（包含各種統計指標）
        spec_map: Spec 目標值字典，格式: {stage_name: {'IOPS': value, 'Bandwidth': value}}
        test_params: 測試參數字典，格式: {stage_name: {'iodepth': value, 'numjobs': value}}
    
    Returns:
        tuple: (診斷建議, 達標狀態)
    """
    # 使用輔助函數獲取數值（優先使用 Steady State 平均值）
    util = safe_get_value(row, ['%util_steady_avg', '%util_last10_avg', '%util_overall_avg'])
    rareq = safe_get_value(row, ['rareq-sz_steady_avg', 'rareq-sz_last10_avg', 'rareq-sz_overall_avg'])
    wareq = safe_get_value(row, ['wareq-sz_steady_avg', 'wareq-sz_last10_avg', 'wareq-sz_overall_avg'])
    aq_sz = safe_get_value(row, ['aqu-sz_steady_avg', 'aqu-sz_last10_avg', 'aqu-sz_overall_avg'])
    rMB_s = safe_get_value(row, ['rMB/s_steady_avg', 'rMB/s_last10_avg', 'rMB/s_overall_avg'])
    wMB_s = safe_get_value(row, ['wMB/s_steady_avg', 'wMB/s_last10_avg', 'wMB/s_overall_avg'])
    r_s = safe_get_value(row, ['r/s_steady_avg', 'r/s_last10_avg', 'r/s_overall_avg'])
    w_s = safe_get_value(row, ['w/s_steady_avg', 'w/s_last10_avg', 'w/s_overall_avg'])
    
    actual_iops = r_s + w_s
    actual_bw = rMB_s + wMB_s
    
    # 獲取測試參數
    stage_name = row.get('stage_name', 'Unknown')
    iodepth = None
    numjobs = None
    if test_params and stage_name in test_params:
        iodepth = test_params[stage_name].get('iodepth')
        numjobs = test_params[stage_name].get('numjobs')
    
    # 獲取 Spec 目標值
    target_iops = None
    target_bw = None
    pass_status = "N/A"
    
    if spec_map and stage_name in spec_map:
        target = spec_map[stage_name]
        target_iops = target.get('IOPS', 0)
        target_bw = target.get('Bandwidth', 0)
        
        # 判斷是否達標（允許 5% 誤差）
        if target_iops > 0:
            pass_status = "PASS" if actual_iops >= target_iops * SPEC_TOLERANCE else "FAIL"
        elif target_bw > 0:
            pass_status = "PASS" if actual_bw >= target_bw * SPEC_TOLERANCE else "FAIL"
    
    # 診斷邏輯
    if util == 0:
        return "[INFO] 數據不足：無法診斷", pass_status
    
    insights = []
    
    # 1. Spec 達標判斷
    if pass_status == "FAIL" and (target_iops or target_bw):
        if util < UTIL_THRESHOLD_MEDIUM:
            insights.append("[FAIL] 未達標：瓶頸疑為 CPU 單核效能或中斷限制（%util < 80%）")
        else:
            insights.append("[FAIL] 未達標：硬體已滿載但物理效能不足（%util >= 80%）")
    elif pass_status == "PASS":
        insights.append(f"[PASS] 達標（利用率: {util:.1f}%）")
    
    # 2. PCIe 頻寬瓶頸判定（動態版本）
    if rareq >= 120 or wareq >= 120:
        total_bw = rMB_s + wMB_s
        pcie_insight = get_pcie_bottleneck_insight(total_bw, rareq, wareq, product_name, spec_map)
        if pcie_insight:
            insights.append(pcie_insight)
    
    # 3. 延遲 (Latency) 分析
    r_await = safe_get_value(row, ['r_await_steady_avg', 'r_await_last10_avg', 'r_await_overall_avg'])
    w_await = safe_get_value(row, ['w_await_steady_avg', 'w_await_last10_avg', 'w_await_overall_avg'])
    
    # 判斷延遲異常
    if r_await > 0 or w_await > 0:
        # 根據 Block Size 判斷合理的延遲範圍
        bs = row.get('Block_Size', 'Unknown')
        if bs != "Unknown":
            bs_value = int(re.search(r'(\d+)', bs).group(1)) if re.search(r'(\d+)', bs) else 0
            max_reasonable = REASONABLE_LATENCY.get(bs_value, 500)
            
            if r_await > max_reasonable * 2:
                insights.append(f"[WARNING] 讀取延遲異常：r_await = {r_await:.1f}us（預期 < {max_reasonable}us），可能是控制器排程問題或硬體 Retry")
            elif r_await > max_reasonable * 1.5:
                insights.append(f"[INFO] 讀取延遲偏高：r_await = {r_await:.1f}us（預期 < {max_reasonable}us）")
            
            if w_await > max_reasonable * 2:
                insights.append(f"[WARNING] 寫入延遲異常：w_await = {w_await:.1f}us（預期 < {max_reasonable}us），可能是控制器排程問題或硬體 Retry")
            elif w_await > max_reasonable * 1.5:
                insights.append(f"[INFO] 寫入延遲偏高：w_await = {w_await:.1f}us（預期 < {max_reasonable}us）")
            
            # 如果延遲高但 %util 不高，可能是控制器問題
            if (r_await > max_reasonable * 2 or w_await > max_reasonable * 2) and util < UTIL_THRESHOLD_MEDIUM:
                insights.append("[WARNING] 延遲異常但利用率未滿：可能是控制器排程問題或硬體發生 Retry")
    
    # 4. 異常檢測：效能抖動 (Performance Instability)
    # 優先使用穩態期間的標準差
    util_std = safe_get_value(row, ['%util_steady_std', '%util_std'])
    util_avg = safe_get_value(row, ['%util_steady_avg', '%util_overall_avg'], default=util)
    
    if util_avg > 0 and util_std > 0:
        std_percentage = (util_std / util_avg) * 100 if util_avg > 0 else 0
        if std_percentage > STD_PERCENTAGE_THRESHOLD:
            insights.append(f"[WARNING] 效能不穩定：穩態期間標準差 {std_percentage:.1f}% > {STD_PERCENTAGE_THRESHOLD}%，可能存在 Consistency Issue")
    
    # 5. CPU 瓶頸偵測
    if util < UTIL_THRESHOLD_MEDIUM and iodepth and numjobs:
        expected_queue = iodepth * numjobs
        if aq_sz < expected_queue * 0.5:  # 隊列深度遠低於設定值
            if actual_iops > 0 or actual_bw > 0:
                insights.append("[WARNING] CPU 瓶頸：%util 未滿但效能已到頂，可能是 CPU 餵數據速度太慢（常見於單核測試）")
    
    # 6. IOPS/壓力瓶頸
    if util > UTIL_THRESHOLD_HIGH:
        if aq_sz > QUEUE_DEPTH_CRITICAL:
            insights.append(f"[WARNING] IOPS/壓力瓶頸：隊列深度極高（aqu-sz > {QUEUE_DEPTH_CRITICAL}），硬體已飽和")
        else:
            insights.append(f"[WARNING] 硬體飽和：SSD 處理能力已達上限（%util > {UTIL_THRESHOLD_HIGH}%）")
    
    # 7. 負載過輕
    if util < UTIL_THRESHOLD_LOW and aq_sz < 4:
        insights.append(f"[INFO] 負載過輕：未發揮硬體效能（%util < {UTIL_THRESHOLD_LOW}%, aqu-sz < 4）")
    
    # 8. 隊列累積警告
    if UTIL_THRESHOLD_LOW <= util <= UTIL_THRESHOLD_HIGH and aq_sz > QUEUE_DEPTH_WARNING:
        insights.append(f"[WARNING] 隊列累積：隊列深度較高（aqu-sz > {QUEUE_DEPTH_WARNING}），可能接近瓶頸")
    
    # 組合診斷結果
    if not insights:
        return "[PASS] 運行正常：硬體使用率在合理範圍", pass_status
    
    return " | ".join(insights), pass_status


def create_iostat_summary(all_data, test_config_map=None):
    """
    創建 iostat 數據摘要統計（包含最後 10 點平均和瓶頸診斷）
    
    Args:
        all_data: 所有解析的數據點列表
        test_config_map: 測試配置映射（可選）
    
    Returns:
        DataFrame: 摘要統計 DataFrame
    """
    if not all_data:
        return pd.DataFrame()
    
    df = pd.DataFrame(all_data)
    
    # 按設備和測試階段分組
    summary_data = []
    
    # 獲取所有數值欄位
    numeric_cols = df.select_dtypes(include=['float64', 'int64']).columns.tolist()
    numeric_cols = [col for col in numeric_cols if col not in ['Source_File', 'File_Path', 'Row_Number', 'Timestamp']]
    
    # 按設備、測試名稱、階段分組
    grouping_cols = ['Device', 'test_name', 'stage_name']
    available_grouping = [col for col in grouping_cols if col in df.columns]
    
    if available_grouping:
        for group_key, group_df in df.groupby(available_grouping):
            summary_row = {}
            
            # 添加分組信息
            if len(available_grouping) == 1:
                summary_row[available_grouping[0]] = group_key
            else:
                for i, col in enumerate(available_grouping):
                    summary_row[col] = group_key[i] if isinstance(group_key, tuple) else group_key
            
            # 按 Row_Number 排序，確保時間順序正確
            if 'Row_Number' in group_df.columns:
                group_df = group_df.sort_values('Row_Number')
            
            # 抓取最後 20% 的數據點 (Steady State)
            # 如果數據點少於 10 個，則使用最後 5 個；否則使用最後 20%
            total_points = len(group_df)
            if total_points < 10:
                steady_state_df = group_df.tail(5) if total_points >= 5 else group_df
            else:
                # 計算最後 20% 的數據點數量
                steady_state_count = max(MIN_STEADY_STATE_POINTS, int(total_points * STEADY_STATE_RATIO))
                steady_state_df = group_df.tail(steady_state_count)
            
            # 計算統計值
            for col in numeric_cols:
                if col in group_df.columns:
                    # 全體數據統計
                    values = pd.to_numeric(group_df[col], errors='coerce').dropna()
                    if len(values) > 0:
                        summary_row[f'{col}_overall_avg'] = values.mean()
                        summary_row[f'{col}_max'] = values.max()
                        summary_row[f'{col}_min'] = values.min()
                        summary_row[f'{col}_std'] = values.std()
                    
                    # 最後 20% 數據點統計（Steady State）
                    steady_state_values = pd.to_numeric(steady_state_df[col], errors='coerce').dropna()
                    if len(steady_state_values) > 0:
                        summary_row[f'{col}_steady_avg'] = steady_state_values.mean()
                        summary_row[f'{col}_steady_max'] = steady_state_values.max()
                        summary_row[f'{col}_steady_min'] = steady_state_values.min()
                        summary_row[f'{col}_steady_std'] = steady_state_values.std()
                        # 保留 last10 命名以向後兼容
                        summary_row[f'{col}_last10_avg'] = steady_state_values.mean()
                        summary_row[f'{col}_last10_max'] = steady_state_values.max()
                        summary_row[f'{col}_last10_min'] = steady_state_values.min()
            
            # 添加分類標籤
            stage_name = summary_row.get('stage_name', 'Unknown')
            test_name = summary_row.get('test_name', 'Unknown')
            bs, workload_type, direction, iodepth, numjobs = categorize_test_step(stage_name, test_name, test_config_map)
            summary_row['Block_Size'] = bs
            summary_row['Workload_Type'] = workload_type
            summary_row['Direction'] = direction
            if iodepth is not None:
                summary_row['iodepth'] = iodepth
            if numjobs is not None:
                summary_row['numjobs'] = numjobs
            
            summary_row['Data_Points'] = len(group_df)
            summary_row['Steady_State_Points'] = len(steady_state_df)
            summary_row['Last10_Points'] = len(steady_state_df)  # 向後兼容
            
            # 添加瓶頸診斷（需要傳入 spec_map 和測試參數）
            summary_row['Diagnostic_Insight'] = "待診斷"  # 稍後在外部設置
            
            summary_data.append(summary_row)
    
    summary_df = pd.DataFrame(summary_data)
    
    # 重新排列欄位順序，讓重要信息在前面
    if not summary_df.empty:
        priority_cols = ['Device', 'test_name', 'stage_name', 'Block_Size', 'Workload_Type', 'Direction', 
                        'Diagnostic_Insight', 'Data_Points', 'Steady_State_Points']
        # 只包含存在的欄位
        existing_priority_cols = [col for col in priority_cols if col in summary_df.columns]
        other_cols = [col for col in summary_df.columns if col not in priority_cols]
        summary_df = summary_df[existing_priority_cols + other_cols]
    
    return summary_df


def create_excel_report(test_folder, output_path):
    """
    創建 iostat 分析 Excel 報告
    
    Args:
        test_folder: 測試結果資料夾路徑
        output_path: 輸出 Excel 文件路徑
    """
    print("=" * 80)
    print("IOStat Insight - 開始分析 iostat 結果")
    print("=" * 80)
    
    # 查找所有 iostat 文件
    print(f"\n[INFO] 掃描測試結果資料夾: {test_folder}")
    iostat_files = find_iostat_files(test_folder)
    
    if not iostat_files:
        print("[ERROR] 找不到任何 iostat 輸出文件")
        return False
    
    print(f"[OK] 找到 {len(iostat_files)} 個 iostat 文件")
    for i, file_path in enumerate(iostat_files, 1):
        print(f"   {i}. {os.path.relpath(file_path, test_folder)}")
    
    # 解析所有文件
    print(f"\n[INFO] 開始解析 iostat 文件...")
    all_data = []
    file_info_map = {}
    
    for file_path in iostat_files:
        print(f"   解析: {os.path.basename(file_path)}")
        data_points = parse_iostat_file(file_path)
        
        if data_points:
            # 提取測試信息
            test_info = extract_test_info_from_path(file_path)
            
            # 添加到每個數據點
            for point in data_points:
                point.update(test_info)
            
            all_data.extend(data_points)
            file_info_map[file_path] = {
                'count': len(data_points),
                'info': test_info
            }
    
    if not all_data:
        print("[ERROR] 沒有解析到任何數據")
        return False
    
    print(f"[OK] 總共解析到 {len(all_data)} 個數據點")
    
    # 創建 DataFrame
    df = pd.DataFrame(all_data)
    
    # 嘗試讀取 Spec 和測試參數
    print(f"\n[INFO] 嘗試讀取 Spec 和測試參數...")
    spec_map = {}
    test_params = {}
    
    # 從資料夾名稱提取產品信息
    folder_name = os.path.basename(test_folder)
    # 格式通常是: P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm_CompleteTest_20251223_074025
    # 或者: P1010-E1S-PCIE5-7.68TB_CompleteTest_20251223_074025
    
    product_name = None
    capacity = None
    
    # 先嘗試用正則表達式提取產品名稱和容量
    # 匹配格式: P1010-E1S-PCIE5-7.68TB 或 P1010-E1S-7.68TB 等
    # 產品名稱通常以 P 開頭，包含型號、接口類型、PCIe 版本和容量
    # 格式: P[數字]-[型號]-PCIE[數字]-[容量]TB 或 P[數字]-[型號]-[容量]TB
    
    # 方法1: 使用正則表達式直接匹配產品名稱（到容量為止）
    # 匹配從開頭到第一個包含 TB/GB 的部分，但要在遇到 CompleteTest 或時間戳之前停止
    product_pattern = r'^([A-Z0-9]+(?:-[A-Z0-9]+)*(?:-PCIE?\d+)?(?:-[xX]\d+)?(?:-\d+(?:\.\d+)?(?:TB|GB)))'
    product_match = re.search(product_pattern, folder_name)
    
    if product_match:
        product_name = product_match.group(1)
        # 從產品名稱中提取容量
        capacity_match = re.search(r'(\d+(?:\.\d+)?(?:TB|GB))', product_name)
        if capacity_match:
            capacity = capacity_match.group(1)
    else:
        # 方法2: 如果正則匹配失敗，使用分割邏輯（向後兼容）
        # 先找到包含 TB/GB 的部分
        parts = folder_name.split('_')
        for i, part in enumerate(parts):
            if 'TB' in part or 'GB' in part:
                capacity = part
                # 找到容量後，往前找產品名稱部分
                # 產品名稱應該在容量之前，用 '-' 連接
                if i > 0:
                    # 將第一個部分（應該包含完整的產品名稱）作為產品名稱
                    # 因為產品名稱通常用 '-' 連接，不會被 '_' 分割
                    first_part = parts[0]
                    # 檢查第一個部分是否包含容量
                    if 'TB' in first_part or 'GB' in first_part:
                        product_name = first_part
                        # 從中提取容量
                        cap_match = re.search(r'(\d+(?:\.\d+)?(?:TB|GB))', first_part)
                        if cap_match:
                            capacity = cap_match.group(1)
                    else:
                        # 如果第一個部分不包含容量，嘗試組合前幾個部分
                        product_name = first_part
                break
        
        # 如果還是沒找到，嘗試從第一個部分提取
        if not product_name and parts:
            first_part = parts[0]
            # 檢查是否包含容量信息
            if re.search(r'\d+(?:\.\d+)?(?:TB|GB)', first_part):
                product_name = first_part
                cap_match = re.search(r'(\d+(?:\.\d+)?(?:TB|GB))', first_part)
                if cap_match:
                    capacity = cap_match.group(1)
    
    # 嘗試讀取 Spec JSON
    if product_name:
        print(f"   產品名稱: {product_name}, 容量: {capacity}")
        spec_path = get_spec_json_path_by_product(product_name)
        if spec_path and os.path.exists(spec_path):
            print(f"   [OK] 找到 Spec 文件: {spec_path}")
            try:
                with open(spec_path, 'r') as f:
                    spec_data = json.load(f)
                
                # 提取產品型號（用於匹配 spec key）
                # 例如: "P1010-E3S-PCIE5-7.68TB" -> 嘗試匹配 "P1010-E3S", "P1010-E3"
                product_model = None
                product_parts = product_name.split('-')
                
                # 嘗試多種匹配方式
                possible_keys = []
                if len(product_parts) >= 2:
                    # 完整匹配: "P1010-E3S"
                    possible_keys.append(f"{product_parts[0]}-{product_parts[1]}")
                    # 模糊匹配: "P1010-E3" (移除 S)
                    if product_parts[1].endswith('S'):
                        possible_keys.append(f"{product_parts[0]}-{product_parts[1][:-1]}")
                    # 只取前兩部分的其他變體
                    if len(product_parts) >= 3:
                        possible_keys.append(f"{product_parts[0]}-{product_parts[1]}-{product_parts[2]}")
                
                # 在 spec_data 中查找匹配的 key
                for key in possible_keys:
                    if key in spec_data:
                        product_model = key
                        print(f"   [OK] 匹配到 Spec 型號: {product_model}")
                        break
                
                if product_model and capacity:
                    # 解析容量
                    def parse_capacity(cap_str):
                        if 'TB' in cap_str:
                            return float(cap_str.replace('TB', '').strip())
                        elif 'GB' in cap_str:
                            return float(cap_str.replace('GB', '').strip()) / 1024.0
                        return 0.0
                    
                    target_capacity = parse_capacity(capacity)
                    
                    # 找到最接近的容量索引
                    if 'Capacity' in spec_data[product_model]:
                        available_caps = spec_data[product_model]['Capacity']
                        cap_diffs = [abs(parse_capacity(c) - target_capacity) for c in available_caps]
                        if cap_diffs:
                            min_diff = min(cap_diffs)
                            if min_diff <= 0.5:  # 允許 0.5TB 誤差
                                cap_idx = cap_diffs.index(min_diff)
                                
                                # 建立 spec_map，根據 stage_name 匹配
                                # 映射規則：stage_name -> {IOPS, Bandwidth}
                                for metric_name, values in spec_data[product_model].items():
                                    if metric_name == 'Capacity' or not isinstance(values, list):
                                        continue
                                    
                                    if cap_idx < len(values):
                                        spec_value = values[cap_idx]
                                        
                                        # 根據 metric_name 推斷對應的 stage_name
                                        # 例如: "4KB Random Read (IOPS)" -> "4KB_Random_Read"
                                        stage_name = None
                                        
                                        # 提取 Block Size
                                        bs_match = re.search(r'(\d+)KB', metric_name, re.IGNORECASE)
                                        bs = bs_match.group(1) + 'K' if bs_match else None
                                        
                                        # 提取測試類型
                                        if 'Random' in metric_name:
                                            workload = 'Random'
                                        elif 'Seq' in metric_name:
                                            workload = 'Sequential'
                                        else:
                                            workload = None
                                        
                                        # 提取方向
                                        if 'Read' in metric_name and 'Write' not in metric_name:
                                            direction = 'Read'
                                        elif 'Write' in metric_name and 'Read' not in metric_name:
                                            direction = 'Write'
                                        elif 'Mixed' in metric_name or 'RR/RW' in metric_name:
                                            direction = 'Mixed'
                                        else:
                                            direction = None
                                        
                                        # 構建 stage_name
                                        if bs and workload and direction:
                                            stage_name = f"{bs}_{workload}_{direction}"
                                        elif bs and direction:
                                            stage_name = f"{bs}_{direction}"
                                        
                                        # 判斷是 IOPS 還是 Bandwidth
                                        if 'IOPS' in metric_name:
                                            if stage_name:
                                                if stage_name not in spec_map:
                                                    spec_map[stage_name] = {}
                                                spec_map[stage_name]['IOPS'] = spec_value
                                        elif 'MB/s' in metric_name:
                                            if stage_name:
                                                if stage_name not in spec_map:
                                                    spec_map[stage_name] = {}
                                                spec_map[stage_name]['Bandwidth'] = spec_value
                
                if spec_map:
                    print(f"   [OK] 已建立 Spec 映射: {len(spec_map)} 個測試階段")
                else:
                    print(f"   [INFO] Spec 數據已載入，但無法建立映射（可能需要手動配置）")
            except Exception as e:
                print(f"   [WARNING] 讀取 Spec 文件失敗: {e}")
                import traceback
                traceback.print_exc()
        else:
            print(f"   [WARNING] 未找到 Spec 文件")
    
    # 載入測試配置
    print(f"   載入測試配置...")
    test_config_map = load_test_cases_config(test_folder)
    if test_config_map:
        print(f"   [OK] 已載入 {len(test_config_map)} 個產品配置")
        # 提取測試參數
        for product_model, test_cases in test_config_map.items():
            for tc_name, tc_config in test_cases.items():
                test_params[tc_name] = {
                    'iodepth': tc_config.get('iodepth'),
                    'numjobs': tc_config.get('numjobs')
                }
    else:
        print(f"   [WARNING] 未找到測試配置")
    
    # 創建摘要統計
    print(f"\n📈 生成摘要統計...")
    summary_df = create_iostat_summary(all_data, test_config_map)
    
    # 應用增強診斷
    if not summary_df.empty:
        print(f"🔬 應用增強瓶頸診斷...")
        diagnostic_results = []
        pass_statuses = []
        
        for idx, row in summary_df.iterrows():
            insight, pass_status = get_bottleneck_insight(row, spec_map, test_params, product_name)
            diagnostic_results.append(insight)
            pass_statuses.append(pass_status)
        
        summary_df['Diagnostic_Insight'] = diagnostic_results
        summary_df['Pass_Status'] = pass_statuses
        
        # 重新排列欄位順序，將 Pass_Status 放在 Diagnostic_Insight 前面
        priority_cols = ['Device', 'test_name', 'stage_name', 'Block_Size', 'Workload_Type', 'Direction', 
                        'Pass_Status', 'Diagnostic_Insight', 'Data_Points', 'Steady_State_Points']
        existing_priority_cols = [col for col in priority_cols if col in summary_df.columns]
        other_cols = [col for col in summary_df.columns if col not in priority_cols]
        summary_df = summary_df[existing_priority_cols + other_cols]
    
    # 創建 KPI 報告和 Executive Summary
    print(f"\n[INFO] 創建 KPI 報告和 Executive Summary...")
    kpi_df = pd.DataFrame()
    exec_summary_df = pd.DataFrame()
    
    if not summary_df.empty:
        kpi_df = create_kpi_report(summary_df)
        exec_summary_df = create_executive_summary(summary_df)
        print(f"   [OK] KPI 報告: {len(kpi_df)} 行")
        print(f"   [OK] Executive Summary: {len(exec_summary_df)} 行")
    
    # 創建 Excel 文件
    print(f"\n📝 創建 Excel 報告: {output_path}")
    
    with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
        # Sheet 1: Executive Summary（最重要的結果）
        if not exec_summary_df.empty:
            exec_summary_df.to_excel(writer, sheet_name='Executive_Summary', index=False)
        elif not kpi_df.empty:
            kpi_df.to_excel(writer, sheet_name='Executive_Summary', index=False)
        else:
            # 如果沒有摘要，創建一個簡單的統計
            simple_summary = pd.DataFrame([{
                'Total_Data_Points': len(df),
                'Unique_Devices': df['Device'].nunique() if 'Device' in df.columns else 0,
                'Unique_Tests': df['test_name'].nunique() if 'test_name' in df.columns else 0,
                'Files_Processed': len(iostat_files)
            }])
            simple_summary.to_excel(writer, sheet_name='Executive_Summary', index=False)
        
        # Sheet 2: KPI Report（關鍵性能指標視圖）
        if not kpi_df.empty:
            kpi_df.to_excel(writer, sheet_name='KPI_Report', index=False)
        
        # Sheet 3: Detailed Metrics（完整的統計數據）
        if not summary_df.empty:
            summary_df.to_excel(writer, sheet_name='Detailed_Metrics', index=False)
        
        # Sheet 4: Raw Data（所有原始數據點）
        df.to_excel(writer, sheet_name='Raw_Data', index=False)
        
        # Sheet 5: File Info（文件信息）
        file_info_data = []
        for file_path, info in file_info_map.items():
            file_info_data.append({
                'File_Name': os.path.basename(file_path),
                'Relative_Path': os.path.relpath(file_path, test_folder),
                'Data_Points': info['count'],
                'Device': info['info']['device'],
                'Test_Name': info['info']['test_name'],
                'Stage_Name': info['info']['stage_name']
            })
        file_info_df = pd.DataFrame(file_info_data)
        file_info_df.to_excel(writer, sheet_name='File_Info', index=False)
    
    # 格式化 Excel
    print(f"[INFO] 格式化 Excel 文件...")
    from openpyxl import load_workbook
    wb = load_workbook(output_path)
    
    # 為每個工作表應用樣式
    for sheet_name in wb.sheetnames:
        apply_excel_styling(wb, sheet_name, spec_map)
    
    wb.save(output_path)
    
    print(f"\n[OK] IOStat 分析報告已生成: {output_path}")
    print(f"   - Executive_Summary sheet: {len(exec_summary_df) if not exec_summary_df.empty else 0} 行")
    print(f"   - KPI_Report sheet: {len(kpi_df) if not kpi_df.empty else 0} 行")
    if not summary_df.empty:
        print(f"   - Detailed_Metrics sheet: {len(summary_df)} 行")
    print(f"   - Raw_Data sheet: {len(df)} 行數據")
    print(f"   - File_Info sheet: {len(file_info_df)} 個文件")
    
    return True


def find_folders_with_iostat(base_path):
    """
    掃描 results 資料夾，找出所有包含 iostat 結果的測試資料夾
    
    Returns:
        list: 包含 (資料夾路徑, iostat文件數量) 的元組列表
    """
    folders_with_iostat = []
    
    if not os.path.exists(base_path):
        return folders_with_iostat
    
    # 獲取所有測試結果資料夾
    all_folders = [f for f in os.listdir(base_path) 
                   if os.path.isdir(os.path.join(base_path, f))]
    
    print(f"\n[INFO] 掃描 {len(all_folders)} 個測試結果資料夾，查找 iostat 結果...")
    
    for folder_name in all_folders:
        folder_path = os.path.join(base_path, folder_name)
        iostat_files = find_iostat_files(folder_path)
        
        if iostat_files:
            folders_with_iostat.append((folder_path, len(iostat_files)))
            print(f"   [OK] {folder_name}: 找到 {len(iostat_files)} 個 iostat 文件")
    
    # 按修改時間排序（最新的在前）
    folders_with_iostat.sort(key=lambda x: os.path.getmtime(x[0]), reverse=True)
    
    return folders_with_iostat


def select_test_folder_with_iostat():
    """
    選擇包含 iostat 結果的測試資料夾
    
    Returns:
        str: 選定的資料夾路徑，如果沒有找到則返回 None
    """
    base_path = os.path.join(base_folder, "results")
    
    # 查找所有包含 iostat 結果的資料夾
    folders_with_iostat = find_folders_with_iostat(base_path)
    
    if not folders_with_iostat:
        print("\n[ERROR] 沒有找到任何包含 iostat 結果的測試資料夾")
        print("   請確認：")
        print("   1. 測試時已啟用 iostat 監控")
        print("   2. results 資料夾中有測試結果")
        return None
    
    print(f"\n[INFO] 找到 {len(folders_with_iostat)} 個包含 iostat 結果的測試資料夾：")
    for idx, (folder_path, file_count) in enumerate(folders_with_iostat):
        folder_name = os.path.basename(folder_path)
        mtime = os.path.getmtime(folder_path)
        mtime_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
        print(f"   [{idx}] {folder_name}")
        print(f"       文件數: {file_count}, 修改時間: {mtime_str}")
    
    # 讓用戶選擇
    print(f"\n💡 提示: 直接按 Enter 選擇最新的資料夾 (索引 0)")
    choice = input("請輸入要分析的資料夾編號（預設 0）: ").strip()
    
    if choice == "":
        choice = 0
    else:
        try:
            choice = int(choice)
        except ValueError:
            print("[ERROR] 無效的輸入，使用預設值 0")
            choice = 0
    
    if 0 <= choice < len(folders_with_iostat):
        selected_folder = folders_with_iostat[choice][0]
        print(f"[OK] 選擇的資料夾為: {os.path.basename(selected_folder)}")
        return selected_folder
    else:
        print(f"[ERROR] 無效的編號，請輸入 0-{len(folders_with_iostat)-1} 之間的數字")
        return None


def main():
    """主函數"""
    print("=" * 80)
    print("IOStat Insight - iostat 結果分析工具")
    print("=" * 80)
    
    # 選擇包含 iostat 結果的測試資料夾
    selected_folder = select_test_folder_with_iostat()
    if not selected_folder:
        print("\n[ERROR] 未選擇測試結果資料夾，退出")
        return
    
    print(f"\n[INFO] 選擇的測試結果資料夾: {selected_folder}")
    
    # 生成輸出文件名（縮短版本，避免文件名過長）
    folder_name = os.path.basename(selected_folder)
    
    # 從資料夾名稱中提取關鍵信息（產品型號）
    # 格式通常是: P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm_CompleteTest_20251223_074025
    # 提取產品型號部分（通常是前幾個部分，到容量為止）
    parts = folder_name.split('_')
    product_parts = []
    for part in parts:
        if part.startswith('CompleteTest') or part.startswith('Test') or re.match(r'^\d{8}_\d{6}$', part):
            break
        product_parts.append(part)
    
    # 如果提取成功，使用產品型號；否則使用簡化版本
    if product_parts:
        # 只取產品型號的核心部分（通常是前2-3個部分）
        # 例如: P1010-E1S 或 P1010-E1S-PCIE5
        if len(product_parts) >= 2:
            product_name = f"{product_parts[0]}-{product_parts[1]}"
        else:
            product_name = product_parts[0]
        
        # 確保文件名不會太長（Windows 限制約 255 字符，但為了安全設為 50）
        if len(product_name) > 30:
            product_name = product_parts[0]  # 只保留第一個部分
    else:
        # 如果無法提取，使用資料夾名稱的前20個字符
        product_name = folder_name[:20].replace('_', '-')
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # 使用更簡潔的文件名格式
    output_filename = f"{product_name}_iostat_{timestamp}.xlsx"
    
    # 確保總文件名長度不超過 100 字符（包含路徑）
    if len(output_filename) > 100:
        # 如果還是太長，進一步縮短
        short_name = product_parts[0] if product_parts else "iostat"
        output_filename = f"{short_name}_iostat_{timestamp}.xlsx"
    
    output_path = os.path.join(selected_folder, output_filename)
    
    # 創建報告
    success = create_excel_report(selected_folder, output_path)
    
    if success:
        print(f"\n[OK] 分析完成！")
        print(f"[INFO] 報告位置: {output_path}")
    else:
        print(f"\n[ERROR] 分析失敗")


if __name__ == "__main__":
    main()

