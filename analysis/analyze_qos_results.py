#!/usr/bin/env python3
# QoS 結果分析腳本

import os
import json
import pandas as pd
import glob
from datetime import datetime

def find_qos_json_files(result_folder):
    """
    在結果資料夾中尋找所有 QoS 測試的 JSON 檔案
    """
    json_files = glob.glob(os.path.join(result_folder, "fio_*_*.json"))
    return json_files

def parse_qos_json(json_file):
    """
    解析 QoS 測試的 JSON 結果檔案
    """
    try:
        with open(json_file, 'r') as f:
            data = json.load(f)
        
        results = []
        for job in data.get('jobs', []):
            job_name = job.get('jobname', 'unknown')
            
            # 解析讀取延遲
            if 'read' in job:
                read_data = job['read']
                if 'lat_ns' in read_data and 'percentile' in read_data['lat_ns']:
                    percentiles = read_data['lat_ns']['percentile']
                    for percentile, value in percentiles.items():
                        results.append({
                            'test_name': job_name,
                            'operation': 'read',
                            'percentile': float(percentile),
                            'latency_ns': value,
                            'latency_us': value / 1000,
                            'iops': read_data.get('iops', 0),
                            'bw': read_data.get('bw', 0)
                        })
            
            # 解析寫入延遲
            if 'write' in job:
                write_data = job['write']
                if 'lat_ns' in write_data and 'percentile' in write_data['lat_ns']:
                    percentiles = write_data['lat_ns']['percentile']
                    for percentile, value in percentiles.items():
                        results.append({
                            'test_name': job_name,
                            'operation': 'write',
                            'percentile': float(percentile),
                            'latency_ns': value,
                            'latency_us': value / 1000,
                            'iops': write_data.get('iops', 0),
                            'bw': write_data.get('bw', 0)
                        })
        
        return results
    except Exception as e:
        print(f"❌ 解析 JSON 檔案失敗 {json_file}: {e}")
        return []

def analyze_qos_results(result_folder):
    """
    分析 QoS 測試結果
    """
    print(f"🔍 分析 QoS 結果資料夾: {result_folder}")
    
    # 尋找 JSON 檔案
    json_files = find_qos_json_files(result_folder)
    if not json_files:
        print("❌ 找不到 QoS JSON 結果檔案")
        return
    
    print(f"📊 找到 {len(json_files)} 個 JSON 結果檔案")
    
    # 解析所有結果
    all_results = []
    for json_file in json_files:
        results = parse_qos_json(json_file)
        all_results.extend(results)
    
    if not all_results:
        print("❌ 沒有解析到任何結果")
        return
    
    # 轉換為 DataFrame
    df = pd.DataFrame(all_results)
    
    # 儲存詳細結果
    detailed_csv = os.path.join(result_folder, "qos_detailed_latency.csv")
    df.to_csv(detailed_csv, index=False)
    print(f"✅ 詳細延遲結果已儲存至: {detailed_csv}")
    
    # 重點百分位數分析
    key_percentiles = [50, 90, 95, 99, 99.9, 99.99, 99.999, 99.9999, 99.99999, 100]
    key_results = df[df['percentile'].isin(key_percentiles)].copy()
    
    if not key_results.empty:
        # 重新整理為更易讀的格式
        pivot_df = key_results.pivot_table(
            index=['test_name', 'operation'],
            columns='percentile',
            values='latency_us',
            aggfunc='first'
        ).reset_index()
        
        # 重新命名欄位
        pivot_df.columns = ['Test Name', 'Operation'] + [f'P{int(p)}' for p in pivot_df.columns[2:]]
        
        # 儲存重點結果
        summary_csv = os.path.join(result_folder, "qos_latency_summary.csv")
        pivot_df.to_csv(summary_csv, index=False)
        print(f"✅ 重點延遲結果已儲存至: {summary_csv}")
        
        # 顯示結果摘要
        print("\n📈 QoS 延遲分析摘要:")
        print("=" * 80)
        for _, row in pivot_df.iterrows():
            print(f"\n測試: {row['Test Name']} ({row['Operation']})")
            print(f"  P50:  {row.get('P50', 'N/A'):>8.2f} μs")
            print(f"  P90:  {row.get('P90', 'N/A'):>8.2f} μs")
            print(f"  P95:  {row.get('P95', 'N/A'):>8.2f} μs")
            print(f"  P99:  {row.get('P99', 'N/A'):>8.2f} μs")
            print(f"  P99.9: {row.get('P99.9', 'N/A'):>8.2f} μs")
            print(f"  P99.99: {row.get('P99.99', 'N/A'):>8.2f} μs")
    
    return df

def main():
    """
    主函數
    """
    # 尋找最新的 QoS 測試結果資料夾
    current_dir = os.getcwd()
    qos_folders = glob.glob(os.path.join(current_dir, "*_QoS_TestResults_*"))
    
    if not qos_folders:
        print("❌ 找不到 QoS 測試結果資料夾")
        return
    
    # 選擇最新的資料夾
    latest_folder = max(qos_folders, key=os.path.getmtime)
    print(f"📁 使用最新的 QoS 結果資料夾: {latest_folder}")
    
    # 分析結果
    analyze_qos_results(latest_folder)

if __name__ == "__main__":
    main() 