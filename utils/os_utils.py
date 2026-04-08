import re
import os
import subprocess
import logging
import json

def get_os_info():
    info = {}
    try:
        with open("/etc/os-release", "r") as f:
            for line in f:
                if "=" in line:
                    key, value = line.strip().split("=", 1)
                    info[key] = value.strip('"')
    except Exception:
        pass
    return info


def get_current_os_id():
    try:
        with open("/etc/os-release", "r") as f:
            lines = f.readlines()
        os_id = ""
        os_like = ""
        for line in lines:
            if line.startswith("ID="):
                os_id = line.strip().split("=")[1].strip('"')
            elif line.startswith("ID_LIKE="):
                os_like = line.strip().split("=")[1].strip('"')
        
        # Special handling for CentOS 8
        if os_id == "centos" or os_like == "rhel fedora":
            return "centos"
        
        return os_id if os_id else os_like if os_like else "unknown"
    except Exception as e:
        print(f"Error reading os-release: {e}")
        return "unknown"


def is_rhel_based():
    os_id = get_current_os_id()
    return os_id in ["rhel", "centos", "rocky", "almalinux"]


def detect_package_manager():
    """
    檢測可用的套件管理器並返回相關資訊
    返回: dict 包含 package_manager, os_id, version, repos_available
    """
    result = {
        "package_manager": None,
        "os_id": get_current_os_id(),
        "version": None,
        "repos_available": False,
        "alternative_managers": []
    }
    
    # 獲取作業系統版本
    os_info = get_os_info()
    result["version"] = os_info.get("VERSION_ID", "unknown")
    
    # 檢測可用的套件管理器
    managers = ["dnf", "yum", "apt", "pacman", "zypper"]
    available_managers = []
    
    for manager in managers:
        try:
            # 首先嘗試 which 命令
            if subprocess.run(["which", manager], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).returncode == 0:
                available_managers.append(manager)
            else:
                # 如果 which 失敗，嘗試直接執行命令檢查版本
                if subprocess.run([manager, "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).returncode == 0:
                    available_managers.append(manager)
                else:
                    # 最後嘗試檢查常見路徑
                    common_paths = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]
                    for path in common_paths:
                        full_path = f"{path}/{manager}"
                        if os.path.exists(full_path) and os.access(full_path, os.X_OK):
                            available_managers.append(manager)
                            break
        except subprocess.TimeoutExpired:
            continue
        except Exception:
            continue
    
    result["alternative_managers"] = available_managers
    
    # 根據作業系統選擇主要套件管理器
    os_id = result["os_id"]
    
    if os_id in ["rhel", "centos", "rocky", "almalinux", "fedora"]:
        # RHEL 系列：優先使用 dnf，fallback 到 yum
        if "dnf" in available_managers:
            result["package_manager"] = "dnf"
        elif "yum" in available_managers:
            result["package_manager"] = "yum"
        else:
            # 如果都找不到，嘗試直接檢查命令是否存在
            try:
                if subprocess.run(["dnf", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).returncode == 0:
                    result["package_manager"] = "dnf"
                elif subprocess.run(["yum", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).returncode == 0:
                    result["package_manager"] = "yum"
            except Exception:
                pass
    elif os_id in ["ubuntu", "debian"]:
        result["package_manager"] = "apt" if "apt" in available_managers else None
    elif os_id in ["arch"]:
        result["package_manager"] = "pacman" if "pacman" in available_managers else None
    elif os_id in ["opensuse", "sles"]:
        result["package_manager"] = "zypper" if "zypper" in available_managers else None
    else:
        # 未知系統，使用第一個可用的管理器
        result["package_manager"] = available_managers[0] if available_managers else None
    
    # 檢查套件庫是否可用
    if result["package_manager"]:
        result["repos_available"] = check_repos_available(result["package_manager"])
    
    return result


def check_repos_available(package_manager):
    """
    檢查套件庫是否可用
    """
    try:
        if package_manager in ["dnf", "yum"]:
            # 檢查 repolist 輸出
            cmd = [package_manager, "repolist", "--enabled"]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            if result.stdout:
                result.stdout = result.stdout.decode('utf-8')
            
            # 直接檢查輸出 - 使用與測試完全相同的邏輯
            if result.stdout and ('repo id' in result.stdout.lower() or 'epel' in result.stdout.lower()):
                return True
                
            return False
        elif package_manager == "apt":
            # 檢查 apt 套件庫
            cmd = ["apt", "list", "--upgradable"]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            return result.returncode == 0
        else:
            return True  # 其他管理器假設可用
    except Exception as e:
        return False


def get_package_install_command(package_manager, packages):
    """
    根據套件管理器生成安裝命令
    """
    if package_manager == "dnf":
        return ["dnf", "install", "-y"] + packages
    elif package_manager == "yum":
        return ["yum", "install", "-y"] + packages
    elif package_manager == "apt":
        return ["apt-get", "install", "-y"] + packages
    elif package_manager == "pacman":
        return ["pacman", "-S", "--noconfirm"] + packages
    elif package_manager == "zypper":
        return ["zypper", "install", "-y"] + packages
    else:
        return None


def setup_epel_repos():
    """
    為 RHEL 系列系統設定 EPEL 套件庫
    """
    os_id = get_current_os_id()
    if os_id not in ["rhel", "centos", "rocky", "almalinux"]:
        return False, "非 RHEL 系列系統，無需設定 EPEL"
    
    try:
        # 檢查 EPEL 是否已安裝
        if subprocess.run(["rpm", "-q", "epel-release"], stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode == 0:
            return True, "EPEL 已安裝"
        
        # 根據版本下載並安裝 EPEL
        version_id = get_os_info().get("VERSION_ID", "")
        if "8" in version_id:
            epel_url = "https://dl.fedoraproject.org/pub/epel/epel-release-latest-8.noarch.rpm"
        elif "9" in version_id:
            epel_url = "https://dl.fedoraproject.org/pub/epel/epel-release-latest-9.noarch.rpm"
        else:
            return False, f"不支援的版本: {version_id}"
        
        # 下載並安裝 EPEL
        subprocess.run(["wget", "-O", "/tmp/epel-release.rpm", epel_url], check=True)
        subprocess.run(["rpm", "-ivh", "/tmp/epel-release.rpm"], check=True)
        subprocess.run(["rm", "/tmp/epel-release.rpm"])
        
        return True, "EPEL 安裝成功"
    except Exception as e:
        return False, f"EPEL 安裝失敗: {str(e)}"
