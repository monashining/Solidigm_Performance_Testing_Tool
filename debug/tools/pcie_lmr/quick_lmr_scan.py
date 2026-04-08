#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
快速 PCIe LMR 掃描工具
簡化版本，用於快速執行 PCIe 邊界掃描
"""

import os
import sys
import subprocess
import json
from datetime import datetime

# 添加路徑以導入 device_utils
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))
from devices.device_utils import get_device_info

def get_nvme_bdf(device_name):
    """獲取 NVMe 設備的 BDF"""
    try:
        # 使用 readlink 獲取設備的 PCIe 位址
        device_path = f"/sys/block/{device_name}/device"
        result = subprocess.run(['readlink', device_path], capture_output=True, text=True)
        
        if result.returncode == 0:
            # 從路徑中提取 BDF
            path = result.stdout.strip()
            # 路徑格式通常是: ../../devices/pci0000:00/0000:00:xx.x/...
            import re
            bdf_match = re.search(r'(\d{4}):(\d{2}):(\d{2})\.(\d)', path)
            if bdf_match:
                domain, bus, device_num, function = bdf_match.groups()
                return f"{domain}:{bus}:{device_num}.{function}"
        
        # 嘗試另一種方法：直接讀取 PCIe 位址
        try:
            pci_path = f"/sys/block/{device_name}/device/address"
            with open(pci_path, 'r') as f:
                address = f.read().strip()
                if address:
                    return address
        except:
            pass
        
        return None
        
    except Exception as e:
        print(f"獲取設備 {device_name} 的 BDF 時發生錯誤: {e}")
        return None

def get_device_size(device_name):
    """獲取設備容量"""
    try:
        result = subprocess.run(['lsblk', '-b', '-n', '-o', 'SIZE', f'/dev/{device_name}'], 
                              capture_output=True, text=True)
        if result.returncode == 0:
            size_bytes = int(result.stdout.strip())
            if size_bytes >= 1024**4:  # TB
                size_tb = size_bytes / (1024**4)
                return f"{size_tb:.1f}TB"
            elif size_bytes >= 1024**3:  # GB
                size_gb = size_bytes / (1024**3)
                return f"{size_gb:.1f}GB"
            else:
                return f"{size_bytes}B"
        return "Unknown"
    except Exception as e:
        return "Unknown"

def list_nvme_devices():
    """列出所有 NVMe 設備及其 BDF、型號、外形規格和容量"""
    devices = []
    
    try:
        # 使用 device_utils.py 中的方法獲取設備信息
        device_info_list = get_device_info()
        
        for device_info in device_info_list:
            device_name = device_info['name']
            device_path = f"/dev/{device_name}"
            
            # 只處理 NVMe 設備
            if device_name.startswith('nvme'):
                bdf = get_nvme_bdf(device_name)
                model = device_info.get('model', 'Unknown Model')
                size = get_device_size(device_name)
                
                # 獲取外形規格
                form_factor = get_form_factor_from_model(model)
                
                devices.append({
                    'device': device_path,
                    'name': device_name,
                    'bdf': bdf,
                    'model': model[:25],  # 限制長度
                    'form_factor': form_factor,
                    'size': size
                })
    
    except Exception as e:
        print(f"偵測設備時發生錯誤: {e}")
        return []
    
    return devices

def get_form_factor_from_model(model):
    """根據型號推斷外形規格"""
    model_lower = model.lower()
    
    # Solidigm 設備的外形規格識別
    if 'sb5phv' in model_lower:  # E1.S (例如: SB5PHV7X076T)
        return "E1.S"
    elif 'sbfpf' in model_lower:  # U.2 (例如: SBFPF2BV614T)
        return "U.2"
    elif 'sb5ph' in model_lower and 'sb5phv' not in model_lower:  # U.2 (例如: SB5PH27X076T)
        return "U.2"
    elif 'solidigm' in model_lower:
        return "NVMe"
    else:
        return "Unknown"

def run_lmr_scan(bdf, output_dir=None):
    """執行 LMR 掃描"""
    if not bdf:
        print("錯誤：無效的 BDF")
        return False
    
    # 如果沒有指定輸出目錄，使用當前腳本所在目錄
    if output_dir is None:
        output_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 檢查 pcilmr 工具
    try:
        result = subprocess.run(['which', 'pcilmr'], capture_output=True, text=True)
        if result.returncode == 0:
            pcilmr_path = result.stdout.strip()
            print(f"✓ 找到 pcilmr: {pcilmr_path}")
        else:
            # 檢查常見位置
            possible_paths = [
                '/usr/local/sbin/pcilmr',
                '/usr/sbin/pcilmr',
                '/usr/bin/pcilmr'
            ]
            
            pcilmr_path = None
            for path in possible_paths:
                if os.path.exists(path):
                    pcilmr_path = path
                    print(f"✓ 在 {path} 找到 pcilmr")
                    break
            
            if not pcilmr_path:
                print("錯誤：未找到 pcilmr 工具")
                print("請先執行 ./setup_lmr_tool.sh 安裝工具")
                return False
    except Exception as e:
        print(f"檢查 pcilmr 工具時發生錯誤: {e}")
        return False
    
    # 創建輸出目錄
    os.makedirs(output_dir, exist_ok=True)
    
    # 生成輸出檔案名稱
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"{output_dir}/lmr_results_{bdf.replace(':', '_')}_{timestamp}"
    
    # 構建命令
    cmd = ['sudo', pcilmr_path, '--margin', bdf]
    
    print(f"執行 LMR 掃描...")
    print(f"BDF: {bdf}")
    print(f"命令: {' '.join(cmd)}")
    print(f"輸出目錄: {output_dir}")
    print(f"結果將保存到: {output_file}")
    
    try:
        # 執行掃描並顯示實時進度
        print("正在執行 LMR 掃描，請稍候...")
        print("掃描過程可能需要幾分鐘時間...")
        print("-" * 50)
        
        # 直接執行命令，讓輸出直接顯示到終端
        result = subprocess.run(cmd, text=True)
        
        if result.returncode == 0:
            print("\n✅ LMR 掃描完成成功")
            
            # 重新執行命令來獲取輸出用於保存
            print("正在保存掃描結果...")
            save_result = subprocess.run(cmd, capture_output=True, text=True)
            
            if save_result.returncode == 0:
                try:
                    # 確保目錄存在
                    os.makedirs(output_dir, exist_ok=True)
                    
                    with open(output_file, 'w') as f:
                        f.write(save_result.stdout)
                    print(f"📁 結果已保存到: {output_file}")
                    
                    # 確認檔案確實存在
                    if os.path.exists(output_file):
                        file_size = os.path.getsize(output_file)
                        print(f"📊 檔案大小: {file_size} bytes")
                    else:
                        print("⚠️ 警告：檔案保存後不存在")
                        
                except Exception as e:
                    print(f"❌ 保存結果檔案時發生錯誤: {e}")
                    print(f"嘗試保存到: {output_file}")
                
                # 顯示結果摘要
                print(f"\n📋 掃描結果摘要:")
                print("-" * 50)
                if save_result.stdout:
                    # 顯示最後幾行結果
                    lines = save_result.stdout.split('\n')
                    summary_lines = lines[-10:] if len(lines) > 10 else lines
                    for line in summary_lines:
                        if line.strip():
                            print(f"  {line.strip()}")
                else:
                    print("  無輸出結果")
            else:
                print("⚠️ 無法獲取掃描結果用於保存")
            
            return True
        else:
            print(f"\n❌ LMR 掃描失敗 (返回碼: {result.returncode})")
            return False
            
    except Exception as e:
        print(f"❌ 執行 LMR 掃描時發生錯誤: {e}")
        return False

def main():
    """主函數"""
    print("快速 PCIe LMR 掃描工具")
    print("=" * 30)
    
    # 偵測設備
    devices = list_nvme_devices()
    
    if not devices:
        print("未偵測到任何 NVMe 設備")
        return
    
    # 顯示設備列表
    print(f"\n偵測到 {len(devices)} 個 NVMe 設備:")
    print("-" * 120)
    print(f"{'編號':<4} {'設備':<12} {'BDF':<12} {'型號':<25} {'外形規格':<8} {'容量':<8} {'狀態'}")
    print("-" * 120)
    for i, device in enumerate(devices, 1):
        status = "✓" if device['bdf'] else "✗"
        model = device.get('model', 'Unknown')[:25]  # 限制型號長度
        form_factor = device.get('form_factor', 'Unknown')[:8]  # 限制外形規格長度
        size = device.get('size', 'Unknown')[:8]  # 限制容量長度
        bdf = device['bdf'] or '無法獲取'
        print(f"{i:<4} {device['device']:<12} {bdf:<12} {model:<25} {form_factor:<8} {size:<8} {status}")
    
    # 選擇設備
    while True:
        try:
            choice = input(f"\n請選擇要掃描的設備 (1-{len(devices)}) 或按 'q' 退出: ").strip()
            
            if choice.lower() == 'q':
                print("退出")
                return
            
            device_index = int(choice) - 1
            if 0 <= device_index < len(devices):
                selected_device = devices[device_index]
                
                if not selected_device['bdf']:
                    print("錯誤：無法獲取該設備的 BDF")
                    continue
                
                # 執行掃描
                success = run_lmr_scan(selected_device['bdf'])
                if success:
                    print("掃描完成")
                else:
                    print("掃描失敗")
                break
            else:
                print(f"請輸入 1 到 {len(devices)} 之間的數字")
                
        except ValueError:
            print("請輸入有效的數字")
        except KeyboardInterrupt:
            print("\n操作已取消")
            return

if __name__ == "__main__":
    main()