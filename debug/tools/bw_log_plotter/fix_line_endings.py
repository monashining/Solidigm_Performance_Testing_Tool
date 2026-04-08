#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修復 shell 腳本的行尾符號問題（CRLF -> LF）
"""

import os
import sys

def fix_line_endings(file_path):
    """將文件的 CRLF 轉換為 LF"""
    try:
        # 讀取文件（二進制模式以保留原始內容）
        with open(file_path, 'rb') as f:
            content = f.read()
        
        # 檢查是否有 CRLF
        if b'\r\n' in content:
            print(f"發現 CRLF 行尾符號，正在修復: {file_path}")
            # 替換 CRLF 為 LF
            content = content.replace(b'\r\n', b'\n')
            
            # 寫回文件
            with open(file_path, 'wb') as f:
                f.write(content)
            print(f"✅ 已修復: {file_path}")
            return True
        else:
            print(f"✓ 文件已使用 LF 行尾符號: {file_path}")
            return False
    except Exception as e:
        print(f"❌ 修復失敗: {e}")
        return False

if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    target_file = os.path.join(script_dir, "plot_bandwidth.sh")
    
    if not os.path.exists(target_file):
        print(f"❌ 文件不存在: {target_file}")
        sys.exit(1)
    
    fix_line_endings(target_file)
    
    # 確保文件有執行權限
    os.chmod(target_file, 0o755)
    print(f"✅ 已設定執行權限: {target_file}")

