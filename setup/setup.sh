#!/bin/bash

# 設定日誌目錄
LOG_DIR="/root/Solidigm_Performance_Testing_Tool/logs"
SETUP_LOG="$LOG_DIR/Environment_Setup_$(date +%Y%m%d_%H%M%S).log"

# 創建日誌目錄（如果不存在）
mkdir -p "$LOG_DIR"

# 重定向所有輸出到日誌文件
exec > >(tee -a "$SETUP_LOG") 2>&1

# 顯示開始訊息
echo "==========================================="
echo "    Solidigm Performance Testing Tool"
echo "         系統環境安裝腳本"
echo "==========================================="
echo "環境設定日誌將保存在: $SETUP_LOG"

# 設定專案根目錄
PROJECT_ROOT="/root/Solidigm_Performance_Testing_Tool"

# 顏色定義
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 檢查是否為 root 使用者
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}⚠️ 錯誤：請使用 root 權限執行此腳本${NC}"
    echo -e "請使用 sudo 重新執行：${YELLOW}sudo ./setup.sh${NC}"
    exit 1
fi

# 確保 /usr/local/bin 在 PATH 中，讓從源碼安裝的 fio 可以被找到
if ! echo "$PATH" | grep -q "/usr/local/bin"; then
    echo -e "${YELLOW}偵測到 PATH 中缺少 /usr/local/bin，暫時加入當前環境...${NC}"
    export PATH="/usr/local/bin:$PATH"
fi

# 將 /usr/local/bin 永久加入 PATH（支援 SSH 和 GUI 環境）
echo -e "${YELLOW}設定 PATH 環境變數（支援 SSH 和 GUI 桌面環境）...${NC}"

PATH_SETTING='export PATH=/usr/local/bin:$PATH'

# 1. ~/.bash_profile (SSH 互動式登入 shell)
if [ -f /root/.bash_profile ]; then
    if ! grep -q "/usr/local/bin" /root/.bash_profile 2>/dev/null; then
        echo "$PATH_SETTING" >> /root/.bash_profile
        echo -e "${GREEN}✅ 已將 /usr/local/bin 加入 ~/.bash_profile${NC}"
    fi
else
    echo "$PATH_SETTING" >> /root/.bash_profile
    echo -e "${GREEN}✅ 已建立 ~/.bash_profile 並加入 /usr/local/bin 到 PATH${NC}"
fi

# 2. ~/.bashrc (互動式非登入 shell，包括 GUI 終端)
if [ -f /root/.bashrc ]; then
    if ! grep -q "/usr/local/bin" /root/.bashrc 2>/dev/null; then
        echo "$PATH_SETTING" >> /root/.bashrc
        echo -e "${GREEN}✅ 已將 /usr/local/bin 加入 ~/.bashrc${NC}"
    fi
else
    echo "$PATH_SETTING" >> /root/.bashrc
    echo -e "${GREEN}✅ 已建立 ~/.bashrc 並加入 /usr/local/bin 到 PATH${NC}"
fi

# 3. ~/.profile (GUI 桌面環境如 Gnome)
if [ -f /root/.profile ]; then
    if ! grep -q "/usr/local/bin" /root/.profile 2>/dev/null; then
        echo "$PATH_SETTING" >> /root/.profile
        echo -e "${GREEN}✅ 已將 /usr/local/bin 加入 ~/.profile${NC}"
    fi
else
    echo "$PATH_SETTING" >> /root/.profile
    echo -e "${GREEN}✅ 已建立 ~/.profile 並加入 /usr/local/bin 到 PATH${NC}"
fi

# 4. 系統級別配置（所有用戶都能使用，包括 GUI 環境）
SYSTEM_PATH_FILE="/etc/profile.d/local-bin-path.sh"
if [ ! -f "$SYSTEM_PATH_FILE" ]; then
    echo "$PATH_SETTING" > "$SYSTEM_PATH_FILE"
    chmod 644 "$SYSTEM_PATH_FILE"
    echo -e "${GREEN}✅ 已建立系統級 PATH 配置: $SYSTEM_PATH_FILE${NC}"
    echo -e "${GREEN}   這樣所有用戶（包括 GUI 桌面環境）都能找到 /usr/local/bin 中的程式${NC}"
else
    if ! grep -q "/usr/local/bin" "$SYSTEM_PATH_FILE" 2>/dev/null; then
        echo "$PATH_SETTING" >> "$SYSTEM_PATH_FILE"
        echo -e "${GREEN}✅ 已將 /usr/local/bin 加入系統級 PATH 配置${NC}"
    fi
fi

# 創建必要的目錄結構
echo -e "${YELLOW}創建必要的目錄結構...${NC}"
mkdir -p "$PROJECT_ROOT"/{main,scripts,devices,utils,analysis,logs,provisioning,spec_reference,test_cases}

# 檢測操作系統和套件管理器
echo -e "${YELLOW}檢測系統環境...${NC}"

# 使用 Python 腳本進行詳細檢測
DETECTION_SCRIPT="
import sys
import os
sys.path.append('$PROJECT_ROOT')
from utils.os_utils import detect_package_manager, setup_epel_repos

pm_info = detect_package_manager()
print(f'OS_ID={pm_info[\"os_id\"]}')
print(f'VERSION={pm_info[\"version\"]}')
print(f'PACKAGE_MANAGER={pm_info[\"package_manager\"]}')
print(f'REPOS_AVAILABLE={pm_info[\"repos_available\"]}')
print(f'ALTERNATIVE_MANAGERS={\" \".join(pm_info[\"alternative_managers\"])}')
"

# 執行檢測並獲取結果
DETECTION_OUTPUT=$(python3 -c "$DETECTION_SCRIPT" 2>/dev/null)

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ 無法執行系統檢測，使用基本檢測${NC}"
    # Fallback 到基本檢測
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        OS=$NAME
        OS_ID=$ID
        
        # 嘗試檢測套件管理器
        PACKAGE_MANAGER="unknown"
        
        # 首先嘗試 command -v
        if command -v dnf >/dev/null 2>&1; then
            PACKAGE_MANAGER="dnf"
        elif command -v yum >/dev/null 2>&1; then
            PACKAGE_MANAGER="yum"
        elif command -v apt >/dev/null 2>&1; then
            PACKAGE_MANAGER="apt"
        elif command -v pacman >/dev/null 2>&1; then
            PACKAGE_MANAGER="pacman"
        elif command -v zypper >/dev/null 2>&1; then
            PACKAGE_MANAGER="zypper"
        else
            # 如果 command -v 失敗，嘗試直接執行命令
            if dnf --version >/dev/null 2>&1; then
                PACKAGE_MANAGER="dnf"
            elif yum --version >/dev/null 2>&1; then
                PACKAGE_MANAGER="yum"
            elif apt --version >/dev/null 2>&1; then
                PACKAGE_MANAGER="apt"
            elif pacman --version >/dev/null 2>&1; then
                PACKAGE_MANAGER="pacman"
            elif zypper --version >/dev/null 2>&1; then
                PACKAGE_MANAGER="zypper"
            else
                # 最後嘗試檢查常見路徑
                for manager in dnf yum apt pacman zypper; do
                    for path in /usr/bin /bin /usr/sbin /sbin; do
                        if [ -x "$path/$manager" ]; then
                            PACKAGE_MANAGER="$manager"
                            break 2
                        fi
                    done
                done
            fi
        fi
        
        # 檢查套件庫可用性
        REPOS_AVAILABLE="false"
        if [ "$PACKAGE_MANAGER" = "dnf" ] || [ "$PACKAGE_MANAGER" = "yum" ]; then
            if $PACKAGE_MANAGER repolist --enabled 2>/dev/null | grep -q "repo id"; then
                REPOS_AVAILABLE="true"
            fi
        elif [ "$PACKAGE_MANAGER" = "apt" ]; then
            if apt list --upgradable 2>/dev/null >/dev/null; then
                REPOS_AVAILABLE="true"
            fi
        else
            REPOS_AVAILABLE="true"  # 假設其他管理器可用
        fi
        
        VERSION=$VERSION_ID
    else
        echo "無法檢測作業系統類型"
        exit 1
    fi
else
    # 解析檢測結果
    OS_ID=$(echo "$DETECTION_OUTPUT" | grep "OS_ID=" | cut -d'=' -f2)
    VERSION=$(echo "$DETECTION_OUTPUT" | grep "VERSION=" | cut -d'=' -f2)
    PACKAGE_MANAGER=$(echo "$DETECTION_OUTPUT" | grep "PACKAGE_MANAGER=" | cut -d'=' -f2)
    REPOS_AVAILABLE=$(echo "$DETECTION_OUTPUT" | grep "REPOS_AVAILABLE=" | cut -d'=' -f2)
    ALTERNATIVE_MANAGERS=$(echo "$DETECTION_OUTPUT" | grep "ALTERNATIVE_MANAGERS=" | cut -d'=' -f2)
    
    # 設定 OS 變數以保持向後相容
    case $OS_ID in
        "rhel") OS="Red Hat Enterprise Linux" ;;
        "centos") OS="CentOS" ;;
        "rocky") OS="Rocky Linux" ;;
        "almalinux") OS="AlmaLinux" ;;
        "ubuntu") OS="Ubuntu" ;;
        "debian") OS="Debian" ;;
        *) OS="$OS_ID" ;;
    esac
fi

echo "檢測到作業系統: $OS ($OS_ID $VERSION)"
echo "套件管理器: $PACKAGE_MANAGER"
echo "套件庫可用: $REPOS_AVAILABLE"
if [ -n "$ALTERNATIVE_MANAGERS" ]; then
    echo "其他可用管理器: $ALTERNATIVE_MANAGERS"
fi

# 基本工具強化安裝（快速補齊 python3、pip3、fio、nvme-cli）
echo "執行基本工具檢查與安裝..."
case "$PACKAGE_MANAGER" in
    dnf)
        PM_UPDATE="$DNF_CMD makecache"
        PM_INSTALL="$DNF_CMD install -y"
        ;;
    yum)
        PM_UPDATE="$YUM_CMD makecache"
        PM_INSTALL="$YUM_CMD install -y"
        ;;
    apt)
        PM_UPDATE="apt-get update"
        PM_INSTALL="apt-get install -y"
        ;;
    pacman)
        PM_UPDATE="pacman -Sy --noconfirm"
        PM_INSTALL="pacman -S --noconfirm"
        ;;
    zypper)
        PM_UPDATE="zypper refresh"
        PM_INSTALL="zypper install -y"
        ;;
    *)
        PM_UPDATE=":"
        PM_INSTALL=":"
        ;;
esac

# 安裝 python3
if ! command -v python3 >/dev/null 2>&1; then
    echo "未偵測到 python3，嘗試安裝..."
    $PM_UPDATE || true
    $PM_INSTALL python3 || true
fi

