# Precondition Time Check 工具

這個工具用於檢查和驗證 SSD precondition 的執行時間。

## 功能特點

- 🔍 自動偵測可用設備
- 🎯 互動式選擇設備和產品配置
- ⚙️ JSON 配置化（無需修改程式碼）
- 📊 自動生成頻寬趨勢圖
- 📋 Steady State 檢測（SNIA/JEDEC 標準）
- 💾 完整的測試日誌

## 安裝依賴

```bash
pip install pandas matplotlib numpy
```

## 使用方法

### 1. 基本使用

```bash
cd debug/tools/preconditioning_time_check
python3 precondition_time_check.py
```

### 2. 配置產品參數

編輯 `precondition_config.json` 來設定不同產品的測試參數：

```json
{
    "P1010-U2-PCIE5-15.36TB": {
        "block_sizes": ["4k", "16k", "32k"],
        "configs": {
            "4k": {
                "runtime": 570000,
                "numjobs": 8,
                "iodepth": 256
            }
        }
    }
}
```

### 3. 執行流程

1. **選擇設備**：工具會列出所有可用設備
2. **選擇產品**：選擇要測試的產品配置
3. **自動執行**：
   - 格式化設備
   - Fill Device 階段
   - 依產品配置執行 Random Write
   - 生成圖表和報告

## 輸出檔案

執行後會產生：

```
precondition_YYYYMMDD_HHMMSS/
├── fill_bw.bw.0.log
├── random_bw_4k.bw.*.log
├── random_bw_16k.bw.*.log
├── bandwidth_plot_4k.png
├── bandwidth_plot_16k.png
└── summary.txt
```

## 注意事項

- ⚠️ 此工具會格式化選定的設備，請確認選擇正確的設備
- ⏱️ 測試時間較長，請確保有足夠時間完成
- 💾 確保有足夠的儲存空間保存 log 檔案
- 🔧 可在 JSON 配置中調整 runtime 參數

## 新增產品配置

在 `precondition_config.json` 中添加新的產品配置：

```json
{
    "產品名稱": {
        "block_sizes": ["4k", "8k"],
        "configs": {
            "4k": {
                "runtime": 時間（秒）,
                "numjobs": 8,
                "iodepth": 256
            }
        }
    }
}
```
