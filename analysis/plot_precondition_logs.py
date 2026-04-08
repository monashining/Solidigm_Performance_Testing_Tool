#!/usr/bin/env python3

import os
import re
import json
import matplotlib.pyplot as plt
import numpy as np
from datetime import datetime
from matplotlib.ticker import FuncFormatter, MaxNLocator
import pandas as pd
import math
# import matplotlib as mpl # Removed as Chinese font is no longer needed

# Removed Matplotlib Chinese font settings
# mpl.rcParams['font.sans-serif'] = ['SimHei']
# mpl.rcParams['axes.unicode_minus'] = False

import sys
# ✅ Enable cross-platform relative paths for script
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.file_utils import find_latest_test_folder, get_spec_json_path_by_product,get_spec_value

# ✅ Auto-set root directory and Spec folder path
base_folder = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
spec_folder = os.path.join(base_folder, "spec_reference")
family_mapping_file = os.path.join(spec_folder, "family_mapping.json")


def infer_metric_from_logname(log_path):
    name = os.path.basename(log_path).lower()
    if "128kb_seq_read" in name:
        return "128KB Seq Read (MB/s)"
    elif "128kb_seq_write" in name:
        return "128KB Seq Write (MB/s)"
    elif "16kb_randrw" in name or "70r_30w" in name:
        return "16KB Random Mixed 70/30 RR/RW (IOPS)"
    elif "16kb_randr" in name:
        return "16KB Random Read (IOPS)"
    elif "16kb_randw" in name:
        return "16KB Random Write (IOPS)"
    elif "4kb_randrw" in name:
        return "4KB Random Mixed 70/30 RR/RW (IOPS)"
    elif "4kb_randr" in name:
        return "4KB Random Read (IOPS)"
    elif "4kb_randw" in name:
        return "4KB Random Write (IOPS)"
    return None