# 安裝 pip3
if ! command -v pip3 >/dev/null 2>&1 && ! python3 -m pip --version >/dev/null 2>&1; then
    echo "未偵測到 pip3，嘗試安裝..."
    $PM_UPDATE || true
    case "$PACKAGE_MANAGER" in
        dnf|yum|zypper)
            $PM_INSTALL python3-pip || true
            ;;
        apt)
            $PM_INSTALL python3-pip || true
            ;;
        pacman)
            $PM_INSTALL python-pip || true
            ;;
    esac
fi

# 安裝 fio（若缺少）
if ! command -v fio >/dev/null 2>&1; then
    echo "未偵測到 fio，嘗試從套件庫安裝..."
    $PM_UPDATE || true
    $PM_INSTALL fio || true
fi

# 安裝 nvme-cli（若缺少）
if ! command -v nvme >/dev/null 2>&1; then
    echo "未偵測到 nvme-cli，嘗試安裝..."
    $PM_UPDATE || true
    case "$PACKAGE_MANAGER" in
        dnf|yum|zypper)
            $PM_INSTALL nvme-cli || true
            ;;
        apt)
            $PM_INSTALL nvme-cli || true
            ;;
        pacman)
            $PM_INSTALL nvme-cli || true
            ;;
    esac
fi

# 若為未註冊的 RHEL，禁用 subscription-manager 插件並統一指令變數
SM_DISABLED=""
if [ "$OS_ID" = "rhel" ]; then
    if ! subscription-manager status >/dev/null 2>&1; then
        echo -e "${YELLOW}偵測到 RHEL 未註冊，將禁用 subscription-manager 插件${NC}"
        SM_DISABLED="--disableplugin=subscription-manager"
    fi
fi

# 依據偵測結果建立包管理指令 Wrapper（僅在本腳本內使用）
DNF_CMD="dnf $SM_DISABLED"
YUM_CMD="yum $SM_DISABLED"
APT_CMD="apt-get"
PACMAN_CMD="pacman"
ZYPER_CMD="zypper"

# 設定防止系統睡眠
echo -e "${YELLOW}設定防止系統睡眠...${NC}"

# 檢查套件庫可用性並嘗試修復
echo -e "${YELLOW}檢查套件庫狀態: REPOS_AVAILABLE=$REPOS_AVAILABLE, OS_ID=$OS_ID${NC}"
if [ "$REPOS_AVAILABLE" = "False" ] && [ "$OS_ID" = "rhel" ]; then
    echo -e "${YELLOW}檢測到 RHEL 系統套件庫不可用，嘗試設定 EPEL...${NC}"
    
    # 使用 Python 腳本設定 EPEL
    EPEL_SCRIPT="
import sys
import os
sys.path.append('$PROJECT_ROOT')
from utils.os_utils import setup_epel_repos

success, message = setup_epel_repos()
print(f'EPEL_SETUP_SUCCESS={success}')
print(f'EPEL_MESSAGE={message}')
"
    
    EPEL_OUTPUT=$(python3 -c "$EPEL_SCRIPT" 2>/dev/null)
    if [ $? -eq 0 ]; then
        EPEL_SUCCESS=$(echo "$EPEL_OUTPUT" | grep "EPEL_SETUP_SUCCESS=" | cut -d'=' -f2)
        EPEL_MESSAGE=$(echo "$EPEL_OUTPUT" | grep "EPEL_MESSAGE=" | cut -d'=' -f2)
        
        if [ "$EPEL_SUCCESS" = "True" ]; then
            echo -e "${GREEN}✅ $EPEL_MESSAGE${NC}"
            # 重新檢測套件庫可用性
            echo -e "${YELLOW}重新檢測套件庫可用性...${NC}"
            REPOS_CHECK_SCRIPT="
import sys
import os
sys.path.append('$PROJECT_ROOT')
from utils.os_utils import check_repos_available

repos_available = check_repos_available('$PACKAGE_MANAGER')
print(f'REPOS_AVAILABLE={repos_available}')
"
            REPOS_OUTPUT=$(python3 -c "$REPOS_CHECK_SCRIPT" 2>/dev/null)
            if [ $? -eq 0 ]; then
                NEW_REPOS_AVAILABLE=$(echo "$REPOS_OUTPUT" | grep "REPOS_AVAILABLE=" | cut -d'=' -f2)
                if [ "$NEW_REPOS_AVAILABLE" = "True" ]; then
                    REPOS_AVAILABLE="True"
                    echo -e "${GREEN}✅ 套件庫現在可用${NC}"
                else
                    echo -e "${YELLOW}⚠️ 套件庫仍然不可用，嘗試手動啟用...${NC}"
                    # 嘗試手動啟用 EPEL 套件庫
                    if [ "$PACKAGE_MANAGER" = "dnf" ]; then
                        $DNF_CMD config-manager --enable epel || true
                    elif [ "$PACKAGE_MANAGER" = "yum" ]; then
                        yum-config-manager --enable epel || true
                    fi
                    REPOS_AVAILABLE="True"  # 假設啟用成功
                fi
            fi
        else
            echo -e "${YELLOW}⚠️ $EPEL_MESSAGE${NC}"
        fi
    fi
fi

