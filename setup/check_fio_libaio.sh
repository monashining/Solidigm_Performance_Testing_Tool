#!/bin/bash

# 快速檢查 fio 和 libaio 狀態的腳本

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo "=========================================="
echo "檢查 FIO 和 libaio 狀態"
echo "=========================================="

# 1. 檢查 fio 是否可用
echo -e "\n${YELLOW}1. 檢查 fio 命令...${NC}"
if command -v fio >/dev/null 2>&1; then
    FIO_PATH=$(which fio)
    echo -e "${GREEN}✅ 找到 fio: $FIO_PATH${NC}"
    fio --version
else
    echo -e "${RED}❌ 找不到 fio 命令${NC}"
    echo -e "${YELLOW}請檢查 PATH 或重新安裝 fio${NC}"
    exit 1
fi

# 2. 檢查 PATH
echo -e "\n${YELLOW}2. 檢查 PATH...${NC}"
echo "PATH: $PATH"
if [[ ":$PATH:" == *":/usr/local/bin:"* ]]; then
    echo -e "${GREEN}✅ PATH 包含 /usr/local/bin${NC}"
else
    echo -e "${YELLOW}⚠️ PATH 不包含 /usr/local/bin${NC}"
    export PATH="/usr/local/bin:$PATH"
    echo -e "${GREEN}已臨時添加到 PATH${NC}"
fi

# 3. 檢查 libaio 庫文件
echo -e "\n${YELLOW}3. 檢查 libaio 庫文件...${NC}"
libaio_found=false
for lib_path in /usr/local/lib/libaio.so* /usr/lib64/libaio.so* /usr/lib/libaio.so*; do
    if ls $lib_path >/dev/null 2>&1; then
        echo -e "${GREEN}✅ 找到: $lib_path${NC}"
        libaio_found=true
    fi
done
if [ "$libaio_found" = "false" ]; then
    echo -e "${RED}❌ 未找到 libaio 庫文件${NC}"
fi

# 4. 檢查 libaio 頭文件
echo -e "\n${YELLOW}4. 檢查 libaio 開發文件...${NC}"
if [ -f /usr/include/libaio.h ] || [ -f /usr/local/include/libaio.h ]; then
    echo -e "${GREEN}✅ 找到 libaio.h${NC}"
else
    echo -e "${YELLOW}⚠️ 未找到 libaio.h（可能需要安裝 libaio-devel）${NC}"
fi

# 5. 檢查 fio 支援的引擎
echo -e "\n${YELLOW}5. 檢查 fio 支援的 I/O 引擎...${NC}"
echo "可用的引擎："
fio --enghelp 2>/dev/null | head -n 20

if fio --enghelp 2>/dev/null | grep -q '^libaio'; then
    echo -e "\n${GREEN}✅ fio 支援 libaio 引擎${NC}"
    exit 0
else
    echo -e "\n${RED}❌ fio 不支援 libaio 引擎${NC}"
    echo -e "\n${YELLOW}建議：${NC}"
    echo "1. 檢查 fio 編譯時是否啟用了 libaio"
    echo "2. 重新編譯 fio 並確保 CONFIG_LIBAIO=y"
    echo "3. 確保 libaio 開發文件已安裝"
    exit 1
fi