def plot_bw_log(log_path, output_folder, product_name, prefix, show_all_lines=True):
    txt_files = sorted([
        f for f in os.listdir(log_path)
        if f.startswith(prefix) and f.endswith(".log")
    ])
    if not txt_files:
        print(f"⚠️ No folders found with prefix '{prefix}' under {log_path}")
        return

    model_key = "-".join(product_name.split("-")[:2])
    # Enhance capacity inference, directly extract xx.xxTB from full log_path
    match = re.search(r"(\d+\.\d+)TB", log_path)
    if match:
        capacity = f"{float(match.group(1)):.2f}TB"
    else:
        print(f"❌ Could not automatically determine capacity. Please check folder or file name format: {log_path}")
        return
    print(f"🎯 Using capacity: {capacity}")

    spec_path = get_spec_json_path_by_product(product_name)
    subfolder_name = os.path.basename(log_path).lower()
    plt.figure(figsize=(16, 6))
    ax = plt.gca()
    ax.set_facecolor('white')
    ax.figure.set_facecolor('white')
    ax.ticklabel_format(style='plain', axis='y')

    all_times, all_bws_mb = [], []
    available_threads = set()
    for txt in txt_files:
        with open(os.path.join(log_path, txt), "r") as f:
            for line in f:
                parts = line.strip().split(",")
                if len(parts) >= 3:
                    try:
                        available_threads.add(int(parts[2]))
                    except:
                        continue

    if not available_threads:
        print(f"❌ No valid thread info found in {log_path}")
        return

    selected_thread = 0 if 0 in available_threads else min(available_threads)
    print(f"🔍 Using thread {selected_thread} in {log_path}")

    global_start = None
    for txt in txt_files:
        with open(os.path.join(log_path, txt), "r") as f:
            for line in f:
                parts = line.strip().split(",")
                if len(parts) < 3 or int(parts[2]) != selected_thread:
                    continue
                t = int(parts[0])
                if global_start is None or t < global_start:
                    global_start = t

    if show_all_lines:
        # 顯示所有線條的模式
        for txt in txt_files:
            filepath = os.path.join(log_path, txt)
            times, bws_mb = [], []
            with open(filepath, "r") as f:
                for line in f:
                    parts = line.strip().split(",")
                    if len(parts) < 3 or int(parts[2]) != selected_thread:
                        continue
                    t = (int(parts[0]) - global_start) / 3_600_000  # 毫秒轉小時
                    bw = int(parts[1]) / 1024 * 1.048576  # 將 KB/s 轉換為 MB/s（正確換算）
                    times.append(t)
                    bws_mb.append(bw)
            if times:
                all_times.extend(times)
                all_bws_mb.extend(bws_mb)
                plt.plot(times, bws_mb, label=txt, linewidth=0.8)
    else:
        # 只顯示一條合併線的模式
        all_times, all_bws_mb = [], []
        for txt in txt_files:
            filepath = os.path.join(log_path, txt)
            with open(filepath, "r") as f:
                for line in f:
                    parts = line.strip().split(",")
                    if len(parts) < 3 or int(parts[2]) != selected_thread:
                        continue
                    t = (int(parts[0]) - global_start) / 3_600_000  # 毫秒轉小時
                    bw = int(parts[1]) / 1024 * 1.048576  # 將 KB/s 轉換為 MB/s（正確換算）
                    all_times.append(t)
                    all_bws_mb.append(bw)
        # 重新啟用繪製 Combined 線條的程式碼
        if all_times:
            print(f"DEBUG: all_times count: {len(all_times)}") # Added debug print
            plt.plot(all_times, all_bws_mb, label='Combined', linewidth=0.8)

    if not all_times:
        print(f"⚠️ No valid data found for merged plot in {log_path}")
        return

    if all_bws_mb:
        avg_bw = np.mean(all_bws_mb)
        # 設定 Y 軸範圍為平均值的 2.5 倍
        y_max = avg_bw * 2.5
        # 將 y_max 向上取整到最接近的 10 的倍數
        y_max = math.ceil(y_max / 10) * 10
        ax.set_ylim(0, y_max)
        # 設定刻度數量為 5-8 個
        ax.yaxis.set_major_locator(plt.MaxNLocator(nbins=8, steps=[1, 2, 5, 10]))

    # 設定 X 軸自動調整範圍
    if all_times:
        max_time_hours = max(all_times)
        # 設定 X 軸範圍為最大時間的 1.1 倍，但至少為 0.1 小時
        x_max = max(max_time_hours * 1.1, 0.1)
        ax.set_xlim(0, x_max)

        # Simplification: Use AutoLocator and default formatter
        ax.xaxis.set_major_locator(plt.AutoLocator())
    else:
        # 如果沒有數據，設定一個預設範圍
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度

    mode = "All Lines" if show_all_lines else "Single Line"
    plt.title(f"{prefix.capitalize()} Bandwidth - {os.path.basename(log_path)} ({mode})")
    plt.xlabel("Time (Hours)") # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel("Bandwidth (MB/s)")
    plt.grid(True, linestyle='--', linewidth=0.5)
    plt.legend()
    # 確保 X 軸標籤可見性
    ax.tick_params(axis='x', labelsize=14, colors='black', labelbottom=True)
    plt.xticks(rotation=0) # 設定 X 軸標籤不旋轉
    ax.autoscale_view() # 確保圖表的視圖限制能夠正確地根據數據調整
    plt.tight_layout()
    mode_suffix = "all_lines" if show_all_lines else "single_line"
    out_file = os.path.join(output_folder, f"{os.path.basename(log_path)}_{prefix.lower()}_{mode_suffix}_plot.png")
    plt.savefig(out_file)
    print(f"✅ {mode} plot saved: {out_file}")
    plt.close()


def load_fio_log(log_path, col_name):
    """
    Load a single FIO metric log file.
    """
    # FIO log file has 5 columns: time_ms, value, thread_id, (unused), (unused)
    # We need to map the second column to metric_col_name
    df = pd.read_csv(log_path, comment='#', header=None, 
                     names=['time_ms', col_name, 'thread', 'unused_col1', 'unused_col2'],
                     usecols=['time_ms', col_name, 'thread']) # Select only relevant columns
    
    # Removed conditional bandwidth conversion here. It will be handled in plotting functions.
    # if col_name == 'bw':
    #     df[col_name] = df[col_name] / 1024
        
    return df

def load_and_merge_logs(base_log_path):
    bw_df = load_fio_log(base_log_path + '.bw.log', 'bw')
    iops_df = load_fio_log(base_log_path + '.iops.log', 'iops')
    lat_df = load_fio_log(base_log_path + '.lat.log', 'lat')
    merged = bw_df.merge(iops_df, on=['time_ms', 'thread']).merge(lat_df, on=['time_ms', 'thread'])
    return merged