# 根據檢測到的套件管理器安裝依賴
if [ "$PACKAGE_MANAGER" = "dnf" ]; then
    echo "正在使用 DNF 安裝依賴..."
    if [ "$REPOS_AVAILABLE" = "True" ] || [ "$REPOS_AVAILABLE" = "true" ]; then
        # 使用 --nobest 避免套件衝突，並跳過有問題的套件
        $DNF_CMD update -y --nobest --skip-broken
        # 分別安裝套件，避免整體失敗
        # 安裝編譯 FIO 所需的依賴
        echo -e "${YELLOW}安裝 FIO 編譯依賴...${NC}"
        
        # 安裝編譯 FIO 所需的依賴（包含 RHEL 9）
        $DNF_CMD install -y gcc make git zlib-devel libaio-devel liburing-devel openssl-devel kernel-tools --nobest --skip-broken
        
        # RHEL 9+ 需要額外的 Python 開發依賴
        if [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
            VERSION_MAJOR=$(echo "$VERSION" | cut -d. -f1)
            if [ "$VERSION_MAJOR" -ge 9 ]; then
                echo -e "${YELLOW}檢測到 RHEL 9+，安裝額外的 Python 開發依賴...${NC}"
                $DNF_CMD install -y python3-devel gcc-c++ libffi-devel --nobest --skip-broken || {
                    echo -e "${YELLOW}⚠️ 部分 Python 開發依賴安裝失敗，繼續...${NC}"
                }
            fi
        fi
        
        # 檢查 FIO 版本並決定是否需要升級
        echo -e "${YELLOW}檢查 FIO 版本...${NC}"
        NEED_FIO_UPGRADE=false
        CURRENT_FIO_VERSION=""
        
        if command -v fio &> /dev/null; then
            CURRENT_FIO_VERSION=$(fio --version 2>/dev/null | head -n1 | grep -oP 'fio-\K[0-9]+\.[0-9]+' || echo "unknown")
            echo -e "${YELLOW}檢測到現有 FIO 版本: $CURRENT_FIO_VERSION${NC}"
            
            # 檢查版本是否足夠新（需要支援 userspace_reap 等功能）
            if [[ "$CURRENT_FIO_VERSION" != "unknown" ]]; then
                MAJOR_VERSION=$(echo "$CURRENT_FIO_VERSION" | cut -d. -f1)
                MINOR_VERSION=$(echo "$CURRENT_FIO_VERSION" | cut -d. -f2)
                
                # 如果版本小於 3.30，建議升級
                if [ "$MAJOR_VERSION" -lt 3 ] || ([ "$MAJOR_VERSION" -eq 3 ] && [ "$MINOR_VERSION" -lt 30 ]); then
                    echo -e "${YELLOW}⚠️ FIO 版本過舊 ($CURRENT_FIO_VERSION)，建議升級到最新版本以支援 userspace_reap 等功能${NC}"
                    NEED_FIO_UPGRADE=true
                else
                    echo -e "${GREEN}✅ FIO 版本足夠新 ($CURRENT_FIO_VERSION)${NC}"
                fi
            else
                echo -e "${YELLOW}⚠️ 無法確定 FIO 版本，建議升級到最新版本${NC}"
                NEED_FIO_UPGRADE=true
            fi
        else
            echo -e "${YELLOW}未檢測到 FIO，需要安裝${NC}"
            NEED_FIO_UPGRADE=true
        fi
        
        # 嘗試安裝 fio 和 fio-engine-libaio
        echo -e "${YELLOW}嘗試安裝 fio 和 fio-engine-libaio...${NC}"
        if [ "$NEED_FIO_UPGRADE" = "true" ]; then
            # 嘗試從 EPEL 安裝 fio 和 fio-engine-libaio
            if $DNF_CMD install -y fio fio-engine-libaio --nobest --skip-broken 2>/dev/null && command -v fio &> /dev/null; then
                echo -e "${GREEN}✅ fio 和 fio-engine-libaio 從套件庫安裝成功${NC}"
            else
                echo -e "${YELLOW}⚠️ 無法從套件庫安裝 fio，嘗試從源碼編譯...${NC}"
                
                # 檢查是否需要額外的套件庫（適用於所有 RHEL 版本）
                if [ "$OS_ID" = "rhel" ]; then
                    echo -e "${YELLOW}RHEL 系統，檢查額外套件庫...${NC}"
                    
                    # 嘗試啟用 PowerTools/CRB 套件庫
                    if $DNF_CMD config-manager --set-enabled powertools 2>/dev/null || \
                       $DNF_CMD config-manager --set-enabled crb 2>/dev/null; then
                        echo -e "${GREEN}✅ 已啟用 PowerTools/CRB 套件庫${NC}"
                        # 再次嘗試安裝 fio 和 fio-engine-libaio
                        if $DNF_CMD install -y fio fio-engine-libaio --nobest --skip-broken 2>/dev/null && command -v fio &> /dev/null; then
                            echo -e "${GREEN}✅ fio 和 fio-engine-libaio 從 PowerTools/CRB 套件庫安裝成功${NC}"
                        else
                            echo -e "${YELLOW}⚠️ PowerTools/CRB 套件庫中仍無 fio，繼續從源碼編譯...${NC}"
                        fi
                    else
                        echo -e "${YELLOW}⚠️ 無法啟用 PowerTools/CRB 套件庫，繼續從源碼編譯...${NC}"
                    fi
                fi
                # 從源碼編譯最新版 FIO 以支援 libaio 和 userspace_reap
                echo -e "${YELLOW}開始從源碼編譯最新版 FIO...${NC}"
                cd /tmp
                
                # 清理舊的 fio 目錄
                rm -rf fio
                
                if git clone https://github.com/axboe/fio.git; then
                    echo -e "${GREEN}✅ FIO 源碼下載成功，開始編譯...${NC}"
                    cd fio
                    
                    # 顯示要編譯的版本
                    LATEST_VERSION=$(git describe --tags --abbrev=0 2>/dev/null || echo "latest")
                    echo -e "${YELLOW}編譯 FIO 版本: $LATEST_VERSION${NC}"
                    
                    make clean
                    
                    # 檢查可用的編譯選項
                    echo -e "${YELLOW}檢查編譯選項...${NC}"
                    
                    # 檢查是否有 libaio 開發檔案
                    if pkg-config --exists libaio 2>/dev/null || \
                       [ -f /usr/include/libaio.h ] || \
                       [ -f /usr/local/include/libaio.h ]; then
                        echo -e "${GREEN}✅ 找到 libaio 開發檔案，啟用 libaio 支援${NC}"
                        CONFIG_OPTS="CONFIG_LIBAIO=y"
                    else
                        echo -e "${YELLOW}⚠️ 未找到 libaio 開發檔案，將編譯不支援 libaio 的版本${NC}"
                        CONFIG_OPTS=""
                    fi
                    
                    # 檢查是否有 liburing 開發檔案
                    if pkg-config --exists liburing 2>/dev/null || \
                       [ -f /usr/include/liburing.h ] || \
                       [ -f /usr/local/include/liburing.h ]; then
                        echo -e "${GREEN}✅ 找到 liburing 開發檔案，啟用 liburing 支援${NC}"
                        CONFIG_OPTS="$CONFIG_OPTS CONFIG_LIBURING=y"
                    else
                        echo -e "${YELLOW}⚠️ 未找到 liburing 開發檔案，將編譯不支援 liburing 的版本${NC}"
                    fi
                    
                    echo -e "${YELLOW}使用編譯選項: $CONFIG_OPTS${NC}"
                    if make $CONFIG_OPTS; then
                        echo -e "${YELLOW}✅ FIO 編譯成功，正在安裝...${NC}"
                        if make install; then
                            echo -e "${GREEN}✅ FIO 從源碼安裝成功${NC}"
                            
                            # 設定 FIO 插件路徑
                            echo 'export FIO_PLUGIN_PATH=/usr/local/lib/fio:/usr/lib64/fio' >> /root/.bash_profile
                            echo -e "${GREEN}✅ FIO 插件路徑已設定${NC}"
                            
                            # 驗證版本和功能
                            echo -e "${YELLOW}驗證 FIO 版本和功能...${NC}"
                            NEW_VERSION=$(fio --version 2>/dev/null | head -n1 || echo "unknown")
                            echo -e "${GREEN}✅ 安裝的 FIO 版本: $NEW_VERSION${NC}"
                            
                            # 驗證 libaio 支援
                            if fio --enghelp | grep -q "^libaio"; then
                                echo -e "${GREEN}✅ FIO 支援 libaio 引擎${NC}"
                            else
                                echo -e "${YELLOW}⚠️ FIO 可能不支援 libaio 引擎${NC}"
                            fi
                            
                            # 檢查 userspace_reap 支援
                            if fio --help | grep -q "userspace_reap"; then
                                echo -e "${GREEN}✅ FIO 支援 userspace_reap 功能${NC}"
                            else
                                echo -e "${YELLOW}⚠️ FIO 可能不支援 userspace_reap 功能${NC}"
                            fi
                            
                            # 啟用 io_uring 支援
                            echo -e "${YELLOW}啟用 io_uring 支援...${NC}"
                            printf "kernel.io_uring_disabled = 0\n" > /etc/sysctl.d/99-io_uring.conf
                            sysctl --system > /dev/null 2>&1
                            if [ "$(cat /proc/sys/kernel/io_uring_disabled)" = "0" ]; then
                                echo -e "${GREEN}✅ io_uring 已啟用${NC}"
                            else
                                echo -e "${YELLOW}⚠️ io_uring 啟用可能失敗，當前值: $(cat /proc/sys/kernel/io_uring_disabled)${NC}"
                            fi
                        else
                            echo -e "${RED}❌ FIO 安裝失敗${NC}"
                            echo -e "${YELLOW}⚠️ FIO 安裝失敗，但將繼續安裝其他依賴${NC}"
                            # 在非互動模式下自動繼續
                        fi
                    else
                        echo -e "${RED}❌ FIO 編譯失敗${NC}"
                        echo -e "${YELLOW}⚠️ FIO 編譯失敗，但將繼續安裝其他依賴${NC}"
                        # 在非互動模式下自動繼續
                    fi
                else
                    echo -e "${RED}❌ 無法下載 FIO 源碼${NC}"
                    echo -e "${YELLOW}⚠️ 無法下載 FIO 源碼，但將繼續安裝其他依賴${NC}"
                    # 在非互動模式下自動繼續
                fi
                cd /root/Solidigm_Performance_Testing_Tool/setup
            fi
        else
            echo -e "${GREEN}✅ fio 已安裝${NC}"
            # 嘗試安裝 fio-engine-libaio（如果尚未安裝）
            if ! rpm -q fio-engine-libaio >/dev/null 2>&1; then
                echo -e "${YELLOW}嘗試安裝 fio-engine-libaio...${NC}"
                $DNF_CMD install -y fio-engine-libaio --nobest --skip-broken 2>/dev/null || echo -e "${YELLOW}⚠️ fio-engine-libaio 不可用${NC}"
            fi
            
            # 檢查現有 FIO 是否支援 libaio
            if fio --enghelp | grep -q "^libaio"; then
                echo -e "${GREEN}✅ 現有 FIO 支援 libaio 引擎${NC}"
            else
                echo -e "${YELLOW}⚠️ 現有 FIO 不支援 libaio 引擎，建議重新編譯${NC}"
            fi
            
            # 檢查 userspace_reap 支援
            if fio --help | grep -q "userspace_reap"; then
                echo -e "${GREEN}✅ 現有 FIO 支援 userspace_reap 功能${NC}"
            else
                echo -e "${YELLOW}⚠️ 現有 FIO 可能不支援 userspace_reap 功能，建議升級到最新版本${NC}"
            fi
            
            # 啟用 io_uring 支援
            echo -e "${YELLOW}啟用 io_uring 支援...${NC}"
            printf "kernel.io_uring_disabled = 0\n" > /etc/sysctl.d/99-io_uring.conf
            sysctl --system > /dev/null 2>&1
            if [ "$(cat /proc/sys/kernel/io_uring_disabled)" = "0" ]; then
                echo -e "${GREEN}✅ io_uring 已啟用${NC}"
            else
                echo -e "${YELLOW}⚠️ io_uring 啟用可能失敗，當前值: $(cat /proc/sys/kernel/io_uring_disabled)${NC}"
            fi
        fi
    else
        echo -e "${RED}❌ 套件庫不可用，無法安裝依賴${NC}"
        exit 1
    fi
elif [ "$PACKAGE_MANAGER" = "yum" ]; then
    echo "正在使用 YUM 安裝依賴..."
    if [ "$REPOS_AVAILABLE" = "True" ] || [ "$REPOS_AVAILABLE" = "true" ]; then
        $YUM_CMD update -y --skip-broken
        # 安裝編譯 FIO 所需的依賴
        echo -e "${YELLOW}安裝 FIO 編譯依賴...${NC}"
        
        # 安裝編譯 FIO 所需的依賴（包含 RHEL 9）
        $YUM_CMD install -y gcc make git zlib-devel libaio-devel liburing-devel openssl-devel kernel-tools --skip-broken
        
        # RHEL 9+ 需要額外的 Python 開發依賴
        if [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
            VERSION_MAJOR=$(echo "$VERSION" | cut -d. -f1)
            if [ "$VERSION_MAJOR" -ge 9 ]; then
                echo -e "${YELLOW}檢測到 RHEL 9+，安裝額外的 Python 開發依賴...${NC}"
                $YUM_CMD install -y python3-devel gcc-c++ libffi-devel --skip-broken || {
                    echo -e "${YELLOW}⚠️ 部分 Python 開發依賴安裝失敗，繼續...${NC}"
                }
            fi
        fi
        
        # 嘗試安裝 fio 和 fio-engine-libaio
        if ! command -v fio &> /dev/null; then
            if $YUM_CMD install -y fio fio-engine-libaio --skip-broken 2>/dev/null && command -v fio &> /dev/null; then
                echo -e "${GREEN}✅ fio 和 fio-engine-libaio 從套件庫安裝成功${NC}"
            else
                echo -e "${YELLOW}⚠️ 無法從套件庫安裝 fio，嘗試從源碼編譯...${NC}"
                
                # 檢查是否需要額外的套件庫（適用於所有 RHEL 版本）
                if [ "$OS_ID" = "rhel" ]; then
                    echo -e "${YELLOW}RHEL 系統，檢查額外套件庫...${NC}"
                    
                    # 嘗試啟用 PowerTools/CRB 套件庫
                    if yum-config-manager --enable powertools 2>/dev/null || \
                       yum-config-manager --enable crb 2>/dev/null; then
                        echo -e "${GREEN}✅ 已啟用 PowerTools/CRB 套件庫${NC}"
                        # 再次嘗試安裝 fio 和 fio-engine-libaio
                        if $YUM_CMD install -y fio fio-engine-libaio --skip-broken 2>/dev/null && command -v fio &> /dev/null; then
                            echo -e "${GREEN}✅ fio 和 fio-engine-libaio 從 PowerTools/CRB 套件庫安裝成功${NC}"
                        else
                            echo -e "${YELLOW}⚠️ PowerTools/CRB 套件庫中仍無 fio，繼續從源碼編譯...${NC}"
                        fi
                    else
                        echo -e "${YELLOW}⚠️ 無法啟用 PowerTools/CRB 套件庫，繼續從源碼編譯...${NC}"
                    fi
                fi
                
                # 從源碼編譯 FIO 以支援 libaio
                cd /tmp
                if git clone https://github.com/axboe/fio.git; then
                    echo -e "${YELLOW}✅ FIO 源碼下載成功，開始編譯...${NC}"
                    cd fio
                    make clean
                    
                    # 檢查可用的編譯選項
                    echo -e "${YELLOW}檢查編譯選項...${NC}"
                    
                    # 檢查是否有 libaio 開發檔案
                    if pkg-config --exists libaio 2>/dev/null || \
                       [ -f /usr/include/libaio.h ] || \
                       [ -f /usr/local/include/libaio.h ]; then
                        echo -e "${GREEN}✅ 找到 libaio 開發檔案，啟用 libaio 支援${NC}"
                        CONFIG_OPTS="CONFIG_LIBAIO=y"
                    else
                        echo -e "${YELLOW}⚠️ 未找到 libaio 開發檔案，將編譯不支援 libaio 的版本${NC}"
                        CONFIG_OPTS=""
                    fi
                    
                    # 檢查是否有 liburing 開發檔案
                    if pkg-config --exists liburing 2>/dev/null || \
                       [ -f /usr/include/liburing.h ] || \
                       [ -f /usr/local/include/liburing.h ]; then
                        echo -e "${GREEN}✅ 找到 liburing 開發檔案，啟用 liburing 支援${NC}"
                        CONFIG_OPTS="$CONFIG_OPTS CONFIG_LIBURING=y"
                    else
                        echo -e "${YELLOW}⚠️ 未找到 liburing 開發檔案，將編譯不支援 liburing 的版本${NC}"
                    fi
                    
                    echo -e "${YELLOW}使用編譯選項: $CONFIG_OPTS${NC}"
                    if make $CONFIG_OPTS; then
                        echo -e "${YELLOW}✅ FIO 編譯成功，正在安裝...${NC}"
                        if make install; then
                            echo -e "${GREEN}✅ FIO 從源碼安裝成功${NC}"
                            
                            # 設定 FIO 插件路徑
                            echo 'export FIO_PLUGIN_PATH=/usr/local/lib/fio:/usr/lib64/fio' >> /root/.bash_profile
                            echo -e "${GREEN}✅ FIO 插件路徑已設定${NC}"
                            
                            # 驗證版本和功能
                            echo -e "${YELLOW}驗證 FIO 版本和功能...${NC}"
                            NEW_VERSION=$(fio --version 2>/dev/null | head -n1 || echo "unknown")
                            echo -e "${GREEN}✅ 安裝的 FIO 版本: $NEW_VERSION${NC}"
                            
                            # 驗證 libaio 支援
                            if fio --enghelp | grep -q "^libaio"; then
                                echo -e "${GREEN}✅ FIO 支援 libaio 引擎${NC}"
                            else
                                echo -e "${YELLOW}⚠️ FIO 可能不支援 libaio 引擎${NC}"
                            fi
                            
                            # 檢查 userspace_reap 支援
                            if fio --help | grep -q "userspace_reap"; then
                                echo -e "${GREEN}✅ FIO 支援 userspace_reap 功能${NC}"
                            else
                                echo -e "${YELLOW}⚠️ FIO 可能不支援 userspace_reap 功能${NC}"
                            fi
                            
                            # 啟用 io_uring 支援
                            echo -e "${YELLOW}啟用 io_uring 支援...${NC}"
                            printf "kernel.io_uring_disabled = 0\n" > /etc/sysctl.d/99-io_uring.conf
                            sysctl --system > /dev/null 2>&1
                            if [ "$(cat /proc/sys/kernel/io_uring_disabled)" = "0" ]; then
                                echo -e "${GREEN}✅ io_uring 已啟用${NC}"
                            else
                                echo -e "${YELLOW}⚠️ io_uring 啟用可能失敗，當前值: $(cat /proc/sys/kernel/io_uring_disabled)${NC}"
                            fi
                        else
                            echo -e "${RED}❌ FIO 安裝失敗${NC}"
                        fi
                    else
                        echo -e "${RED}❌ FIO 編譯失敗${NC}"
                    fi
                else
                    echo -e "${RED}❌ 無法下載 FIO 源碼${NC}"
                fi
                cd /root/Solidigm_Performance_Testing_Tool/setup
            fi
        else
            echo -e "${GREEN}✅ fio 已安裝${NC}"
            # 嘗試安裝 fio-engine-libaio（如果尚未安裝）
            if ! rpm -q fio-engine-libaio >/dev/null 2>&1; then
                echo -e "${YELLOW}嘗試安裝 fio-engine-libaio...${NC}"
                $DNF_CMD install -y fio-engine-libaio --nobest --skip-broken 2>/dev/null || echo -e "${YELLOW}⚠️ fio-engine-libaio 不可用${NC}"
            fi
            
            # 檢查現有 FIO 是否支援 libaio
            if fio --enghelp | grep -q "^libaio"; then
                echo -e "${GREEN}✅ 現有 FIO 支援 libaio 引擎${NC}"
            else
                echo -e "${YELLOW}⚠️ 現有 FIO 不支援 libaio 引擎，建議重新編譯${NC}"
            fi
            
            # 檢查 userspace_reap 支援
            if fio --help | grep -q "userspace_reap"; then
                echo -e "${GREEN}✅ 現有 FIO 支援 userspace_reap 功能${NC}"
            else
                echo -e "${YELLOW}⚠️ 現有 FIO 可能不支援 userspace_reap 功能，建議升級到最新版本${NC}"
            fi
            
            # 啟用 io_uring 支援
            echo -e "${YELLOW}啟用 io_uring 支援...${NC}"
            printf "kernel.io_uring_disabled = 0\n" > /etc/sysctl.d/99-io_uring.conf
            sysctl --system > /dev/null 2>&1
            if [ "$(cat /proc/sys/kernel/io_uring_disabled)" = "0" ]; then
                echo -e "${GREEN}✅ io_uring 已啟用${NC}"
            else
                echo -e "${YELLOW}⚠️ io_uring 啟用可能失敗，當前值: $(cat /proc/sys/kernel/io_uring_disabled)${NC}"
            fi
        fi
    else
        echo -e "${RED}❌ 套件庫不可用，無法安裝依賴${NC}"
        exit 1
    fi
elif [ "$PACKAGE_MANAGER" = "apt" ]; then
    echo "正在使用 APT 安裝依賴..."
    apt-get update
    
    # 安裝編譯依賴和 FIO
    echo -e "${YELLOW}安裝 FIO 和編譯依賴...${NC}"
    apt-get install -y make gcc libc6-dev cpufrequtils libaio1 libaio-dev git zlib1g-dev libssl-dev
    
    # 嘗試安裝 fio 和 fio-engine-libaio
    if ! command -v fio &> /dev/null; then
        if apt-get install -y fio fio-engine-libaio 2>/dev/null && command -v fio &> /dev/null; then
            echo -e "${GREEN}✅ fio 和 fio-engine-libaio 從套件庫安裝成功${NC}"
        else
            echo -e "${YELLOW}⚠️ 無法從套件庫安裝 fio，嘗試從源碼編譯...${NC}"
            # 從源碼編譯 FIO
            cd /tmp
            if git clone https://github.com/axboe/fio.git; then
                echo -e "${YELLOW}✅ FIO 源碼下載成功，開始編譯...${NC}"
                cd fio
                make clean
                if make CONFIG_LIBAIO=y; then
                    echo -e "${YELLOW}✅ FIO 編譯成功，正在安裝...${NC}"
                    if make install; then
                        echo -e "${GREEN}✅ FIO 從源碼安裝成功${NC}"
                        # 設定 FIO 插件路徑
                        echo 'export FIO_PLUGIN_PATH=/usr/local/lib/fio:/usr/lib/fio' >> /root/.bash_profile
                    fi
                fi
            fi
            cd /root/Solidigm_Performance_Testing_Tool/setup
        fi
    else
        echo -e "${GREEN}✅ fio 已安裝${NC}"
        # 嘗試安裝 fio-engine-libaio（如果尚未安裝）
        if ! dpkg -l | grep -q fio-engine-libaio; then
            echo -e "${YELLOW}嘗試安裝 fio-engine-libaio...${NC}"
            apt-get install -y fio-engine-libaio 2>/dev/null || echo -e "${YELLOW}⚠️ fio-engine-libaio 不可用${NC}"
        fi
    fi
    
    # 驗證 FIO 的 libaio 支援
    if command -v fio &> /dev/null; then
        if fio --enghelp 2>/dev/null | grep -q "^libaio"; then
            echo -e "${GREEN}✅ FIO 支援 libaio 引擎${NC}"
        else
            echo -e "${YELLOW}⚠️ FIO 可能不支援 libaio 引擎${NC}"
        fi
        
        # 啟用 io_uring 支援（Ubuntu 20.04+ 支援）
        echo -e "${YELLOW}啟用 io_uring 支援...${NC}"
        if [ -f /proc/sys/kernel/io_uring_disabled ]; then
            printf "kernel.io_uring_disabled = 0\n" > /etc/sysctl.d/99-io_uring.conf
            sysctl --system > /dev/null 2>&1
            if [ "$(cat /proc/sys/kernel/io_uring_disabled)" = "0" ]; then
                echo -e "${GREEN}✅ io_uring 已啟用${NC}"
            else
                echo -e "${YELLOW}⚠️ io_uring 啟用可能失敗${NC}"
            fi
        else
            echo -e "${YELLOW}⚠️ 此內核版本不支援 io_uring${NC}"
        fi
    fi
elif [ "$PACKAGE_MANAGER" = "pacman" ]; then
    echo "正在使用 Pacman 安裝依賴..."
    pacman -S --noconfirm make gcc fio cpupower libaio
elif [ "$PACKAGE_MANAGER" = "zypper" ]; then
    echo "正在使用 Zypper 安裝依賴..."
    zypper install -y make gcc fio cpupower libaio1 libaio-devel
else
    echo -e "${RED}❌ 不支援的套件管理器: $PACKAGE_MANAGER${NC}"
    echo "請手動安裝以下依賴："
    echo "RHEL 9: make gcc fio kernel-tools libaio numactl-libs"
    echo "RHEL 8/CentOS: make gcc fio kernel-tools libaio libaio-devel numactl"
    echo "Debian/Ubuntu: make gcc libc6-dev fio cpufrequtils libaio1 libaio-dev zlib1g-dev libssl-dev"
    echo "Arch: make gcc fio cpupower libaio"
    exit 1
fi

# 檢查安裝結果
echo -e "${YELLOW}檢查安裝結果...${NC}"

# 檢查基本工具
MISSING_TOOLS=()
if ! command -v make >/dev/null 2>&1; then
    MISSING_TOOLS+=("make")
fi
if ! command -v gcc >/dev/null 2>&1; then
    MISSING_TOOLS+=("gcc")
fi
if ! command -v fio >/dev/null 2>&1; then
    MISSING_TOOLS+=("fio")
fi

if [ ${#MISSING_TOOLS[@]} -eq 0 ]; then
    echo -e "${GREEN}✅ 所有依賴安裝成功！${NC}"
    echo "已安裝的版本："
    make --version | head -n 1
    gcc --version | head -n 1
    fio --version
else
    echo -e "${YELLOW}⚠️ 以下工具未安裝: ${MISSING_TOOLS[*]}${NC}"
    
    # 特別處理 fio 缺失的情況
    if [[ " ${MISSING_TOOLS[*]} " =~ " fio " ]]; then
        echo -e "${YELLOW}⚠️ FIO 未安裝，這可能影響性能測試功能${NC}"
        echo -e "${YELLOW}建議手動安裝 FIO 或檢查套件庫配置${NC}"
        
        # 提供手動安裝建議
        echo -e "${YELLOW}手動安裝 FIO 的建議：${NC}"
        if [ "$OS_ID" = "rhel" ] && [[ "$VERSION" =~ ^9 ]]; then
            echo "1. 註冊系統: subscription-manager register"
            echo "2. 啟用套件庫: dnf config-manager --set-enabled powertools"
            echo "3. 安裝 FIO: dnf install fio fio-engine-libaio"
            echo "4. 或從源碼編譯: git clone https://github.com/axboe/fio.git && cd fio && make && make install"
        else
            echo "1. 安裝 FIO: $PACKAGE_MANAGER install fio fio-engine-libaio"
            echo "2. 或從源碼編譯: git clone https://github.com/axboe/fio.git && cd fio && make && make install"
        fi
    fi
    
    # 如果只有 fio 缺失，不視為致命錯誤
    if [ ${#MISSING_TOOLS[@]} -eq 1 ] && [[ " ${MISSING_TOOLS[*]} " =~ " fio " ]]; then
        echo -e "${YELLOW}⚠️ 其他依賴已安裝，可以繼續安裝 Python 套件${NC}"
    else
        echo -e "${RED}❌ 關鍵依賴缺失，請檢查錯誤訊息${NC}"
        exit 1
    fi
fi

# ---------- RHEL 未註冊情境：原始碼安裝 libaio + 重新編譯 fio（啟用 libaio） ----------
# 條件：
# 1) OS 為 RHEL/相容發行版，且缺少 libaio-devel 導致 fio 無 libaio 引擎；或
# 2) fio --enghelp 看不到 libaio。

NEED_BUILD_LIBAIO=false
# 檢查所有 Linux 系統是否缺少 libaio 引擎支援
if ! fio --enghelp 2>/dev/null | grep -q '^libaio'; then
    NEED_BUILD_LIBAIO=true
    echo -e "${YELLOW}偵測到 fio 不支援 libaio 引擎${NC}"
fi

if [ "$NEED_BUILD_LIBAIO" = "true" ]; then
    echo -e "${YELLOW}偵測到 fio 缺少 libaio 引擎，開始從原始碼安裝 libaio 並重建 fio...${NC}"
    set -e
    # 1) 安裝 libaio from source（不需註冊）
    WORKDIR="$(mktemp -d)"
    (
        cd "$WORKDIR"
        echo "下載 libaio 原始碼..."
        curl -fSL -O https://releases.pagure.org/libaio/libaio-0.3.113.tar.gz
        tar xf libaio-0.3.113.tar.gz
        cd libaio-0.3.113
        make
        sudo make install
        sudo ldconfig
        echo "libaio 安裝完成"
    ) || echo -e "${YELLOW}⚠️ libaio 原始碼安裝過程遇到問題，請稍後手動檢查${NC}"

    # 2) 重新編譯安裝 fio（啟用 libaio）
    (
        cd /tmp
        rm -rf fio
        git clone https://github.com/axboe/fio.git
        cd fio
        make clean || true
        make CONFIG_LIBAIO=y
        sudo make install
    ) || echo -e "${YELLOW}⚠️ fio 重新編譯/安裝失敗，請稍後手動檢查${NC}"

    # 3) 設定外掛搜尋路徑，避免找不到 .so（根據作業系統選擇正確路徑）
    # Ubuntu/Debian 使用 /usr/lib/fio，RHEL/CentOS 使用 /usr/lib64/fio
    if [ "$OS_ID" = "ubuntu" ] || [ "$OS_ID" = "debian" ]; then
        FIO_PLUGIN_PATH_VAL="/usr/local/lib/fio:/usr/lib/fio"
    else
        FIO_PLUGIN_PATH_VAL="/usr/local/lib/fio:/usr/lib64/fio"
    fi
    
    if ! grep -q "FIO_PLUGIN_PATH" ~/.bash_profile 2>/dev/null; then
        echo "export FIO_PLUGIN_PATH=$FIO_PLUGIN_PATH_VAL" >> ~/.bash_profile
        echo -e "${GREEN}已將 FIO_PLUGIN_PATH 添加到 ~/.bash_profile${NC}"
    fi
    
    # 設定並匯出環境變數
    export FIO_PLUGIN_PATH="$FIO_PLUGIN_PATH_VAL"
    
    # 重新載入環境變數以確保生效
    if [ -f ~/.bash_profile ]; then
        source ~/.bash_profile 2>/dev/null || true
    fi
    
    # 4) 驗證 libaio 引擎
    echo -e "${YELLOW}驗證 libaio 引擎...${NC}"
    echo -e "${YELLOW}當前 FIO_PLUGIN_PATH: ${FIO_PLUGIN_PATH}${NC}"
    
    # 確保 PATH 包含 /usr/local/bin（以便找到 fio 命令）
    if [[ ":$PATH:" != *":/usr/local/bin:"* ]]; then
        export PATH="/usr/local/bin:$PATH"
    fi
    
    # 檢查 libaio 庫檔案（使用更安全的方法，避免 wildcard 問題）
    libaio_found=false
    for lib_path in /usr/local/lib/libaio.so* /usr/lib64/libaio.so* /usr/lib/libaio.so*; do
        if ls $lib_path >/dev/null 2>&1; then
            echo -e "${GREEN}找到 libaio 庫檔案: $lib_path${NC}"
            libaio_found=true
            break
        fi
    done
    if [ "$libaio_found" = "false" ]; then
        echo -e "${YELLOW}未找到 libaio 庫檔案${NC}"
    fi
    
    # 檢查 fio 引擎檔案
    fio_engine_found=false
    for engine_path in /usr/local/lib/fio/libaio.so /usr/lib64/fio/libaio.so /usr/lib/fio/libaio.so; do
        if [ -f "$engine_path" ]; then
            echo -e "${GREEN}找到 fio libaio 引擎檔案: $engine_path${NC}"
            fio_engine_found=true
            break
        fi
    done
    if [ "$fio_engine_found" = "false" ]; then
        echo -e "${YELLOW}未找到 fio libaio 引擎檔案（可能是內建引擎）${NC}"
    fi
    
    # 驗證 libaio 引擎是否可用（直接使用 fio 命令檢查）
    if command -v fio >/dev/null 2>&1; then
        echo -e "${YELLOW}檢查 fio 是否支援 libaio 引擎...${NC}"
        if fio --enghelp 2>/dev/null | grep -q '^libaio'; then
            echo -e "${GREEN}✅ fio 已啟用 libaio 引擎${NC}"
        else
            echo -e "${YELLOW}⚠️ 仍未偵測到 libaio 引擎${NC}"
            echo -e "${YELLOW}可用的引擎列表：${NC}"
            fio --enghelp 2>/dev/null | head -n 10 || echo -e "${RED}無法執行 fio --enghelp${NC}"
            echo -e "${YELLOW}診斷步驟：${NC}"
            echo -e "${YELLOW}  1. 執行 'fio --enghelp' 查看完整的引擎列表${NC}"
            echo -e "${YELLOW}  2. 如果 libaio 在列表中，表示已安裝（可能是拼寫不同）${NC}"
            echo -e "${YELLOW}  3. 如果不在列表中，可能需要重新編譯 fio 並啟用 CONFIG_LIBAIO=y${NC}"
        fi
    else
        echo -e "${RED}❌ 無法找到 fio 命令，無法驗證 libaio 引擎${NC}"
        echo -e "${YELLOW}請確保 PATH 包含 /usr/local/bin${NC}"
    fi
    set +e
fi

# 檢查並確保 Python 3.8+
echo -e "${YELLOW}檢查 Python 版本...${NC}"

# 檢查當前 Python 版本
CURRENT_PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "0.0")
PYTHON_MAJOR=$(echo $CURRENT_PYTHON_VERSION | cut -d. -f1)
PYTHON_MINOR=$(echo $CURRENT_PYTHON_VERSION | cut -d. -f2)

echo -e "${YELLOW}檢測到 Python 版本: $CURRENT_PYTHON_VERSION${NC}"

# 檢查是否需要安裝 Python 3.8
NEED_PYTHON38=false

# 檢查版本是否 >= 3.8
if [ "$PYTHON_MAJOR" -lt 3 ] || ([ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 8 ]); then
    NEED_PYTHON38=true
    echo -e "${YELLOW}Python 版本 < 3.8，需要安裝 Python 3.8${NC}"
elif [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -ge 8 ]; then
    echo -e "${GREEN}✅ Python $CURRENT_PYTHON_VERSION 已滿足需求（>= 3.8）${NC}"
    NEED_PYTHON38=false
else
    echo -e "${GREEN}✅ Python $CURRENT_PYTHON_VERSION 已滿足需求${NC}"
    NEED_PYTHON38=false
fi

if [ "$NEED_PYTHON38" = "true" ]; then
    echo -e "${YELLOW}安裝 Python 3.8...${NC}"
    
    if [ "$PACKAGE_MANAGER" = "dnf" ]; then
        # 檢查並安裝 EPEL 套件庫
        echo -e "${YELLOW}檢查 EPEL 套件庫...${NC}"
        if ! $DNF_CMD repolist | grep -q epel; then
            echo -e "${YELLOW}EPEL 套件庫未啟用，正在安裝和啟用...${NC}"
            $DNF_CMD install -y epel-release
            $DNF_CMD config-manager --enable epel
            echo -e "${GREEN}✅ EPEL 套件庫已啟用${NC}"
        else
            echo -e "${GREEN}✅ EPEL 套件庫已啟用${NC}"
        fi
        
        # 更新套件庫
        echo -e "${YELLOW}更新套件庫...${NC}"
        $DNF_CMD update -y --nobest --skip-broken
        
        # 嘗試安裝 Python 3.8
        echo -e "${YELLOW}安裝 Python 3.8...${NC}"
        if $DNF_CMD install -y python38 python38-pip python38-devel; then
            echo -e "${GREEN}✅ Python 3.8 安裝成功${NC}"
        else
            echo -e "${YELLOW}⚠️ 標準安裝失敗，嘗試使用 SCL...${NC}"
            # 備用方案：使用 Software Collections
            $DNF_CMD install -y centos-release-scl
            if $DNF_CMD install -y rh-python38 rh-python38-python-pip rh-python38-python-devel; then
                echo -e "${GREEN}✅ Python 3.8 (SCL) 安裝成功${NC}"
                # 創建符號連結指向 SCL 版本
                ln -sf /opt/rh/rh-python38/root/usr/bin/python3.8 /usr/bin/python3.8
                ln -sf /opt/rh/rh-python38/root/usr/bin/python3.8 /usr/bin/python3
            else
                echo -e "${RED}❌ Python 3.8 安裝失敗${NC}"
                exit 1
            fi
        fi
        
    elif [ "$PACKAGE_MANAGER" = "yum" ]; then
        # CentOS 7 的處理方式
        $YUM_CMD install -y epel-release
        $YUM_CMD install -y python38 python38-pip python38-devel
        
    elif [ "$PACKAGE_MANAGER" = "apt" ]; then
        apt-get update
        # Ubuntu 可能沒有 python3.8 套件，嘗試安裝 python3 和相關開發套件
        if apt-get install -y python3.8 python3.8-pip python3.8-dev 2>/dev/null; then
            echo -e "${GREEN}✅ Python 3.8 安裝成功${NC}"
        else
            echo -e "${YELLOW}⚠️ Python 3.8 不可用，安裝 Python 3 和開發套件...${NC}"
            apt-get install -y python3 python3-pip python3-dev
            echo -e "${GREEN}✅ Python 3 安裝成功${NC}"
        fi
        
    elif [ "$PACKAGE_MANAGER" = "pacman" ]; then
        pacman -S --noconfirm python38 python38-pip
        
    elif [ "$PACKAGE_MANAGER" = "zypper" ]; then
        zypper install -y python38 python38-pip python38-devel
        
    else
        echo -e "${RED}❌ 無法安裝 Python 3.8，請手動安裝${NC}"
        exit 1
    fi
    
    # 檢查 Python 3.8 是否可用（檢查 python3.8 而不是 python38）
    if command -v python3.8 &> /dev/null; then
        echo -e "${GREEN}✅ Python 3.8 安裝成功${NC}"
        
        # 創建符號連結，讓 python3 指向 python3.8
        echo -e "${YELLOW}創建符號連結統一 python3 命令...${NC}"
        ln -sf /usr/bin/python3.8 /usr/bin/python3
        echo -e "${GREEN}✅ python3 現在指向 python3.8${NC}"
    else
        echo -e "${RED}❌ Python 3.8 安裝失敗${NC}"
        exit 1
    fi
fi

# 驗證 Python 版本
FINAL_PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo -e "${GREEN}✅ 使用 Python 版本: $FINAL_PYTHON_VERSION${NC}"

# 檢查版本是否符合最低要求
FINAL_MAJOR=$(echo $FINAL_PYTHON_VERSION | cut -d. -f1)
FINAL_MINOR=$(echo $FINAL_PYTHON_VERSION | cut -d. -f2)
if [ "$FINAL_MAJOR" -lt 3 ] || ([ "$FINAL_MAJOR" -eq 3 ] && [ "$FINAL_MINOR" -lt 8 ]); then
    echo -e "${RED}❌ Python 版本不符合要求（需要 >= 3.8）${NC}"
    exit 1
fi

# 檢查並安裝 pip（使用 Python 3.8）
echo -e "${YELLOW}檢查 pip 是否安裝...${NC}"

# 優先使用 python3 -m pip（確保使用正確的 Python 版本）
if python3 -m pip --version &> /dev/null; then
    echo -e "${GREEN}✅ pip 已安裝並可用${NC}"
    PIP_CMD="python3 -m pip"
else
    echo -e "${YELLOW}pip 不可用，嘗試安裝...${NC}"
    
    PIP_INSTALLED=false
    
    # 方法 1: 嘗試從套件庫安裝（如果在前面未成功）
    echo -e "${YELLOW}嘗試從套件庫安裝 python3-pip...${NC}"
    if [ "$PACKAGE_MANAGER" = "dnf" ] || [ "$PACKAGE_MANAGER" = "yum" ]; then
        $PM_UPDATE || true
        if $PM_INSTALL python3-pip --nobest --skip-broken 2>/dev/null || $PM_INSTALL python3-pip --skip-broken 2>/dev/null; then
            if python3 -m pip --version &> /dev/null; then
                echo -e "${GREEN}✅ pip 已從套件庫安裝成功${NC}"
                PIP_CMD="python3 -m pip"
                PIP_INSTALLED=true
            fi
        fi
    elif [ "$PACKAGE_MANAGER" = "apt" ]; then
        apt-get update || true
        if apt-get install -y python3-pip 2>/dev/null; then
            if python3 -m pip --version &> /dev/null; then
                echo -e "${GREEN}✅ pip 已從套件庫安裝成功${NC}"
                PIP_CMD="python3 -m pip"
                PIP_INSTALLED=true
            fi
        fi
    fi
    
    # 方法 2: 嘗試使用 curl 下載 get-pip.py
    if [ "$PIP_INSTALLED" = "false" ]; then
        cd /tmp
        echo -e "${YELLOW}嘗試使用 curl 下載 get-pip.py...${NC}"
        if command -v curl &> /dev/null; then
            if curl -fSL https://bootstrap.pypa.io/get-pip.py -o get-pip.py 2>/dev/null; then
                echo -e "${YELLOW}正在安裝 pip...${NC}"
                if python3 get-pip.py --root-user-action=ignore 2>/dev/null; then
                    rm -f get-pip.py
                    if python3 -m pip --version &> /dev/null; then
                        echo -e "${GREEN}✅ pip 已從 get-pip.py 安裝成功${NC}"
                        PIP_CMD="python3 -m pip"
                        PIP_INSTALLED=true
                    fi
                fi
            fi
        fi
    fi
    
    # 方法 3: 嘗試使用 wget 下載 get-pip.py
    if [ "$PIP_INSTALLED" = "false" ]; then
        if [ -d /tmp ]; then
            cd /tmp
        fi
        echo -e "${YELLOW}嘗試使用 wget 下載 get-pip.py...${NC}"
        if command -v wget &> /dev/null; then
            if wget -q https://bootstrap.pypa.io/get-pip.py 2>/dev/null; then
                echo -e "${YELLOW}正在安裝 pip...${NC}"
                if python3 get-pip.py --root-user-action=ignore 2>/dev/null; then
                    rm -f get-pip.py
                    if python3 -m pip --version &> /dev/null; then
                        echo -e "${GREEN}✅ pip 已從 get-pip.py 安裝成功${NC}"
                        PIP_CMD="python3 -m pip"
                        PIP_INSTALLED=true
                    fi
                fi
            fi
        fi
    fi
    
    # 方法 4: 嘗試使用 Python 內建的 ensurepip 模組
    if [ "$PIP_INSTALLED" = "false" ]; then
        echo -e "${YELLOW}嘗試使用 Python ensurepip 模組安裝 pip...${NC}"
        if python3 -m ensurepip --upgrade --default-pip 2>/dev/null; then
            if python3 -m pip --version &> /dev/null; then
                echo -e "${GREEN}✅ pip 已使用 ensurepip 安裝成功${NC}"
                PIP_CMD="python3 -m pip"
                PIP_INSTALLED=true
            fi
        fi
    fi
    
    # 如果所有方法都失敗
    if [ "$PIP_INSTALLED" = "false" ]; then
        echo -e "${RED}❌ 所有 pip 安裝方法都失敗了${NC}"
        echo -e "${YELLOW}請檢查網路連線或手動安裝 pip：${NC}"
        echo -e "${YELLOW}  1. dnf install -y python3-pip${NC}"
        echo -e "${YELLOW}  2. 或手動下載 get-pip.py 並執行${NC}"
        exit 1
    fi
    
    cd /root/Solidigm_Performance_Testing_Tool/setup
fi

# 檢測是否需要 --break-system-packages（Ubuntu/Debian 和 RHEL 9+）
PIP_EXTRA_ARGS="--root-user-action=ignore"
if [ "$PACKAGE_MANAGER" = "apt" ]; then
    PIP_EXTRA_ARGS="$PIP_EXTRA_ARGS --break-system-packages"
elif [ "$PACKAGE_MANAGER" = "dnf" ] || [ "$PACKAGE_MANAGER" = "yum" ]; then
    # 檢查是否為 RHEL 9 或更新版本
    if [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
        VERSION_MAJOR=$(echo "$VERSION" | cut -d. -f1)
        if [ "$VERSION_MAJOR" -ge 9 ]; then
            PIP_EXTRA_ARGS="$PIP_EXTRA_ARGS --break-system-packages"
            echo -e "${YELLOW}檢測到 RHEL 9+，將使用 --break-system-packages 參數${NC}"
        fi
    fi
fi

# 升級 pip
echo -e "${YELLOW}升級 pip...${NC}"
if ! $PIP_CMD install $PIP_EXTRA_ARGS --upgrade pip; then
    # RHEL 9+ fallback: 如果使用 --break-system-packages 失敗，嘗試 --user
    if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]]; then
        echo -e "${YELLOW}⚠️ pip 升級失敗，嘗試使用 --user 參數...${NC}"
        $PIP_CMD install --user --upgrade pip || {
            echo -e "${YELLOW}⚠️ pip 升級失敗，但將繼續安裝其他套件${NC}"
        }
    fi
fi

# 移除有問題的 pyodbc 套件
echo -e "${YELLOW}檢查並移除有問題的 pyodbc 套件...${NC}"
$PIP_CMD uninstall -y pyodbc || true

# 安裝 sysstat 提供 mpstat
echo -e "${YELLOW}安裝 sysstat（提供 mpstat）...${NC}"
if command -v mpstat >/dev/null 2>&1; then
    MPSTAT_VERSION="$(mpstat -V 2>/dev/null | head -n 1)"
    echo -e "${GREEN}✅ mpstat 已可用：${MPSTAT_VERSION}${NC}"
else
    INSTALL_SUCCESS=false
    case "$PACKAGE_MANAGER" in
        dnf)
            if $DNF_CMD install -y sysstat --nobest --skip-broken; then
                INSTALL_SUCCESS=true
            fi
            ;;
        yum)
            if $YUM_CMD install -y sysstat --skip-broken; then
                INSTALL_SUCCESS=true
            fi
            ;;
        apt)
            if apt-get install -y sysstat; then
                INSTALL_SUCCESS=true
            fi
            ;;
        pacman)
            if pacman -S --noconfirm sysstat; then
                INSTALL_SUCCESS=true
            fi
            ;;
        zypper)
            if zypper install -y sysstat; then
                INSTALL_SUCCESS=true
            fi
            ;;
        *)
            echo -e "${YELLOW}⚠️ 無法自動安裝 sysstat，請手動安裝以取得 mpstat${NC}"
            ;;
    esac

    if [ "$INSTALL_SUCCESS" != "true" ]; then
        echo -e "${YELLOW}套件庫無法取得 sysstat，嘗試從原始碼建置...${NC}"
        SYSSTAT_VERSION="12.5.6"
        SYSSTAT_WORKDIR="$(mktemp -d)"
        (
            set -e
            cd "$SYSSTAT_WORKDIR"
            echo "下載 sysstat 原始碼..."
            curl -fSL -O "https://github.com/sysstat/sysstat/archive/refs/tags/v${SYSSTAT_VERSION}.tar.gz"
            tar -xzf "v${SYSSTAT_VERSION}.tar.gz"
            cd "sysstat-${SYSSTAT_VERSION}"
            echo "開始建置 sysstat..."
            ./configure --prefix=/usr
            make
            make install
        ) || {
            echo -e "${RED}❌ sysstat 原始碼安裝失敗${NC}"
        }
        rm -rf "$SYSSTAT_WORKDIR"
    fi

    if [ "$INSTALL_SUCCESS" = "true" ] && command -v mpstat >/dev/null 2>&1; then
        MPSTAT_VERSION="$(mpstat -V 2>/dev/null | head -n 1)"
        if [ -n "$MPSTAT_VERSION" ]; then
            echo -e "${GREEN}✅ mpstat 安裝完成：${MPSTAT_VERSION}${NC}"
        else
            echo -e "${GREEN}✅ mpstat 安裝完成${NC}"
        fi
    elif command -v mpstat >/dev/null 2>&1; then
        MPSTAT_VERSION="$(mpstat -V 2>/dev/null | head -n 1)"
        if [ -n "$MPSTAT_VERSION" ]; then
            echo -e "${GREEN}✅ mpstat 安裝完成：${MPSTAT_VERSION}${NC}"
        else
            echo -e "${GREEN}✅ mpstat 安裝完成${NC}"
        fi
    else
        echo -e "${YELLOW}⚠️ mpstat 仍不可用，請手動執行 'mpstat -V' 驗證或自行安裝 sysstat${NC}"
    fi
