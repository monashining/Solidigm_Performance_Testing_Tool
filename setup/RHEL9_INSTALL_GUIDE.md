# RHEL 9.4 Python 套件安裝指南

## 問題說明

在 RHEL 9.4 上使用 `pip3 install` 或 `python3 -m pip install` 安裝套件時，可能會遇到以下錯誤：

```
error: externally-managed-environment
```

這是因為 RHEL 9.4 的 Python 環境管理策略改變，預設不允許直接安裝到系統 Python 環境。

## 解決方案

### 方法 1: 使用 --break-system-packages 參數（推薦）

```bash
# 升級 pip
python3 -m pip install --upgrade pip --break-system-packages

# 安裝套件
python3 -m pip install --break-system-packages pandas numpy openpyxl matplotlib psutil

# 或使用 requirements.txt
python3 -m pip install --break-system-packages -r setup/requirements.txt
```

### 方法 2: 使用 setup.sh（推薦，已整合 RHEL 9 支援）

```bash
# 執行完整的環境安裝腳本（需要 root 權限）
sudo ./setup/setup.sh
```

`setup.sh` 會自動檢測 RHEL 9+ 系統，並使用正確的參數安裝所有依賴和 Python 套件。

### 方法 3: 使用 --user 參數（安裝到用戶目錄）

```bash
python3 -m pip install --user pandas numpy openpyxl matplotlib psutil
```

**注意：** 使用 `--user` 時，請確保 `~/.local/bin` 在您的 PATH 環境變數中：

```bash
export PATH=$PATH:~/.local/bin
echo 'export PATH=$PATH:~/.local/bin' >> ~/.bashrc
```

### 方法 4: 使用虛擬環境（最安全，適合開發環境）

```bash
# 創建虛擬環境
python3 -m venv venv

# 啟用虛擬環境
source venv/bin/activate

# 安裝套件
pip install -r setup/requirements.txt
```

## 安裝系統依賴

在安裝 Python 套件之前，請確保已安裝必要的系統依賴：

```bash
sudo dnf install -y python3-devel gcc gcc-c++ make openssl-devel zlib-devel libffi-devel
```

## 驗證安裝

執行以下命令驗證套件是否正確安裝：

```bash
python3 -c "import pandas, numpy, openpyxl, matplotlib, psutil; print('所有套件安裝成功！')"
```

## 常見問題

### Q: 仍然出現 externally-managed-environment 錯誤？

A: 確保使用 `--break-system-packages` 參數，或使用 `--user` 參數安裝到用戶目錄。

### Q: 編譯錯誤（如 numpy）？

A: 安裝編譯依賴：
```bash
sudo dnf install -y python3-devel gcc gcc-c++ make
```

### Q: SSL 相關錯誤？

A: 安裝 OpenSSL 開發套件：
```bash
sudo dnf install -y openssl-devel
```

## 更新 setup.sh

專案的 `setup/setup.sh` 已更新，會自動檢測 RHEL 9+ 並使用 `--break-system-packages` 參數。您可以執行：

```bash
sudo ./setup/setup.sh
```

這會自動處理所有依賴安裝。