def plot_all_metrics(merged, output_path, title):
    plt.figure(figsize=(18, 10))
    plt.subplot(3, 1, 1)
    # 轉換 merged['bw'] 從 KB/s 到 MB/s
    merged_bw_mbps = merged['bw'] / 1024 * 1.048576
    plt.plot(merged['time_ms']/3600000, merged_bw_mbps, label='Bandwidth (MB/s)', color='tab:blue') # 毫秒轉小時
    plt.ylabel('Bandwidth (MB/s)')
    plt.legend()
    plt.title(title)
    plt.ylim(0, 5000) # 設定 Bandwidth 的 Y 軸範圍為 0 到 5000
    ax = plt.gca() # 取得當前子圖的軸物件
    ax.yaxis.set_major_locator(plt.MultipleLocator(500)) # 設定 Y 軸主刻度間隔為 500
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度

    plt.subplot(3, 1, 2)
    plt.plot(merged['time_ms']/3600000, merged['iops'], label='IOPS', color='tab:orange') # 毫秒轉小時
    plt.ylabel('IOPS')
    plt.legend()
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度
    ax.set_ylim(0, 200000) # 設定 IOPS 的 Y 軸範圍
    ax.yaxis.set_major_locator(plt.MultipleLocator(10000)) # 設定 IOPS 的 Y 軸主刻度間隔為 10000

    plt.subplot(3, 1, 3)
    plt.plot(merged['time_ms']/3600000, merged['lat'], label='Latency (us)', color='tab:green') # 毫秒轉小時
    plt.xlabel('Time (Hours)') # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel('Latency (us)')
    plt.legend()
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度
    ax.set_ylim(0, 100000) # 設定 Latency 類型的 Y 軸範圍
    ax.yaxis.set_major_locator(plt.MultipleLocator(5000)) # 設定 Latency 類型的 Y 軸主刻度間隔為 5000

    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()

def plot_metric_separately(merged, output_folder, prefix, base_name):
    plt.figure(figsize=(12, 5))
    plt.plot(merged['time_ms']/3600000, merged['bw'], color='tab:blue') # 毫秒轉小時
    plt.title(f'{prefix} Bandwidth - {base_name}')
    plt.xlabel('Time (Hours)') # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel('Bandwidth (MB/s)')
    plt.ylim(0, 10000) # 設定 Bandwidth 的 Y 軸範圍為 0 到 10000
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度
    ax = plt.gca() # 取得當前子圖的軸物件
    ax.yaxis.set_major_locator(plt.MultipleLocator(1000)) # 設定 Y 軸主刻度間隔為 1000
    plt.tight_layout()
    plt.savefig(os.path.join(output_folder, f'{base_name}_{prefix}_bw.png'))
    plt.close()

    plt.figure(figsize=(12, 5))
    plt.plot(merged['time_ms']/3600000, merged['iops'], color='tab:orange') # 毫秒轉小時
    plt.title(f'{prefix} IOPS - {base_name}')
    plt.xlabel('Time (Hours)') # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel('IOPS')
    plt.xlim(0, 4) # 設定 X 軸範圍為 0 到 4 (小時)
    ax = plt.gca() # 取得當前子圖的軸物件
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度
    ax.set_ylim(0, 200000) # 設定 IOPS 的 Y 軸範圍
    ax.yaxis.set_major_locator(plt.MultipleLocator(10000)) # 設定 IOPS 的 Y 軸主刻度間隔為 10000
    plt.tight_layout()
    plt.savefig(os.path.join(output_folder, f'{base_name}_{prefix}_iops.png'))
    plt.close()

    plt.figure(figsize=(12, 5))
    plt.plot(merged['time_ms']/3600000, merged['lat'], color='tab:green') # 毫秒轉小時
    plt.title(f'{prefix} Latency - {base_name}')
    plt.xlabel('Time (Hours)') # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel('Latency (us)')
    plt.xlim(0, 4) # 設定 X 軸範圍為 0 到 4 (小時)
    ax = plt.gca() # 取得當前子圖的軸物件
    # 設定 X 軸自動調整範圍
    if not merged.empty:
        max_time_hours = merged['time_ms'].max() / 3600000 # 毫秒轉小時
        ax.set_xlim(0, max_time_hours * 1.1 if max_time_hours * 1.1 > 1 else 1)
        ax.xaxis.set_major_locator(plt.MaxNLocator(nbins=10))
    else:
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度
    ax.set_ylim(0, 100000) # 設定 Latency 類型的 Y 軸範圍
    ax.yaxis.set_major_locator(plt.MultipleLocator(5000)) # 設定 Latency 類型的 Y 軸主刻度間隔為 5000
    plt.tight_layout()
    plt.savefig(os.path.join(output_folder, f'{base_name}_{prefix}_lat.png'))
    plt.close()