fi

# 檢查 .bashrc 是否已經包含這個路徑
if ! grep -q "export PYTHONPATH=\$PYTHONPATH:$PROJECT_ROOT" ~/.bashrc; then
    echo -e "${YELLOW}設定 Python 環境變數...${NC}"
    echo "export PYTHONPATH=\$PYTHONPATH:$PROJECT_ROOT" >> ~/.bashrc
    echo -e "${GREEN}✅ 已將 $PROJECT_ROOT 添加到 PYTHONPATH${NC}"
else
    echo -e "${GREEN}✅ PYTHONPATH 已經包含 $PROJECT_ROOT${NC}"
fi

# 安裝必要的 Python 套件
echo -e "${YELLOW}安裝必要的 Python 套件...${NC}"

# 檢查 requirements.txt 的位置
REQUIREMENTS_FILE=""
if [ -f "requirements.txt" ]; then
    REQUIREMENTS_FILE="requirements.txt"
elif [ -f "$PROJECT_ROOT/setup/requirements.txt" ]; then
    REQUIREMENTS_FILE="$PROJECT_ROOT/setup/requirements.txt"
elif [ -f "$PROJECT_ROOT/requirements.txt" ]; then
    REQUIREMENTS_FILE="$PROJECT_ROOT/requirements.txt"
