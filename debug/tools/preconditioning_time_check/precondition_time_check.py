#!/usr/bin/env python3
import os
import sys
import time
import subprocess
import json
import re
from datetime import datetime
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import glob

# 添加路徑以導入 device_utils
# 從 debug/tools/preconditioning_time_check/ 回到專案根目錄
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.append(project_root)
from devices.device_utils import list_all_devices

# === User Configuration ===
# 互動式選擇設備，不需要修改程式
print("=" * 80)
print("Precondition Time Check 工具")
print("=" * 80)

# 檢查必要的依賴
try:
    import pandas as pd
    import matplotlib.pyplot as plt
    import numpy as np
except ImportError as e:
    print(f"❌ 缺少必要的 Python 套件: {e}")
    print("請執行: pip install pandas matplotlib numpy")
    sys.exit(1)

# 列出可用設備
try:
    available_devices = list_all_devices()
    if not available_devices:
        print("❌ 沒有找到可用的存儲設備")
        sys.exit(1)
except Exception as e:
    print(f"❌ 無法列出設備: {e}")
    sys.exit(1)

# 讓用戶選擇設備
print("\n請選擇要測試的設備：")
for i, device_info in enumerate(available_devices):
    device = device_info['name']
    print(f"  [{i}] {device}")

while True:
    try:
        choice = input("\n請輸入設備編號: ").strip()
        device_index = int(choice)
        if 0 <= device_index < len(available_devices):
            selected_device = available_devices[device_index]
            DEVICE = f"/dev/{selected_device['name']}"
            print(f"\n✓ 已選擇設備: {DEVICE}")
            print(f"  設備名稱: {selected_device['name']}")
            break
        else:
            print(f"❌ 無效的編號，請輸入 0 到 {len(available_devices)-1}")
    except ValueError:
        print("❌ 請輸入有效的數字")
    except KeyboardInterrupt:
        print("\n操作已取消")
        sys.exit(0)

# === 載入 Precondition 配置 ===
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "precondition_config.json")

print("\n請選擇產品配置：")
try:
    with open(CONFIG_FILE, 'r') as f:
        configs = json.load(f)
    
    products = list(configs.keys())
    for i, product in enumerate(products):
        print(f"  [{i}] {product}")
    
    while True:
        try:
            product_choice = input("\n請輸入產品編號: ").strip()
            product_index = int(product_choice)
            if 0 <= product_index < len(products):
                selected_product = products[product_index]
                BLOCK_SIZES = configs[selected_product]["block_sizes"]
                BLOCK_CONFIG = configs[selected_product]["configs"]
                print(f"\n✓ 已選擇產品: {selected_product}")
                print(f"  將測試的 block sizes: {', '.join(BLOCK_SIZES)}")
                
                # 選擇 log 記錄間隔
                print("\n請選擇 log 記錄間隔：")
                print("  [1] 1 秒 (1000 ms) - 詳細數據，適合詳細分析")
                print("  [2] 10 秒 (10000 ms) - 標準間隔")
                print("  [3] 30 秒 (30000 ms) - 快速記錄，減少數據量")
                print("  [4] 60 秒 (60000 ms) - 長間隔，最少數據量")
                
                while True:
                    try:
                        interval_choice = input("\n請選擇間隔 (1-4，預設 1): ").strip() or "1"
                        interval_map = {
                            "1": 1000,
                            "2": 10000,
                            "3": 30000,
                            "4": 60000
                        }
                        if interval_choice in interval_map:
                            LOG_INTERVAL_MS = interval_map[interval_choice]
                            print(f"\n✓ 已選擇: {LOG_INTERVAL_MS}ms (每 {LOG_INTERVAL_MS/1000} 秒記錄一次)")
                            break
                        else:
                            print("❌ 無效選擇，請輸入 1-4")
                    except KeyboardInterrupt:
                        print("\n操作已取消")
                        sys.exit(0)
                break
            else:
                print(f"❌ 無效的編號，請輸入 0 到 {len(products)-1}")
        except ValueError:
            print("❌ 請輸入有效的數字")
        except KeyboardInterrupt:
            print("\n操作已取消")
            sys.exit(0)