def plot_fio_logs_all_modes(log_path, output_folder, prefix, base_name):
    base_log_path = os.path.join(log_path, f'{prefix}_bw.1.log')
    base_log_path = base_log_path.replace('_bw.1.log', '')  # 取得共用 base
    if not (os.path.exists(base_log_path + '.bw.log') and os.path.exists(base_log_path + '.iops.log') and os.path.exists(base_log_path + '.lat.log')):
        print(f'❌ 缺少 FIO log 檔案於 {base_log_path}')
        return
    merged = load_and_merge_logs(base_log_path)
    # 畫全部 thread
    plot_all_metrics(merged, os.path.join(output_folder, f'{base_name}_{prefix}_all_threads_3in1.png'), f'{prefix.capitalize()} All Threads')
    plot_metric_separately(merged, output_folder, prefix + '_all_threads', base_name)
    # 只畫 thread=0
    merged0 = merged[merged['thread'] == 0]
    if not merged0.empty:
        plot_all_metrics(merged0, os.path.join(output_folder, f'{base_name}_{prefix}_thread0_3in1.png'), f'{prefix.capitalize()} Thread 0')
        plot_metric_separately(merged0, output_folder, prefix + '_thread0', base_name)

def load_fio_single_metric_log(log_filepath, metric_col_name):
    """
    載入單一 FIO 指標的 log 檔案。
    """
    # FIO log 檔案有 5 個欄位: time_ms, value, thread_id, (未使用), (未使用)
    # 我們需要將第二個欄位映射到 metric_col_name
    df = pd.read_csv(log_filepath, comment='#', header=None, 
                     names=['time_ms', metric_col_name, 'thread', 'unused_col1', 'unused_col2'],
                     usecols=['time_ms', metric_col_name, 'thread']) # 只選取相關欄位
    return df