fi

if [ -n "$REQUIREMENTS_FILE" ]; then
    echo -e "${GREEN}找到 requirements.txt: $REQUIREMENTS_FILE${NC}"
    echo -e "${YELLOW}開始安裝 Python 套件...${NC}"
    
    # 嘗試安裝套件，如果失敗則嘗試個別安裝
    if $PIP_CMD install $PIP_EXTRA_ARGS -r "$REQUIREMENTS_FILE"; then
        echo -e "${GREEN}✅ 所有 Python 套件安裝完成${NC}"
    else
        echo -e "${YELLOW}⚠️ 批量安裝失敗，嘗試個別安裝...${NC}"
        
        # 個別安裝每個套件，帶 fallback 機制
        while IFS= read -r line; do
            # 跳過空行和註釋
            if [[ -n "$line" && ! "$line" =~ ^[[:space:]]*# ]]; then
                package=$(echo "$line" | cut -d'#' -f1 | xargs)  # 移除註釋和空白
                if [[ -n "$package" ]]; then
                    echo -e "${YELLOW}安裝 $package...${NC}"
                    if ! $PIP_CMD install $PIP_EXTRA_ARGS "$package"; then
                        # RHEL 9+ fallback: 如果使用 --break-system-packages 失敗，嘗試 --user
                        if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]]; then
                            echo -e "${YELLOW}⚠️ $package 安裝失敗，嘗試使用 --user 參數...${NC}"
                            $PIP_CMD install --user "$package" || {
                                echo -e "${YELLOW}⚠️ $package 安裝失敗，繼續下一個${NC}"
                            }
                        else
                            echo -e "${YELLOW}⚠️ $package 安裝失敗，繼續下一個${NC}"
                        fi
                    fi
                fi
            fi
        done < "$REQUIREMENTS_FILE"
        
        echo -e "${GREEN}✅ Python 套件安裝嘗試完成${NC}"
    fi
