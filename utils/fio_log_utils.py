import os
import pandas as pd
import matplotlib.pyplot as plt

def load_fio_log(log_path, col_name):
    df = pd.read_csv(log_path, comment='#', header=None, names=['time_ms', col_name, 'thread'])
    return df

def load_and_merge_logs(base_log_path):
    bw_df = load_fio_log(base_log_path + '.bw.log', 'bw')
    iops_df = load_fio_log(base_log_path + '.iops.log', 'iops')
    lat_df = load_fio_log(base_log_path + '.lat.log', 'lat')
    merged = bw_df.merge(iops_df, on=['time_ms', 'thread']).merge(lat_df, on=['time_ms', 'thread'])
    
    # 檢查是否存在 slat 和 clat 日誌檔案（QoS 模式）
    if os.path.exists(base_log_path + '.slat.log'):
        slat_df = load_fio_log(base_log_path + '.slat.log', 'slat')
        merged = merged.merge(slat_df, on=['time_ms', 'thread'])
    
    if os.path.exists(base_log_path + '.clat.log'):
        clat_df = load_fio_log(base_log_path + '.clat.log', 'clat')
        merged = merged.merge(clat_df, on=['time_ms', 'thread'])
    
    return merged

def plot_all_metrics(merged, output_path, title):
    # 計算子圖數量
    has_slat = 'slat' in merged.columns
    has_clat = 'clat' in merged.columns
    subplot_count = 3 + (1 if has_slat else 0) + (1 if has_clat else 0)
    
    plt.figure(figsize=(18, 3 * subplot_count))
    
    # Bandwidth
    plt.subplot(subplot_count, 1, 1)
    plt.plot(merged['time_ms']/3600000, merged['bw'], label='Bandwidth (MB/s)', color='tab:blue')
    plt.ylabel('Bandwidth (MB/s)')
    plt.legend()
    plt.title(title)

    # IOPS
    plt.subplot(subplot_count, 1, 2)
    plt.plot(merged['time_ms']/3600000, merged['iops'], label='IOPS', color='tab:orange')
    plt.ylabel('IOPS')
    plt.legend()

    # Total Latency
    plt.subplot(subplot_count, 1, 3)
    plt.plot(merged['time_ms']/3600000, merged['lat'], label='Total Latency (us)', color='tab:green')
    plt.ylabel('Latency (us)')
    plt.legend()
    
    subplot_idx = 4
    
    # Submission Latency (if available)
    if has_slat:
        plt.subplot(subplot_count, 1, subplot_idx)
        plt.plot(merged['time_ms']/3600000, merged['slat'], label='Submission Latency (us)', color='tab:red')
        plt.ylabel('Latency (us)')
        plt.legend()
        subplot_idx += 1
    
    # Completion Latency (if available)
    if has_clat:
        plt.subplot(subplot_count, 1, subplot_idx)
        plt.plot(merged['time_ms']/3600000, merged['clat'], label='Completion Latency (us)', color='tab:purple')
        plt.ylabel('Latency (us)')
        plt.legend()
        subplot_idx += 1

    plt.xlabel('Time (Hours)')
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()

def analyze_all_precondition_logs(parent_log_folder):
    for subfolder in os.listdir(parent_log_folder):
        log_path = os.path.join(parent_log_folder, subfolder)
        if os.path.isdir(log_path):
            base_log_path = os.path.join(log_path, 'precondition_bw.1.log')
            # 只取 base，不帶副檔名
            base_log_path = base_log_path.replace('precondition_bw.1.log', 'precondition_bw.1.log')
            # 檢查三個 log 檔案是否都存在
            bw_log = base_log_path + '.bw.log'
            iops_log = base_log_path + '.iops.log'
            lat_log = base_log_path + '.lat.log'
            if not (os.path.exists(bw_log) and os.path.exists(iops_log) and os.path.exists(lat_log)):
                print(f'❌ 缺少 FIO log 檔案於 {log_path}，略過')
                continue
            try:
                merged = load_and_merge_logs(base_log_path)
                plot_all_metrics(merged, os.path.join(log_path, 'precondition_all_metrics.png'), f'Precondition All Metrics - {subfolder}')
                print(f'✅ 完成: {log_path}')
            except Exception as e:
                print(f'❌ 分析失敗: {log_path}，錯誤: {e}') 