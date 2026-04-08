#!/bin/bash
# PCIe LMR 工具設置腳本

echo "設置 PCIe LMR Debug 工具..."

# 設置執行權限
chmod +x *.py *.sh
echo "執行權限已設置完成"

# 檢查 pcilmr 工具
echo "檢查 pcilmr 工具..."
if command -v pcilmr &> /dev/null; then
    pcilmr_path=$(which pcilmr)
    echo "✓ pcilmr 工具已安裝: $pcilmr_path"
elif [ -f "/usr/local/sbin/pcilmr" ]; then
    # 如果在 /usr/local/sbin 找到，添加到 PATH
    pcilmr_path="/usr/local/sbin/pcilmr"
    echo "✓ 在 /usr/local/sbin 找到 pcilmr"
    echo "建議將 /usr/local/sbin 添加到 PATH，或使用完整路徑："
    echo "  sudo /usr/local/sbin/pcilmr --scan"
else
    echo "⚠️ pcilmr 工具未安裝，正在嘗試安裝..."
    
    # 嘗試編譯安裝 pciutils >= 3.10
    echo "正在從源碼編譯安裝 pciutils..."
    
    # 安裝編譯依賴
    if command -v yum &> /dev/null; then
        echo "安裝編譯依賴..."
        sudo yum install -y git gcc make zlib-devel
    elif command -v apt-get &> /dev/null; then
        echo "安裝編譯依賴..."
        sudo apt-get update && sudo apt-get install -y git gcc make zlib1g-dev
    fi
    
    # 創建源碼目錄
    INSTALL_DIR="/usr/local/src"
    sudo mkdir -p $INSTALL_DIR
    cd $INSTALL_DIR
    
    # 克隆源碼
    if [ -d "pciutils" ]; then
        echo "源碼目錄已存在，更新..."
        cd pciutils
        sudo git pull
    else
        echo "克隆 pciutils 源碼..."
        sudo git clone https://github.com/pciutils/pciutils.git
        cd pciutils
    fi
    
    # 編譯並安裝
    echo "編譯中..."
    sudo make
    
    echo "安裝中..."
    sudo make install
    
    # 更新 library cache
    sudo ldconfig
    
    # 再次檢查
    if command -v pcilmr &> /dev/null || [ -f "/usr/local/sbin/pcilmr" ]; then
        echo "✓ pcilmr 工具已成功安裝"
        pcilmr_path=$(which pcilmr 2>/dev/null || echo "/usr/local/sbin/pcilmr")
        echo "  位置: $pcilmr_path"
    else
        echo "❌ 編譯安裝失敗"
        echo "請手動執行："
        echo "  cd /usr/local/src"
        echo "  sudo git clone https://github.com/pciutils/pciutils.git"
        echo "  cd pciutils"
        echo "  sudo make"
        echo "  sudo make install"
        exit 1
    fi
fi

# 檢查 Python 依賴
echo "檢查 Python 依賴..."
if command -v python3 &> /dev/null; then
    echo "✓ Python 依賴檢查通過"
else
    echo "❌ Python3 未安裝"
    exit 1
fi

echo "設置完成！"