else
    echo -e "${RED}❌ 錯誤：找不到 requirements.txt${NC}"
    echo -e "${YELLOW}嘗試手動安裝基本套件...${NC}"
    
    # 手動安裝基本套件，帶 fallback 機制
    basic_packages=("numpy" "pandas" "requests" "psutil" "openpyxl" "matplotlib")
    for package in "${basic_packages[@]}"; do
        echo -e "${YELLOW}安裝 $package...${NC}"
        if ! $PIP_CMD install $PIP_EXTRA_ARGS "$package"; then
            # RHEL 9+ fallback: 如果使用 --break-system-packages 失敗，嘗試 --user
            if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]]; then
                echo -e "${YELLOW}⚠️ $package 安裝失敗，嘗試使用 --user 參數...${NC}"
                $PIP_CMD install --user "$package" || {
                    echo -e "${YELLOW}⚠️ $package 安裝失敗${NC}"
                }
            else
                echo -e "${YELLOW}⚠️ $package 安裝失敗${NC}"
            fi
        fi
    done
fi

# 驗證 Python 套件安裝（所有系統）
echo -e "${YELLOW}驗證 Python 套件安裝...${NC}"

# 定義關鍵套件列表
CRITICAL_PACKAGES=("numpy" "pandas" "openpyxl" "matplotlib" "psutil" "requests")
FAILED_PACKAGES=()