# 通用繪圖函數，用於繪製任何單一指標 (BW, IOPS, LAT, CLAT, SLAT)
def _plot_single_metric(log_path, output_folder, product_name, prefix, metric_type, show_all_lines=True):
    print(f"DEBUG: _plot_single_metric called with log_path='{log_path}', prefix='{prefix}', metric_type='{metric_type}'")
    # Construct a regex pattern for precise matching
    # Example: prefix='precondition_bw.1', metric_type='bw'
    # Pattern: ^precondition_bw\.1_bw\.\d+\.log$
    pattern = re.compile(rf"^{re.escape(prefix)}_{re.escape(metric_type)}\.\d+\.log$")
    print(f"DEBUG: Regex pattern: '{pattern.pattern}'")

    all_files_in_dir = os.listdir(log_path)
    print(f"DEBUG: Files in {log_path}: {all_files_in_dir}")

    txt_files = sorted([
        f for f in all_files_in_dir
        if pattern.match(f) # Use regex match
    ])
    print(f"DEBUG: Matched files (txt_files): {txt_files}")

    if not txt_files:
        print(f"⚠️ 在 {log_path} 中找不到匹配前綴 '{prefix}' 和類型 '{metric_type}' 的日誌檔案。")
        return

    # 推斷容量（從 log_path 中提取，與 plot_bw_log 邏輯相同）
    match = re.search(r"(\d+\.\d+)TB", log_path)
    capacity_str = f"{float(match.group(1)):.2f}TB" if match else "未知容量"
    print(f"🎯 使用容量為: {capacity_str}")

    plt.figure(figsize=(16, 6))
    ax = plt.gca()
    ax.set_facecolor('white')
    ax.figure.set_facecolor('white')
    ax.ticklabel_format(style='plain', axis='y')

    overall_times_for_avg, overall_metric_values_for_avg = [], [] # 用於計算平均值和最大時間的累積數據
    available_threads = set()

    # First pass to find global_start and available_threads
    global_start = None
    for txt in txt_files:
        filepath = os.path.join(log_path, txt)
        df = load_fio_single_metric_log(filepath, metric_type)
        print(f"DEBUG: Loaded DataFrame for {filepath}:\n{df.head()}") # 偵錯印出 DataFrame 前幾行
        for _, row in df.iterrows():
            available_threads.add(row['thread'])
            if global_start is None or row['time_ms'] < global_start:
                global_start = row['time_ms']

    if not available_threads:
        print(f"❌ No valid thread information found in '{metric_type}' log for {log_path}")
        plt.close()
        return

    selected_thread = 0 if 0 in available_threads else min(available_threads)
    print(f"🔍 Using thread {selected_thread} to plot '{metric_type}' log for {log_path}")

    if global_start is None:
        print(f"⚠️ Start timestamp not found, cannot plot chart for {log_path}")
        plt.close()
        return

    # Second pass for data accumulation and plotting
    # 始終累積所有數據以供「Combined」線條和平均線使用
    for txt in txt_files:
        filepath = os.path.join(log_path, txt)
        df = load_fio_single_metric_log(filepath, metric_type)
        for _, row in df.iterrows():
            if row['thread'] == selected_thread:
                t = (row['time_ms'] - global_start) / 3_600_000  # 毫秒轉小時
                value = row[metric_type]
                if metric_type == 'bw': # 轉換為 MB/s
                    value /= 1024
                overall_times_for_avg.append(t)
                overall_metric_values_for_avg.append(value)

    if show_all_lines:
        # 顯示所有線條的模式：為每個文件繪製獨立線條
        for txt in txt_files:
            filepath = os.path.join(log_path, txt)
            df = load_fio_single_metric_log(filepath, metric_type)
            current_file_times, current_file_metric_values = [], []
            for _, row in df.iterrows():
                if row['thread'] == selected_thread:
                    t = (row['time_ms'] - global_start) / 3_600_000  # 毫秒轉小時
                    value = row[metric_type]
                    if metric_type == 'bw': # 轉換為 MB/s
                        value /= 1024
                    current_file_metric_values.append(value)
                    current_file_times.append(t)
            
            if current_file_times:
                # Plot current file's data
                print(f"DEBUG (show_all_lines=True): Plotting {metric_type} from {txt}. Times (first 5): {current_file_times[:5]}, Values (first 5): {current_file_metric_values[:5]}") # Added debug print
                plt.plot(current_file_times, current_file_metric_values, label=txt, linewidth=0.8, alpha=0.7) # 讓個別線條稍微透明

    else:
        # 只顯示一條合併線的模式：直接繪製所有數據累積後的線條
        if overall_times_for_avg:
            print(f"DEBUG: overall_times_for_avg count: {len(overall_times_for_avg)}") # Added debug print
            print(f"DEBUG (show_all_lines=False): Plotting {metric_type} combined. Times (first 5): {overall_times_for_avg[:5]}, Values (first 5): {overall_metric_values_for_avg[:5]}") # Added debug print
            plt.plot(overall_times_for_avg, overall_metric_values_for_avg, label='Combined', linewidth=1.5, color='blue', marker='o', markersize=4) # 加入標記點

    print(f"DEBUG: Final overall_times_for_avg (first 5): {overall_times_for_avg[:5]}")
    print(f"DEBUG: Final overall_metric_values_for_avg (first 5): {overall_metric_values_for_avg[:5]}")

    if not overall_times_for_avg:
        print(f"⚠️ No valid '{metric_type}' data found for plotting in {log_path}")
        plt.close()
        return

    avg_metric = np.mean(overall_metric_values_for_avg)
    # 設定 Y 軸範圍為平均值的 2.5 倍
    y_max = avg_metric * 2.5
    # 將 y_max 向上取整到最接近的 10 的倍數
    y_max = math.ceil(y_max / 10) * 10
    ax.set_ylim(0, y_max)
    # 設定刻度數量為 5-8 個
    ax.yaxis.set_major_locator(plt.MaxNLocator(nbins=8, steps=[1, 2, 5, 10]))

    # 設定 X 軸自動調整範圍
    if overall_times_for_avg:
        max_time_hours = max(overall_times_for_avg)
        # 設定 X 軸範圍為最大時間的 1.1 倍，但至少為 0.1 小時
        x_max = max(max_time_hours * 1.1, 0.1)
        ax.set_xlim(0, x_max)

        # Simplification: Use AutoLocator and default formatter
        ax.xaxis.set_major_locator(plt.AutoLocator())
    else:
        # 如果沒有數據，設定一個預設範圍
        ax.set_xlim(0, 4) # 預設顯示 4 小時
        ax.xaxis.set_major_locator(plt.MultipleLocator(1)) # 預設每 1 小時一個刻度

    mode = "All Lines" if show_all_lines else "Single Line"
    
    ylabel_map = {
        'bw': 'Performance-Throughput (MB/s)',
        'iops': 'IOPS',
        'lat': 'Total Latency (us)',
        'clat': 'Completion Latency (us)',
        'slat': 'Submission Latency (us)',
    }
    title_map = {
        'bw': 'Bandwidth',
        'iops': 'IOPS',
        'lat': 'Total Latency',
        'clat': 'Completion Latency',
        'slat': 'Submission Latency',
    }
    
    plt.title(f"{title_map.get(metric_type, metric_type.capitalize())} - {os.path.basename(log_path)} ({ 'All Lines' if show_all_lines else 'Single Line'})")
    plt.xlabel("Time (Hours)") # 更新 X 軸標籤為 Time (Hours)
    plt.ylabel(ylabel_map.get(metric_type, 'Value'))
    plt.grid(True, linestyle='--', linewidth=0.5)
    plt.legend()
    # 確保 X 軸標籤可見性
    ax.tick_params(axis='x', labelsize=14, colors='black', labelbottom=True)
    plt.xticks(rotation=0) # 設定 X 軸標籤不旋轉
    ax.autoscale_view() # 確保圖表的視圖限制能夠正確地根據數據調整
    plt.tight_layout()
    mode_suffix = "all_lines" if show_all_lines else "single_line"
    out_file = os.path.join(output_folder, f"{os.path.basename(log_path)}_{prefix.lower()}_{metric_type}_{mode_suffix}_plot.png")
    plt.savefig(out_file)
    print(f"✅ { 'All Lines' if show_all_lines else 'Single Line'} chart ({metric_type}) saved: {out_file}")
    plt.close()