except FileNotFoundError:
    print(f"⚠️ 找不到配置檔案: {CONFIG_FILE}")
    print("使用預設配置...")
    BLOCK_SIZES = ["4k", "16k", "32k"]
    BLOCK_CONFIG = {
        "4k": {"runtime": 570000, "numjobs": 8, "iodepth": 256},
        "16k": {"runtime": 390000, "numjobs": 8, "iodepth": 256},
        "32k": {"runtime": 216000, "numjobs": 8, "iodepth": 256},
    }
    
    # 預設配置時也要選擇 log 間隔
    print("\n請選擇 log 記錄間隔：")
    print("  [1] 1 秒 (1000 ms) - 詳細數據，適合詳細分析")
    print("  [2] 10 秒 (10000 ms) - 標準間隔")
    print("  [3] 30 秒 (30000 ms) - 快速記錄，減少數據量")
    print("  [4] 60 秒 (60000 ms) - 長間隔，最少數據量")
    
    while True:
        try:
            interval_choice = input("\n請選擇間隔 (1-4，預設 1): ").strip() or "1"
            interval_map = {
                "1": 1000,
                "2": 10000,
                "3": 30000,
                "4": 60000
            }
            if interval_choice in interval_map:
                LOG_INTERVAL_MS = interval_map[interval_choice]
                print(f"\n✓ 已選擇: {LOG_INTERVAL_MS}ms (每 {LOG_INTERVAL_MS/1000} 秒記錄一次)")
                break
            else:
                print("❌ 無效選擇，請輸入 1-4")
        except KeyboardInterrupt:
            print("\n操作已取消")
            sys.exit(0)
except json.JSONDecodeError as e:
    print(f"❌ 配置檔案格式錯誤: {e}")
    sys.exit(1)