# 檢查每個套件
for pkg in "${CRITICAL_PACKAGES[@]}"; do
    if python3 -c "import $pkg" 2>/dev/null; then
        echo -e "${GREEN}✅ $pkg 已安裝${NC}"
    else
        echo -e "${YELLOW}❌ $pkg 未安裝${NC}"
        FAILED_PACKAGES+=("$pkg")
    fi
done

# 如果有套件缺失，嘗試重新安裝
if [ ${#FAILED_PACKAGES[@]} -gt 0 ]; then
    echo -e "${YELLOW}以下套件缺失，嘗試重新安裝: ${FAILED_PACKAGES[*]}${NC}"
    
    STILL_FAILED=()
    for pkg in "${FAILED_PACKAGES[@]}"; do
        echo -e "${YELLOW}重新安裝 $pkg...${NC}"
        
        INSTALL_SUCCESS=false
        
        # 嘗試使用系統安裝
        if $PIP_CMD install $PIP_EXTRA_ARGS "$pkg" 2>/dev/null; then
            INSTALL_SUCCESS=true
        else
            # 如果失敗，嘗試使用 --user
            if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]] || [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
                echo -e "${YELLOW}嘗試使用 --user 安裝 $pkg...${NC}"
                if $PIP_CMD install --user "$pkg" 2>/dev/null; then
                    INSTALL_SUCCESS=true
                fi
            fi
        fi
        
        # 再次驗證
        if python3 -c "import $pkg" 2>/dev/null; then
            echo -e "${GREEN}✅ $pkg 安裝成功${NC}"
        else
            echo -e "${RED}⚠️ $pkg 安裝失敗${NC}"
            STILL_FAILED+=("$pkg")
        fi
    done
    
    # 更新失敗列表
    FAILED_PACKAGES=("${STILL_FAILED[@]}")
    
    # 如果仍有套件缺失，顯示警告
    if [ ${#FAILED_PACKAGES[@]} -gt 0 ]; then
        echo -e "${YELLOW}⚠️  以下套件安裝失敗: ${FAILED_PACKAGES[*]}${NC}"
        echo -e "${YELLOW}如果使用 --user 安裝，請確保 ~/.local/bin 在 PATH 中：${NC}"
        echo -e "${YELLOW}export PATH=\$PATH:~/.local/bin${NC}"
        echo -e "${YELLOW}或手動安裝：python3 -m pip install ${FAILED_PACKAGES[*]}${NC}"
    else
        echo -e "${GREEN}✅ 所有關鍵套件安裝成功！${NC}"
    fi
else
    echo -e "${GREEN}✅ 所有關鍵套件安裝成功！${NC}"
fi

# 檢查必要的系統套件
echo -e "${YELLOW}檢查必要的系統套件...${NC}"

# 根據作業系統選擇套件名稱
# RHEL 和 CentOS 系列使用相同的套件配置
echo -e "${YELLOW}調試信息: OS_ID=$OS_ID, VERSION=$VERSION${NC}"
if [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
    # RHEL/CentOS/Rocky/AlmaLinux: 根據版本選擇套件
    if [ "$OS_ID" = "rhel" ] && [[ "$VERSION" =~ ^9 ]]; then
        # RHEL 9: 需要安裝 numactl 可執行檔（不是僅安裝 -libs）
        echo -e "${YELLOW}檢測到 RHEL 9，使用標準套件配置${NC}"
        numa_pkg="numactl"
        numa_optional=false
        libaio_packages=("libaio" "libaio-devel")
    else
        # RHEL 8 及以下、CentOS、Rocky、AlmaLinux: 使用標準套件
        echo -e "${YELLOW}檢測到 RHEL 8 或以下版本，使用標準套件配置${NC}"
        numa_pkg="numactl"
        numa_optional=false
        libaio_packages=("libaio" "libaio-devel")
    fi
else
    # 其他系統: 根據系統類型選擇套件
    if [ "$OS_ID" = "ubuntu" ] || [ "$OS_ID" = "debian" ]; then
        echo -e "${YELLOW}檢測到 Ubuntu/Debian 系統，使用 Ubuntu 套件配置${NC}"
        numa_pkg="numactl"
        numa_optional=false
        libaio_packages=("libaio1" "libaio-dev")
    else
        echo -e "${YELLOW}檢測到其他系統，使用標準套件配置${NC}"
        numa_pkg="numactl"
        numa_optional=false
        libaio_packages=("libaio" "libaio-devel")
    fi
fi

# 必需套件
required_packages=("nvme-cli" "smartmontools")
# 添加 libaio 相關套件
required_packages+=("${libaio_packages[@]}")
if [ "$numa_optional" = "false" ]; then
    required_packages+=("$numa_pkg")
fi

echo -e "${YELLOW}將要安裝的套件: ${required_packages[*]}${NC}"

for pkg in "${required_packages[@]}"; do
    if ! command -v $pkg &> /dev/null; then
        echo -e "${YELLOW}安裝 $pkg...${NC}"
        if [ "$PACKAGE_MANAGER" = "dnf" ]; then
            $DNF_CMD install -y $pkg --nobest --skip-broken
        elif [ "$PACKAGE_MANAGER" = "yum" ]; then
            $YUM_CMD install -y $pkg --skip-broken
        elif [ "$PACKAGE_MANAGER" = "apt" ]; then
            apt-get install -y $pkg
        elif [ "$PACKAGE_MANAGER" = "pacman" ]; then
            pacman -S --noconfirm $pkg
        elif [ "$PACKAGE_MANAGER" = "zypper" ]; then
            zypper install -y $pkg
        else
            echo -e "${YELLOW}⚠️ 無法自動安裝 $pkg，請手動安裝${NC}"
        fi
    else
        echo -e "${GREEN}✅ $pkg 已安裝${NC}"
    fi
done

# 後援方案：若仍未安裝到 numactl，改用原始碼建置（適用未註冊 RHEL）
if ! command -v numactl >/dev/null 2>&1; then
    echo -e "${YELLOW}未偵測到 numactl，啟用原始碼建置後援流程...${NC}"
    BUILD_DIR="$(mktemp -d)"
    (
        set -e
        cd "$BUILD_DIR"
        echo "下載 numactl 原始碼..."
        curl -fSL -O https://github.com/numactl/numactl/archive/refs/heads/master.tar.gz
        tar xf master.tar.gz
        cd numactl-master
        echo "執行自動化建置腳本..."
        autoreconf -i
        ./configure --prefix=/usr
        make -j"$(nproc)"
        make install
    ) || {
        echo -e "${RED}❌ numactl 原始碼建置失敗${NC}"
    }
    if command -v numactl >/dev/null 2>&1; then
        echo -e "${GREEN}✅ numactl 已透過原始碼建置安裝：$(which numactl)${NC}"
        numactl --hardware || true
    else
        echo -e "${YELLOW}⚠️ 仍無法安裝 numactl，請檢查網路或手動安裝${NC}"
    fi
fi

# 處理 numactl（如果是可選的）
if [ "$numa_optional" = "true" ]; then
    echo -e "${YELLOW}檢查 numactl 相關套件...${NC}"
    if ! command -v numactl &> /dev/null; then
        echo -e "${YELLOW}嘗試安裝 $numa_pkg...${NC}"
        if [ "$PACKAGE_MANAGER" = "dnf" ]; then
            if $DNF_CMD install -y $numa_pkg --nobest --skip-broken 2>/dev/null; then
                echo -e "${GREEN}✅ $numa_pkg 已安裝${NC}"
            else
                echo -e "${YELLOW}⚠️ $numa_pkg 不可用，跳過安裝${NC}"
            fi
        elif [ "$PACKAGE_MANAGER" = "yum" ]; then
            if $YUM_CMD install -y $numa_pkg --skip-broken 2>/dev/null; then
                echo -e "${GREEN}✅ $numa_pkg 已安裝${NC}"
            else
                echo -e "${YELLOW}⚠️ $numa_pkg 不可用，跳過安裝${NC}"
            fi
        fi
    else
        echo -e "${GREEN}✅ numactl 已安裝${NC}"
    fi
fi

# 安裝 Redfish API 所需套件
echo -e "${YELLOW}安裝 Redfish API 所需套件...${NC}"

if [ "$PACKAGE_MANAGER" = "dnf" ]; then
    $DNF_CMD install -y python3-requests python3-urllib3
elif [ "$PACKAGE_MANAGER" = "yum" ]; then
    $YUM_CMD install -y python3-requests python3-urllib3
elif [ "$PACKAGE_MANAGER" = "apt" ]; then
    apt-get update
    apt-get install -y python3-requests python3-urllib3
elif [ "$PACKAGE_MANAGER" = "pacman" ]; then
    pacman -S --noconfirm python-requests python-urllib3
elif [ "$PACKAGE_MANAGER" = "zypper" ]; then
    zypper install -y python3-requests python3-urllib3
fi

# 使用 pip 安裝額外的套件
$PIP_CMD install $PIP_EXTRA_ARGS --upgrade pip
$PIP_CMD install $PIP_EXTRA_ARGS requests urllib3

# 驗證安裝
echo -e "${YELLOW}驗證 Redfish API 套件安裝...${NC}"
python3 -c "import requests; import json; import urllib3; print('✅ Redfish API 所需套件已正確安裝')" || {
    echo -e "${RED}❌ Redfish API 套件安裝失敗${NC}"
    exit 1
}

# 安裝繪圖與分析套件（preconditioning_time_check 需要）
echo -e "${YELLOW}安裝繪圖與分析套件（matplotlib、pandas、numpy）...${NC}"
$PIP_CMD install $PIP_EXTRA_ARGS matplotlib pandas numpy || true

# 設定無頭環境下的 matplotlib 後端（避免無顯示環境報錯）
if ! grep -q "export MPLBACKEND=Agg" ~/.bashrc; then
    echo "export MPLBACKEND=Agg" >> ~/.bashrc
    echo -e "${GREEN}✅ 已設定 MPLBACKEND=Agg（無頭環境）${NC}"
fi

# 重新載入環境變數
source ~/.bashrc

# 確保 --user 安裝的套件可以被找到
if [ -d ~/.local/bin ]; then
    export PATH="$PATH:~/.local/bin"
    if ! grep -q "export PATH=\$PATH:~/.local/bin" ~/.bashrc 2>/dev/null; then
        echo 'export PATH=$PATH:~/.local/bin' >> ~/.bashrc
    fi
fi

# 確保 Python 可以找到用戶安裝的套件
USER_SITE=$(python3 -m site --user-site 2>/dev/null || echo '')
if [ -n "$USER_SITE" ] && [ -d "$USER_SITE" ]; then
    export PYTHONPATH="$PYTHONPATH:$USER_SITE"
fi

# 執行 set_env_variable.py 以自動設定環境變數
python3 "$PROJECT_ROOT/provisioning/set_env_variable.py" 2>/dev/null || {
    echo -e "${YELLOW}⚠️ 無法執行 set_env_variable.py，繼續安裝流程...${NC}"
}

# 最終驗證關鍵套件（特別是 pandas）
echo -e "${YELLOW}執行最終驗證，確保關鍵套件已正確安裝...${NC}"
FINAL_FAILED=()

# 檢查關鍵套件
for pkg in numpy pandas openpyxl; do
    if python3 -c "import $pkg" 2>/dev/null; then
        echo -e "${GREEN}✅ $pkg 驗證通過${NC}"
    else
        echo -e "${RED}❌ $pkg 驗證失敗${NC}"
        FINAL_FAILED+=("$pkg")
    fi
done

# 如果有套件驗證失敗，嘗試自動修復
if [ ${#FINAL_FAILED[@]} -gt 0 ]; then
    echo -e "${YELLOW}發現缺失的關鍵套件，嘗試自動修復...${NC}"
    
    FINAL_STILL_FAILED=()
    for pkg in "${FINAL_FAILED[@]}"; do
        echo -e "${YELLOW}嘗試安裝 $pkg...${NC}"
        
        INSTALLED=false
        
        # 方法 1: 使用系統安裝
        if $PIP_CMD install $PIP_EXTRA_ARGS "$pkg" 2>/dev/null; then
            INSTALLED=true
        else
            # 方法 2: 嘗試使用 --user
            if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]] || [ "$OS_ID" = "rhel" ] || [ "$OS_ID" = "centos" ] || [ "$OS_ID" = "rocky" ] || [ "$OS_ID" = "almalinux" ]; then
                echo -e "${YELLOW}嘗試使用 --user 安裝 $pkg...${NC}"
                if $PIP_CMD install --user "$pkg" 2>/dev/null; then
                    INSTALLED=true
                fi
            fi
        fi
        
        # 再次驗證
        if python3 -c "import $pkg" 2>/dev/null; then
            echo -e "${GREEN}✅ $pkg 安裝成功${NC}"
        else
            echo -e "${RED}⚠️ $pkg 安裝失敗${NC}"
            FINAL_STILL_FAILED+=("$pkg")
        fi
    done
    
    # 更新失敗列表
    FINAL_FAILED=("${FINAL_STILL_FAILED[@]}")
    
    # 如果仍有套件失敗，顯示詳細的錯誤訊息和解決方案
    if [ ${#FINAL_FAILED[@]} -gt 0 ]; then
        echo -e "${RED}========================================${NC}"
        echo -e "${RED}警告：以下關鍵套件驗證失敗：${FINAL_FAILED[*]}${NC}"
        echo -e "${YELLOW}請嘗試以下方法安裝：${NC}"
        echo -e "${YELLOW}方法 1: 系統安裝${NC}"
        echo -e "${YELLOW}  python3 -m pip install ${FINAL_FAILED[*]}${NC}"
        if [[ "$PIP_EXTRA_ARGS" == *"--break-system-packages"* ]]; then
            echo -e "${YELLOW}  python3 -m pip install --break-system-packages ${FINAL_FAILED[*]}${NC}"
        fi
        echo -e "${YELLOW}方法 2: 用戶安裝（如果系統安裝失敗）${NC}"
        echo -e "${YELLOW}  python3 -m pip install --user ${FINAL_FAILED[*]}${NC}"
        echo -e "${YELLOW}方法 3: 從套件庫安裝（如果可用）${NC}"
        if [ "$PACKAGE_MANAGER" = "dnf" ] || [ "$PACKAGE_MANAGER" = "yum" ]; then
            echo -e "${YELLOW}  dnf install -y python3-pandas python3-numpy${NC}"
        fi
        echo -e "${RED}========================================${NC}"
    else
        echo -e "${GREEN}✅ 所有關鍵套件已成功修復並驗證通過！${NC}"
    fi
else
    echo -e "${GREEN}✅ 所有關鍵套件驗證通過！${NC}"
fi

echo -e "${GREEN}✅ 環境設定完成！${NC}"
echo ""
echo -e "${YELLOW}════════════════════════════════════════════════════════════${NC}"
echo -e "${YELLOW}重要提示：PATH 環境變數已設定${NC}"
echo -e "${YELLOW}════════════════════════════════════════════════════════════${NC}"
echo -e "${YELLOW}PATH 已加入到以下配置檔：${NC}"
echo -e "${YELLOW}  • ~/.bash_profile (SSH 互動式登入)${NC}"
echo -e "${YELLOW}  • ~/.bashrc (互動式非登入 shell)${NC}"
echo -e "${YELLOW}  • ~/.profile (GUI 桌面環境如 Gnome)${NC}"
echo -e "${YELLOW}  • /etc/profile.d/local-bin-path.sh (系統級別，所有用戶)${NC}"
echo ""
echo -e "${YELLOW}如果您是在 GUI 桌面環境（如 Gnome）執行：${NC}"
echo -e "${YELLOW}  1. 請關閉並重新開啟終端視窗，或${NC}"
echo -e "${YELLOW}  2. 執行以下命令重新載入環境變數：${NC}"
echo -e "${YELLOW}     source ~/.profile${NC}"
echo -e "${YELLOW}     source ~/.bashrc${NC}"
echo ""
echo -e "${YELLOW}或者直接使用完整路徑執行 fio：${NC}"
echo -e "${YELLOW}  /usr/local/bin/fio --version${NC}"
echo -e "${YELLOW}════════════════════════════════════════════════════════════${NC}"
echo ""
echo -e "${GREEN}您現在可以執行：${YELLOW}./main/Solidigm_SPTT_Performance.py${NC}"
echo -e "${GREEN}環境設定日誌已保存在：${YELLOW}$SETUP_LOG${NC}" 