def main():
    results_root = os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')), "results")
    
    # List all result folders for user to choose
    result_folders = sorted([f for f in os.listdir(results_root) if os.path.isdir(os.path.join(results_root, f))], reverse=True)
    
    if not result_folders:
        print("❌ No result folders found. Please run tests to generate results first.")
        return

    print("\n📂 Please select a result folder to analyze:")
    for i, folder in enumerate(result_folders):
        print(f"[{i+1}] {folder}")
    
    while True:
        try:
            choice_folder = int(input("Please enter option number: ").strip())
            if 1 <= choice_folder <= len(result_folders):
                latest_folder = os.path.join(results_root, result_folders[choice_folder-1])
                break
            else:
                print("Invalid choice, please try again.")
        except ValueError:
            print("Please enter a valid number.")

    # Infer product_name from folder name
    product_name_match = re.match(r"^(P\d{4,5}-\w+)", os.path.basename(latest_folder))
    if product_name_match:
        product_name = product_name_match.group(1)
    else:
        product_name = "Unknown_Product" # Default value
        print(f"⚠️ Unable to infer product name from folder name '{os.path.basename(latest_folder)}'. Will use '{product_name}'.")

    # Let user choose chart type to plot
    print("\n📊 Please select chart type to plot:")
    print("[1] Bandwidth chart")
    print("[2] IOPS chart")
    print("[3] Total Latency chart")
    print("[4] Completion Latency chart")
    print("[5] Submission Latency chart")
    print("[6] All charts")
    choice = input("Please enter option (1-6): ").strip()

    # Let user choose display mode
    print("\n📈 Please select display mode:")
    print("[1] All Lines")
    display_choice = input("Please enter option (1): ").strip()

    metrics_to_plot = []
    if choice == "1":
        metrics_to_plot.append('bw')
    elif choice == "2":
        metrics_to_plot.append('iops')
    elif choice == "3":
        metrics_to_plot.append('lat')
    elif choice == "4":
        metrics_to_plot.append('clat')
    elif choice == "5":
        metrics_to_plot.append('slat')
    elif choice == "6":
        metrics_to_plot = ['bw', 'iops', 'lat', 'clat', 'slat']
    else:
        print("❌ 無效的選擇。")
        return

    show_single_line = False # 不再有單一線條模式
    show_all_lines = True # 永遠顯示所有線條模式

    for device_folder in os.listdir(latest_folder):
        device_path = os.path.join(latest_folder, device_folder)
        # 檢查是否為裝置的 precondition_log 資料夾
        if os.path.isdir(device_path) and device_folder.endswith("_precondition_log"):
            for test_type_folder in os.listdir(device_path):
                log_path = os.path.join(device_path, test_type_folder)
                if os.path.isdir(log_path):
                    print(f"\n📊 Processing: {log_path}")
                    for metric in metrics_to_plot:
                        if show_all_lines:
                            _plot_single_metric(log_path, log_path, product_name, "precondition_bw.1", metric, show_all_lines=True)
                            _plot_single_metric(log_path, log_path, product_name, "test_bw.1", metric, show_all_lines=True)

    print("\n✅ Chart plotting complete!")

if __name__ == "__main__":
    main()