LOG_DIR = os.path.join(SCRIPT_DIR, f"precondition_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
FILL_LOG = os.path.join(LOG_DIR, "fill_bw")
RND_LOG = os.path.join(LOG_DIR, "random_bw")
CHECK_INTERVAL = 600  # seconds
STEADY_STATE_WINDOW = 3600  # seconds = latest one hour 
STEADY_STATE_TOLERANCE = 0.1  # 10%

# 確保日誌目錄存在
os.makedirs(LOG_DIR, exist_ok=True)
print(f"[INFO] 日誌目錄: {LOG_DIR}")
print(f"[INFO] 當前工作目錄: {os.getcwd()}")

# === Format Device ===
print("[INFO] Formatting device before preconditioning...")
subprocess.run(["nvme", "format", DEVICE, "-n1", "-s1", "-f"])

# === 1. Fill Device Phase ===
print("[INFO] Starting Fill Device phase...")
subprocess.run([
    "fio", "--name=fill_device",
    f"--filename={DEVICE}",
    "--rw=write", "--bs=128k", "--iodepth=128", "--numjobs=1",
    "--size=100%", "--direct=1",
    "--group_reporting",
    "--ioengine=libaio",
    f"--write_bw_log={FILL_LOG}", "--log_avg_msec=1000"
])

# === 2. Random Write Until Steady State ===
# BLOCK_SIZES 和 BLOCK_CONFIG 會從 JSON 配置文件中載入

def load_bw_log(log_path):
    # 正確分隔符號：逗號+可選空白
    df = pd.read_csv(log_path, sep=r',\\s*', header=None, names=['time_ms', 'bw_kb', 'job_id', 'x', 'y'], engine='python')
    df['time_sec'] = df['time_ms'] / 1000
    df['bw_mb'] = df['bw_kb'] / 1024
    return df

def load_bw_logs(log_paths):
    # 載入多個 log 並合併 bandwidth
    dfs = []
    for idx, p in enumerate(log_paths):
        df = load_bw_log(p)
        # 將 time_ms 四捨五入到最近 10 秒
        df['time_ms'] = (df['time_ms'] // 10000) * 10000
        df = df.groupby('time_ms', as_index=False).agg({'bw_kb': 'mean'})
        df = df.rename(columns={'bw_kb': f'bw_kb_{idx}'})
        dfs.append(df)
    # 以 time_ms 為 key 合併
    df_merged = dfs[0]
    for df in dfs[1:]:
        df_merged = pd.merge(df_merged, df, on='time_ms', how='inner')
    # 將所有 bw_kb_* 欄位相加
    bw_cols = [col for col in df_merged.columns if col.startswith('bw_kb')]
    df_merged['bw_kb'] = df_merged[bw_cols].sum(axis=1)
    df_merged = df_merged[['time_ms', 'bw_kb']]
    df_merged = df_merged.sort_values('time_ms').reset_index(drop=True)
    df_merged['time_sec'] = df_merged['time_ms'] / 1000
    df_merged['bw_mb'] = df_merged['bw_kb'] / 1024
    return df_merged

def generate_comprehensive_charts(log_path, output_path, bs):
    """
    生成完整的圖表：Bandwidth, IOPS, Latency
    """
    try:
        # 尋找所有相關的 log 檔案
        pattern_bw = re.compile(rf"^{re.escape(f'random_bw_{bs}')}\.bw\.\d+\.log$")
        pattern_iops = re.compile(rf"^{re.escape(f'random_bw_{bs}')}\.iops\.\d+\.log$")
        pattern_lat = re.compile(rf"^{re.escape(f'random_bw_{bs}')}\.lat\.\d+\.log$")
        
        all_files = os.listdir(log_path)
        
        bw_files = sorted([f for f in all_files if pattern_bw.match(f)])
        iops_files = sorted([f for f in all_files if pattern_iops.match(f)])
        lat_files = sorted([f for f in all_files if pattern_lat.match(f)])
        
        if not bw_files:
            print(f"⚠️ 沒有找到 bandwidth log 檔案: random_bw_{bs}")
            return
        
        # 載入數據
        bw_data = []
        iops_data = []
        lat_data = []
        
        for f in bw_files:
            df = pd.read_csv(os.path.join(log_path, f), comment='#', header=None, 
                           names=['time_ms', 'bw_kb', 'thread', 'x', 'y'],
                           usecols=['time_ms', 'bw_kb', 'thread'])
            bw_data.append(df)
        
        if iops_files:
            for f in iops_files:
                df = pd.read_csv(os.path.join(log_path, f), comment='#', header=None, 
                               names=['time_ms', 'iops', 'thread', 'x', 'y'],
                               usecols=['time_ms', 'iops', 'thread'])
                iops_data.append(df)
        
        if lat_files:
            for f in lat_files:
                df = pd.read_csv(os.path.join(log_path, f), comment='#', header=None, 
                               names=['time_ms', 'lat_us', 'thread', 'x', 'y'],
                               usecols=['time_ms', 'lat_us', 'thread'])
                lat_data.append(df)
        
        # 選擇 thread 0
        def get_thread_0_data(df_list):
            combined = pd.concat(df_list) if df_list else None
            if combined is not None and not combined.empty:
                return combined[combined['thread'] == 0]
            return None
        
        bw_df = get_thread_0_data(bw_data)
        iops_df = get_thread_0_data(iops_data)
        lat_df = get_thread_0_data(lat_data)
        
        # 繪製綜合圖表
        fig, axes = plt.subplots(3, 1, figsize=(16, 12))
        
        # Bandwidth
        if bw_df is not None and not bw_df.empty:
            axes[0].plot(bw_df['time_ms'] / 3600000, bw_df['bw_kb'] / 1024, linewidth=1.5, color='tab:blue')
            axes[0].set_ylabel('Bandwidth (MB/s)', fontsize=12)
            axes[0].set_title(f'Random Write Preconditioning - {bs} Block Size', fontsize=14, fontweight='bold')
            axes[0].grid(True, linestyle='--', linewidth=0.5)
            
            # 設定 Y 軸範圍
            if not bw_df.empty:
                avg_bw = (bw_df['bw_kb'] / 1024).mean()
                y_max = avg_bw * 2.5
                import math
                y_max = math.ceil(y_max / 10) * 10
                axes[0].set_ylim(0, max(y_max, 100))
        
        # IOPS
        if iops_df is not None and not iops_df.empty:
            axes[1].plot(iops_df['time_ms'] / 3600000, iops_df['iops'], linewidth=1.5, color='tab:orange')
            axes[1].set_ylabel('IOPS', fontsize=12)
            axes[1].grid(True, linestyle='--', linewidth=0.5)
        
        # Latency
        if lat_df is not None and not lat_df.empty:
            axes[2].plot(lat_df['time_ms'] / 3600000, lat_df['lat_us'], linewidth=1.5, color='tab:green')
            axes[2].set_ylabel('Latency (µs)', fontsize=12)
            axes[2].set_xlabel('Time (Hours)', fontsize=12)
            axes[2].grid(True, linestyle='--', linewidth=0.5)
        
        plt.tight_layout()
        
        # 儲存圖表
        comprehensive_plot_path = os.path.join(output_path, f'comprehensive_plot_{bs}.png')
        plt.savefig(comprehensive_plot_path, dpi=300, bbox_inches='tight')
        print(f"✅ 綜合圖表已儲存: {comprehensive_plot_path}")
        plt.close()
        
    except Exception as e:
        print(f"⚠️ 生成綜合圖表時發生錯誤: {e}")
        import traceback
        traceback.print_exc()

def plot_bandwidth(fill_df, rnd_df, output_path):
    plt.figure(figsize=(12, 6))
    if fill_df is not None:
        plt.plot(fill_df['time_sec']/3600, fill_df['bw_mb'], label='Fill Device', alpha=0.5)
        last_fill = fill_df['time_sec'].max()
        plt.axvspan(0, last_fill/3600, color='gray', alpha=0.2, label='Fill Phase')
    else:
        last_fill = 0

    rnd_df['time_hr'] = (rnd_df['time_sec'] + last_fill) / 3600
    plt.plot(rnd_df['time_hr'], rnd_df['bw_mb'], label='Random Write')
    
    plt.xlabel("Time (Hour)")
    plt.ylabel("Bandwidth (MB/s)")  # 標籤和數值都用 MB/s
    plt.title("SSD Preconditioning Bandwidth Trend")
    plt.legend()
    plt.grid(True)
    plt.tight_layout()
    plt.savefig(output_path)
    print(f"Plot saved to: {output_path}")
    plt.close()

def check_variation(y):
    max_y = y.max()
    min_y = y.min()
    avg_y = y.mean()
    variation = (max_y - min_y) / avg_y
    return variation, max_y, min_y, avg_y

def check_trending(y, x=None):
    import numpy as np
    if x is None:
        x = np.arange(len(y))
    coef = np.polyfit(x, y, 1)
    trend_line = coef[0] * x + coef[1]
    max_fit = np.max(trend_line)
    min_fit = np.min(trend_line)
    avg_y = np.mean(y)
    trending_metric = (max_fit - min_fit) / avg_y
    return trending_metric, max_fit, min_fit, avg_y

for bs in BLOCK_SIZES:
    try:
        print(f"[INFO] Starting Random Write phase for block size {bs} (fixed runtime)...")
        rnd_log = os.path.join(LOG_DIR, f"random_bw_{bs}")
        total_runtime = 0

        # 取得該 block size 的參數
        config = BLOCK_CONFIG[bs]
        this_runtime = config["runtime"]
        this_numjobs = config["numjobs"]
        this_iodepth = config["iodepth"]

        # 直接執行一次固定時間，不做 steady state 判斷
        print(f"[INFO] Running fio random write for {this_runtime} seconds (bs={bs})...")
        subprocess.run([
            "fio", "--name=random_write",
            f"--filename={DEVICE}",
            f"--rw=randwrite", f"--bs={bs}", f"--iodepth={this_iodepth}", f"--numjobs={this_numjobs}",
            "--direct=1", "--time_based",
            f"--runtime={this_runtime}", "--group_reporting",
            "--ioengine=libaio",
            f"--write_bw_log={rnd_log}", 
            f"--write_iops_log={rnd_log}",
            f"--write_lat_log={rnd_log}",
            f"--log_avg_msec={LOG_INTERVAL_MS}", "--append",
            "--random_generator=tausworthe64"
        ])
        total_runtime += this_runtime
        print(f"[INFO] Random Write for {bs} finished. Total runtime: {total_runtime} seconds (約 {total_runtime/3600:.2f} 小時)")
        # 寫入 summary.txt
        summary_path = os.path.join(LOG_DIR, "summary.txt")
        with open(summary_path, "a") as f:
            f.write(f"Block size: {bs}, Total runtime: {total_runtime} seconds ({total_runtime/3600:.2f} 小時)\n")

        print(f"[INFO] Preconditioning complete for {bs}. Generating plot...")
        # 載入 fill 和 rnd 的 bandwidth 數據
        fill_df = load_bw_log(f"{FILL_LOG}.bw.0.log") if os.path.exists(f"{FILL_LOG}.bw.0.log") else None
        rnd_log_pattern = f"{rnd_log}.bw.*.log"
        rnd_log_files = sorted(glob.glob(rnd_log_pattern))
        if not rnd_log_files:
            raise FileNotFoundError(f"找不到任何 log 檔案: {rnd_log_pattern}")
        rnd_df = load_bw_logs(rnd_log_files)

        plot_bandwidth(fill_df, rnd_df, os.path.join(LOG_DIR, f"bandwidth_plot_{bs}.png"))
        
        # 生成綜合圖表（Bandwidth + IOPS + Latency）
        print(f"[INFO] Generating comprehensive charts for {bs}...")
        generate_comprehensive_charts(LOG_DIR, LOG_DIR, bs)

        # === Steady State 檢查 ===
        # 只針對 random write phase 的 bw_mb 做 SNIA/JEDEC 判斷
        variation, max_bw, min_bw, avg_bw = check_variation(rnd_df['bw_mb'])
        trending, max_fit, min_fit, avg_fit = check_trending(rnd_df['bw_mb'])
        steady_state = (variation <= 0.20) and (trending <= 0.10)
        # 寫入 summary.txt
        summary_path = os.path.join(LOG_DIR, "summary.txt")
        with open(summary_path, "a") as f:
            f.write(f"Block size: {bs}, Total runtime: {total_runtime} seconds ({total_runtime/3600:.2f} 小時)\n")
            f.write(f"  [SNIA/JEDEC Steady State] Variation: {variation:.4f} (Max={max_bw:.2f}, Min={min_bw:.2f}, Avg={avg_bw:.2f})\n")
            f.write(f"  [SNIA/JEDEC Steady State] Trending: {trending:.4f} (MaxFit={max_fit:.2f}, MinFit={min_fit:.2f}, Avg={avg_fit:.2f})\n")
            f.write(f"  [SNIA/JEDEC Steady State] Result: {'PASS' if steady_state else 'FAIL'}\n")
            f.write(f"  Note: Steady state = (Variation ≤ 0.20) AND (Trending ≤ 0.10)\n\n")

        # === 自動執行對應 block size 的 fio 測試腳本 ===
        fio_pattern = f"fio_script/*{bs}*.fio"
        fio_scripts = sorted(glob.glob(fio_pattern))
        for fio_script in fio_scripts:
            print(f"[INFO] 執行 {fio_script} ...")
            subprocess.run(["fio", fio_script])

    except Exception as e:
        print(f"[ERROR] {bs} 階段發生錯誤：{e}")
        continue  # 讓後面的 block size 繼續執行

print(f"[DONE] All steps finished. Logs and graphs stored in {LOG_DIR}")
