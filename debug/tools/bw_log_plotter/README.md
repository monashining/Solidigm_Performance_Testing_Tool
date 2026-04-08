# FIO Bandwidth Log 繪圖工具

這個工具可以幫您分析和可視化 FIO bw_log 數據，生成頻寬趨勢圖。

## 功能特點

- 📊 解析 FIO bw_log 檔案格式
- 📈 繪製頻寬趨勢圖
- 📋 顯示統計數據（平均值、最大值、最小值）
- 🔄 支援多檔案對比模式
- 💾 自動保存高解析度圖表

## 使用方法

### 1. 基本用法

```bash
# 繪製單一 bw_log 檔案
python3 bw_log_plotter.py -i /path/to/test_bw.log

# 繪製目錄中所有 bw_log 檔案
python3 bw_log_plotter.py -i /path/to/results/

# 對比模式（多檔案在同一圖表中）
python3 bw_log_plotter.py -i /path/to/results/ -c
```

### 2. 進階選項

```bash
# 指定輸出檔案
python3 bw_log_plotter.py -i test_bw.log -o bandwidth_plot.png

# 指定圖表標題
python3 bw_log_plotter.py -i test_bw.log -t "128KB Sequential Write"

# 指定輸出目錄
python3 bw_log_plotter.py -i /path/to/results/ -o /path/to/plots/
```

### 3. 參數說明

- `-i, --input`: 輸入的 bw_log 檔案或目錄
- `-o, --output`: 輸出圖表檔案或目錄
- `-t, --title`: 圖表標題
- `-c, --compare`: 對比模式（繪製多個檔案）

## 範例

### 範例 1: 繪製單一測試結果
```bash
python3 bw_log_plotter.py -i 128KB_Seq_Write_bw.log -t "128KB Sequential Write"
```

### 範例 2: 對比多個測試
```bash
python3 bw_log_plotter.py -i ./results/ -c -o comparison_plot.png
```

### 範例 3: 批量處理
```bash
python3 bw_log_plotter.py -i ./results/ -o ./plots/
```

## 輸出檔案

- 單一檔案模式：`{原檔名}_plot.png`
- 對比模式：`bandwidth_comparison.png`
- 批量模式：在指定目錄中生成多個圖表

## 依賴套件

```bash
pip install pandas matplotlib
```

## 注意事項

- 支援標準 FIO bw_log 格式
- 圖表會顯示平均頻寬線
- 自動計算統計數據
- 支援中文字體顯示
