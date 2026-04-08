#!/usr/bin/env python3

import subprocess
import logging
import json
import requests
from typing import Optional, Dict, Any
import csv
import os
from datetime import datetime
import urllib3
import warnings

# 禁用 InsecureRequestWarning
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class SystemInfo:
    def __init__(self):
        self._setup_logging()  # 先初始化 logger
        self.bmc_config = self._load_bmc_config()
        self.selected_bmc = None

    def _setup_logging(self):
        """設置日誌記錄"""
        self.logger = logging.getLogger(__name__)
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)

    def _load_bmc_config(self):
        """載入 BMC 配置"""
        try:
            # 使用專案根目錄
            config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "provisioning", "bmc_config.json")
            # 讀取配置文件
            with open(config_path, 'r') as f:
                config = json.load(f)
                return config
        except FileNotFoundError:
            self.logger.error(f"找不到 BMC 配置文件 ({config_path})")
            return {"bmc_servers": {}}
        except json.JSONDecodeError:
            self.logger.error("BMC 配置文件格式錯誤")
            return {"bmc_servers": {}}

    def _save_bmc_config(self):
        """保存 BMC 配置"""
        try:
            # 使用專案根目錄
            config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "provisioning", "bmc_config.json")
            with open(config_path, 'w') as f:
                json.dump(self.bmc_config, f, indent=4)
            return True
        except Exception as e:
            self.logger.error(f"保存 BMC 配置時發生錯誤: {str(e)}")
            return False

    def add_bmc_server(self):
        """新增 BMC 伺服器"""
        print("\n新增 BMC 伺服器：")
        name = input("伺服器名稱: ").strip()
        host = input("BMC IP 地址: ").strip()
        username = input("使用者名稱: ").strip()
        password = input("密碼: ").strip()
        
        new_server = {
            "name": name,
            "host": host,
            "username": username,
            "password": password,
            "verify_ssl": False
        }
        
        self.bmc_config["bmc_servers"].append(new_server)
        if self._save_bmc_config():
            print("✅ BMC 伺服器新增成功！")
            return True
        return False

    def edit_bmc_server(self, index):
        """編輯 BMC 伺服器"""
        if not 0 <= index < len(self.bmc_config["bmc_servers"]):
            print("無效的伺服器索引")
            return False
            
        server = self.bmc_config["bmc_servers"][index]
        print(f"\n編輯 BMC 伺服器 {server['name']}：")
        
        name = input(f"伺服器名稱 [{server['name']}]: ").strip() or server['name']
        host = input(f"BMC IP 地址 [{server['host']}]: ").strip() or server['host']
        username = input(f"使用者名稱 [{server['username']}]: ").strip() or server['username']
        password = input("密碼 (留空表示不修改): ").strip()
        
        server.update({
            "name": name,
            "host": host,
            "username": username
        })
        
        if password:
            server["password"] = password
            
        if self._save_bmc_config():
            print("✅ BMC 伺服器更新成功！")
            return True
        return False

    def select_bmc_server(self):
        """讓使用者選擇 BMC 伺服器或本地測試平台"""
        while True:
            servers = self.bmc_config.get("bmc_servers", {})
            
            print("\n可用的 BMC 伺服器：")
            if servers:
                for i, (server_id, server) in enumerate(servers.items(), 1):
                    print(f"{i}. {server['hostname']} ({server['bmc_ip']}) - {server['vendor']} {server['model']}")
            else:
                print("目前沒有可用的 BMC 伺服器")
            
            # 添加本地測試平台選項
            local_platform_option_num = len(servers) + 1
            print(f"{local_platform_option_num}. 本地測試平台 (推薦選擇 - 自動擷取目前測試系統資訊)")
            
            try:
                choice = int(input(f"\n請選擇 BMC 伺服器或本地測試平台 (輸入編號 1-{local_platform_option_num}): "))
                
                if 1 <= choice <= len(servers):
                    # 選擇標準 BMC 伺服器
                    server_id = list(servers.keys())[choice - 1]
                    self.selected_bmc = {
                        "host": servers[server_id]["bmc_ip"],
                        "username": servers[server_id]["username"],
                        "password": servers[server_id]["password"]
                    }
                    print(f"\n已選擇: {servers[server_id]['hostname']}")
                    return True
                elif choice == local_platform_option_num:
                    # 選擇本地測試平台
                    print(f"\n已選擇: 本地測試平台")
                    print("⚠️  注意：本地測試平台將僅獲取本地系統資訊，無法獲取 BMC 相關資訊")
                    self.selected_bmc = None  # 標記為本地測試平台
                    return True
                else:
                    print(f"無效的選擇，請輸入 1-{local_platform_option_num} 之間的數字")
            except ValueError:
                print("請輸入有效的數字")

    def get_system_info(self):
        """獲取系統資訊"""
        try:
            # 獲取本地系統資訊
            local_model = self._get_local_system_model()
            
            # 根據是否選擇 BMC 伺服器來決定獲取哪些資訊
            if self.selected_bmc:
                # 標準 BMC 伺服器：獲取完整的系統資訊
                bmc_model = self._get_bmc_system_model()
                redfish_version = self._get_redfish_version()
            else:
                # 本地測試平台：僅獲取本地資訊
                bmc_model = "本地測試平台 - 無 BMC 介面"
                redfish_version = "N/A"
            
            # 獲取 CPU 資訊
            cpu_info = self.get_cpu_info()
            
            # 獲取記憶體資訊
            memory_info = self.get_memory_info()
            
            # 獲取作業系統資訊
            os_info = self.get_os_info()
            
            # 獲取 BIOS 資訊
            bios_info = self.get_bios_info()
            
            # 獲取 fio 版本
            fio_version = self._get_fio_version()
            
            return {
                'local_model': local_model,
                'bmc_model': bmc_model,
                'redfish_version': redfish_version,
                'cpu_model': cpu_info.get('model', 'N/A'),
                'cpu_cores': cpu_info.get('cores', 'N/A'),
                'memory_size': memory_info.get('size', 'N/A'),
                'os_version': os_info.get('version', 'N/A'),
                'kernel_version': os_info.get('kernel', 'N/A'),
                'bios_version': bios_info.get('version', 'N/A'),
                'fio_version': fio_version
            }
        except Exception as e:
            logging.error(f"獲取系統資訊時發生錯誤: {str(e)}")
            return None

    def get_cpu_info(self):
        """獲取 CPU 資訊"""
        try:
            # 獲取 CPU 型號
            cpu_model = subprocess.run(
                "cat /proc/cpuinfo | grep 'model name' | uniq | cut -d':' -f2",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取 CPU 核心數
            cpu_cores = subprocess.run(
                "nproc",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取 CPU governor 資訊
            cpu_governor = "N/A"
            try:
                # 方法1: 檢查路徑是否存在
                cpu0_governor_path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"
                if os.path.exists(cpu0_governor_path):
                    try:
                        with open(cpu0_governor_path, 'r') as f:
                            cpu_governor = f.read().strip()
                            print(f"✅ 成功從 {cpu0_governor_path} 讀取 CPU Governor: {cpu_governor}")
                    except Exception as e:
                        print(f"⚠️ 無法讀取 {cpu0_governor_path}: {e}")
                        cpu_governor = "N/A"
                else:
                    print(f"⚠️ 路徑不存在: {cpu0_governor_path}")
                
                # 方法2: 如果方法1失敗，嘗試使用 shell 命令
                if cpu_governor == "N/A":
                    print("🔄 嘗試使用 shell 命令獲取 CPU Governor...")
                    governor_result = subprocess.run(
                        "cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | head -1",
                        shell=True, capture_output=True, text=True
                    )
                    if governor_result.returncode == 0 and governor_result.stdout.strip():
                        cpu_governor = governor_result.stdout.strip()
                        print(f"✅ 成功使用 shell 命令獲取 CPU Governor: {cpu_governor}")
                    else:
                        print(f"⚠️ Shell 命令失敗: {governor_result.stderr}")
                
                # 方法3: 嘗試使用 cpufreq-info 命令
                if cpu_governor == "N/A":
                    print("🔄 嘗試使用 cpufreq-info 命令...")
                    try:
                        cpufreq_result = subprocess.run(
                            "cpufreq-info -p 2>/dev/null | head -1",
                            shell=True, capture_output=True, text=True
                        )
                        if cpufreq_result.returncode == 0 and cpufreq_result.stdout.strip():
                            cpu_governor = cpufreq_result.stdout.strip()
                            print(f"✅ 成功使用 cpufreq-info 獲取 CPU Governor: {cpu_governor}")
                    except Exception as e:
                        print(f"⚠️ cpufreq-info 命令失敗: {e}")
                
                # 方法4: 檢查是否有其他可能的路徑
                if cpu_governor == "N/A":
                    print("🔄 檢查其他可能的 CPU Governor 路徑...")
                    possible_paths = [
                        "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor",
                        "/proc/cpuinfo",
                        "/sys/kernel/debug/cpu_freq/current_governor"
                    ]
                    for path in possible_paths:
                        if os.path.exists(path):
                            print(f"📁 發現路徑: {path}")
                            try:
                                with open(path, 'r') as f:
                                    content = f.read().strip()
                                    if content and content != "N/A":
                                        cpu_governor = content
                                        print(f"✅ 從 {path} 讀取到: {cpu_governor}")
                                        break
                            except Exception as e:
                                print(f"⚠️ 無法讀取 {path}: {e}")
                
            except Exception as e:
                logging.warning(f"無法獲取 CPU governor 資訊: {e}")
                print(f"❌ CPU Governor 收集過程中發生錯誤: {e}")
                cpu_governor = "N/A"
            
            return {
                'model': cpu_model,
                'cores': cpu_cores,
                'governor': cpu_governor
            }
        except Exception as e:
            logging.error(f"獲取 CPU 資訊時發生錯誤: {str(e)}")
            return {'model': 'N/A', 'cores': 'N/A', 'governor': 'N/A'}

    def get_memory_info(self):
        """獲取記憶體資訊"""
        try:
            # 獲取記憶體大小（GB）
            memory_size = subprocess.run(
                "free -g | grep 'Mem:' | awk '{print $2}'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'size': f"{memory_size} GB"
            }
        except Exception as e:
            logging.error(f"獲取記憶體資訊時發生錯誤: {str(e)}")
            return {'size': 'N/A'}

    def get_os_info(self):
        """獲取作業系統資訊"""
        try:
            # 獲取作業系統版本
            os_version = subprocess.run(
                "cat /etc/os-release | grep PRETTY_NAME | cut -d= -f2 | tr -d '\"'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取核心版本
            kernel_version = subprocess.run(
                "uname -r",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'version': os_version,
                'kernel': kernel_version
            }
        except Exception as e:
            logging.error(f"獲取作業系統資訊時發生錯誤: {str(e)}")
            return {'version': 'N/A', 'kernel': 'N/A'}

    def get_bios_info(self):
        """獲取 BIOS 版本資訊"""
        try:
            # 方法1: 從 /sys/class/dmi/id/ 讀取 (最可靠)
            bios_version = None
            try:
                bios_version = subprocess.run(
                    "cat /sys/class/dmi/id/bios_version 2>/dev/null",
                    shell=True, capture_output=True, text=True
                ).stdout.strip()
            except:
                pass
            
            # 方法2: 從 dmidecode 讀取 (需要 root 權限)
            if not bios_version:
                try:
                    bios_version = subprocess.run(
                        "sudo dmidecode -s bios-version 2>/dev/null",
                        shell=True, capture_output=True, text=True
                    ).stdout.strip()
                except:
                    pass
            
            # 方法3: 從 /proc/version_signature 讀取 (某些系統)
            if not bios_version:
                try:
                    bios_version = subprocess.run(
                        "cat /proc/version_signature 2>/dev/null",
                        shell=True, capture_output=True, text=True
                    ).stdout.strip()
                except:
                    pass
            
            # 方法4: 從 lshw 讀取 (如果已安裝)
            if not bios_version:
                try:
                    bios_version = subprocess.run(
                        "sudo lshw -class system 2>/dev/null | grep -i 'version:' | head -1 | awk '{print $2}'",
                        shell=True, capture_output=True, text=True
                    ).stdout.strip()
                except:
                    pass
            
            return {
                'version': bios_version if bios_version else 'N/A'
            }
        except Exception as e:
            logging.error(f"獲取 BIOS 資訊時發生錯誤: {str(e)}")
            return {'version': 'N/A'}

    def get_pcie_info(self):
        """獲取 PCIe 資訊"""
        try:
            # 獲取 PCIe 裝置列表
            pcie_devices = subprocess.run(
                "lspci | grep -E '(NVMe|Storage)'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取 PCIe 匯流排資訊
            pcie_bus_info = subprocess.run(
                "lspci -vvv | grep -A 5 -B 5 'LnkCap:'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'storage_devices': pcie_devices.split('\n') if pcie_devices else [],
                'bus_info': pcie_bus_info
            }
        except Exception as e:
            logging.error(f"獲取 PCIe 資訊時發生錯誤: {str(e)}")
            return {'storage_devices': [], 'bus_info': 'N/A'}

    def get_network_info(self):
        """獲取網路資訊"""
        try:
            # 獲取網路介面資訊
            network_interfaces = subprocess.run(
                "ip addr show | grep -E '^[0-9]+:' | awk '{print $2}' | sed 's/://'",
                shell=True, capture_output=True, text=True
            ).stdout.strip().split('\n')
            
            # 獲取網路速度資訊
            network_speed = subprocess.run(
                "ethtool $(ip route | grep default | awk '{print $5}') 2>/dev/null | grep -E 'Speed|Link detected'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'interfaces': network_interfaces,
                'speed_info': network_speed
            }
        except Exception as e:
            logging.error(f"獲取網路資訊時發生錯誤: {str(e)}")
            return {'interfaces': [], 'speed_info': 'N/A'}

    def get_disk_info(self):
        """獲取磁碟資訊"""
        try:
            # 獲取所有磁碟裝置
            disk_devices = subprocess.run(
                "lsblk -d -o NAME,SIZE,TYPE,MOUNTPOINT",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取 NVMe 裝置詳細資訊
            nvme_info = subprocess.run(
                "nvme list",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'all_disks': disk_devices,
                'nvme_devices': nvme_info
            }
        except Exception as e:
            logging.error(f"獲取磁碟資訊時發生錯誤: {str(e)}")
            return {'all_disks': 'N/A', 'nvme_devices': 'N/A'}

    def get_detailed_ssd_info(self, target_devices=None):
        """
        獲取指定 SSD 的詳細資訊，包括 BDF、型號、序號等
        支援 NVMe 和 SATA 裝置
        
        Args:
            target_devices: 要收集資訊的 SSD 裝置名稱列表，如 ['nvme1n1', 'sda']
                          如果為 None，則收集所有 NVMe 和 SATA 裝置的資訊
        
        Returns:
            包含詳細 SSD 資訊的字典
        """
        try:
            ssd_info = {}
            
            if target_devices:
                # 只收集指定裝置的資訊
                devices_to_check = target_devices
                print(f"🔍 只收集指定 SSD 的資訊: {target_devices}")
            else:
                # 獲取所有 NVMe 和 SATA 裝置
                all_devices = []
                
                # 獲取所有 NVMe 裝置
                nvme_devices = subprocess.run(
                    "ls /dev/nvme* 2>/dev/null | grep -E 'nvme[0-9]+n[0-9]+$'",
                    shell=True, capture_output=True, text=True
                ).stdout.strip().split('\n')
                nvme_devices = [d for d in nvme_devices if d]
                
                # 獲取所有 SATA 裝置（排除分區，只取主裝置）
                sata_devices = subprocess.run(
                    "lsblk -d -n -o NAME | grep -E '^sd[a-z]+$'",
                    shell=True, capture_output=True, text=True
                ).stdout.strip().split('\n')
                sata_devices = [d for d in sata_devices if d]
                
                all_devices = nvme_devices + sata_devices
                devices_to_check = all_devices
                print(f"🔍 收集所有儲存裝置的資訊: NVMe={len(nvme_devices)}, SATA={len(sata_devices)}, 總計={len(devices_to_check)}")
            
            if not devices_to_check:
                return {'ssd_devices': 'N/A'}
            
            for device_name in devices_to_check:
                # 處理裝置名稱格式
                device_basename = os.path.basename(device_name)
                if device_name.startswith('/dev/'):
                    device_basename = device_name.replace('/dev/', '')
                elif not device_name.startswith('nvme') and not device_name.startswith('sd'):
                    device_basename = device_name
                
                device_path = f"/sys/block/{device_basename}"
                
                # 檢查裝置是否存在
                if not os.path.exists(device_path):
                    print(f"⚠️ 裝置路徑不存在: {device_path}")
                    continue
                
                # 判斷裝置類型
                is_nvme = device_basename.startswith('nvme')
                is_sata = device_basename.startswith('sd')
                
                # 獲取 BDF 資訊（僅 NVMe 裝置有 PCIe BDF）
                bdf = "N/A"
                if is_nvme:
                    bdf_path = os.path.join(device_path, "device/address")
                    if os.path.exists(bdf_path):
                        try:
                            with open(bdf_path, 'r') as f:
                                bdf = f.read().strip()
                        except:
                            bdf = "N/A"
                # SATA 裝置沒有 PCIe BDF
                
                # 獲取型號
                model = "N/A"
                model_path = os.path.join(device_path, "device/model")
                if os.path.exists(model_path):
                    try:
                        with open(model_path, 'r') as f:
                            model = f.read().strip()
                    except:
                        model = "N/A"
                
                # 獲取序號
                serial = "N/A"
                serial_path = os.path.join(device_path, "device/serial")
                if os.path.exists(serial_path):
                    try:
                        with open(serial_path, 'r') as f:
                            serial = f.read().strip()
                    except:
                        serial = "N/A"
                
                # 獲取韌體版本
                firmware = "N/A"
                if is_nvme:
                    # NVMe 裝置的韌體路徑
                    firmware_path = os.path.join(device_path, "device/firmware_rev")
                    if os.path.exists(firmware_path):
                        try:
                            with open(firmware_path, 'r') as f:
                                firmware = f.read().strip()
                        except:
                            firmware = "N/A"
                elif is_sata:
                    # SATA 裝置的韌體路徑（可能在不同位置）
                    firmware_path = os.path.join(device_path, "device/rev")
                    if os.path.exists(firmware_path):
                        try:
                            with open(firmware_path, 'r') as f:
                                firmware = f.read().strip()
                        except:
                            firmware = "N/A"
                
                # 獲取容量
                capacity = "N/A"
                size_path = os.path.join(device_path, "size")
                if os.path.exists(size_path):
                    try:
                        with open(size_path, 'r') as f:
                            size_bytes = int(f.read().strip()) * 512  # 512 bytes per sector
                            capacity_gb = size_bytes / (1024**3)
                            capacity = f"{capacity_gb:.2f} GB"
                    except:
                        capacity = "N/A"
                
                device_key = device_basename
                ssd_info[device_key] = {
                    'bdf': bdf,
                    'model': model,
                    'serial': serial,
                    'firmware': firmware,
                    'capacity': capacity,
                    'type': 'NVMe' if is_nvme else 'SATA' if is_sata else 'Unknown'
                }
                
                device_type = 'NVMe' if is_nvme else 'SATA' if is_sata else 'Unknown'
                print(f"✅ 已收集 {device_key} ({device_type}) 的資訊: BDF={bdf}, 型號={model}")
            
            return {'ssd_devices': ssd_info}
            
        except Exception as e:
            logging.error(f"獲取詳細 SSD 資訊時發生錯誤: {str(e)}")
            return {'ssd_devices': 'N/A'}

    def get_bios_info(self) -> Dict[str, Any]:
        """
        獲取 BIOS 資訊
        
        Returns:
            包含 BIOS 資訊的字典
        """
        try:
            # 使用 dmidecode 獲取 BIOS 資訊
            result = subprocess.run(['sudo', 'dmidecode', '-t', 'bios'], capture_output=True, text=True)
            if result.returncode == 0:
                bios_info = {}
                for line in result.stdout.split('\n'):
                    if ':' in line:
                        key, value = line.split(':', 1)
                        bios_info[key.strip()] = value.strip()
                return bios_info
            return {}
        except Exception as e:
            logging.error(f"獲取 BIOS 資訊時發生錯誤: {str(e)}")
            return {}

    def get_motherboard_info(self):
        """獲取主機板資訊"""
        try:
            # 獲取主機板資訊
            motherboard_info = subprocess.run(
                "dmidecode -t baseboard",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'info': motherboard_info
            }
        except Exception as e:
            logging.error(f"獲取主機板資訊時發生錯誤: {str(e)}")
            return {'info': 'N/A'}

    def get_temperature_info(self):
        """獲取溫度資訊"""
        try:
            # 獲取 CPU 溫度
            cpu_temp = subprocess.run(
                "sensors | grep -E 'Core|Package' | head -5",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取系統溫度
            system_temp = subprocess.run(
                "sensors | grep -E 'temp|Thermal' | head -5",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'cpu_temperature': cpu_temp,
                'system_temperature': system_temp
            }
        except Exception as e:
            logging.error(f"獲取溫度資訊時發生錯誤: {str(e)}")
            return {'cpu_temperature': 'N/A', 'system_temperature': 'N/A'}

    def get_power_info(self):
        """獲取電源資訊"""
        try:
            # 獲取電源狀態
            power_status = subprocess.run(
                "ipmitool power status",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            # 獲取電源讀數
            power_reading = subprocess.run(
                "ipmitool sensor reading 'System Power'",
                shell=True, capture_output=True, text=True
            ).stdout.strip()
            
            return {
                'power_status': power_status,
                'power_reading': power_reading
            }
        except Exception as e:
            logging.error(f"獲取電源資訊時發生錯誤: {str(e)}")
            return {'power_status': 'N/A', 'power_reading': 'N/A'}

    def get_detailed_system_info(self):
        """獲取詳細的系統資訊"""
        try:
            basic_info = self.get_system_info()
            pcie_info = self.get_pcie_info()
            network_info = self.get_network_info()
            disk_info = self.get_disk_info()
            bios_info = self.get_bios_info()
            motherboard_info = self.get_motherboard_info()
            temperature_info = self.get_temperature_info()
            power_info = self.get_power_info()
            
            return {
                **basic_info,
                'pcie_info': pcie_info,
                'network_info': network_info,
                'disk_info': disk_info,
                'bios_info': bios_info,
                'motherboard_info': motherboard_info,
                'temperature_info': temperature_info,
                'power_info': power_info
            }
        except Exception as e:
            logging.error(f"獲取詳細系統資訊時發生錯誤: {str(e)}")
            return None

    def _get_local_system_model(self):
        """獲取本地系統型號"""
        try:
            # 嘗試從 DMI 獲取系統型號
            result = subprocess.run(
                "dmidecode -s system-product-name",
                shell=True, capture_output=True, text=True
            )
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
            
            # 如果 DMI 失敗，嘗試從 /sys/class/dmi/id/product_name 獲取
            if os.path.exists("/sys/class/dmi/id/product_name"):
                with open("/sys/class/dmi/id/product_name", "r") as f:
                    return f.read().strip()
            
            return "Unknown"
        except Exception as e:
            logging.error(f"獲取本地系統型號時發生錯誤: {str(e)}")
            return "Unknown"

    def _get_bmc_system_model(self):
        """獲取 BMC 系統型號"""
        try:
            if not self.selected_bmc:
                return "Unknown"
                
            # 使用 ipmitool 獲取系統型號
            result = subprocess.run(
                f"ipmitool -I lanplus -H {self.selected_bmc['host']} -U {self.selected_bmc['username']} -P {self.selected_bmc['password']} fru print",
                shell=True, capture_output=True, text=True
            )
            
            if result.returncode == 0:
                for line in result.stdout.split('\n'):
                    if 'Product Name' in line:
                        return line.split(':')[-1].strip()
            
            return "Unknown"
        except Exception as e:
            logging.error(f"獲取 BMC 系統型號時發生錯誤: {str(e)}")
            return "Unknown"

    def _get_redfish_version(self):
        """獲取 Redfish 版本"""
        try:
            if not self.selected_bmc:
                return "Unknown"
                
            # 使用 curl 獲取 Redfish 版本
            result = subprocess.run(
                f"curl -k -u {self.selected_bmc['username']}:{self.selected_bmc['password']} https://{self.selected_bmc['host']}/redfish/v1",
                shell=True, capture_output=True, text=True
            )
            
            if result.returncode == 0:
                try:
                    data = json.loads(result.stdout)
                    return data.get('RedfishVersion', 'Unknown')
                except json.JSONDecodeError:
                    pass
            
            return "Unknown"
        except Exception as e:
            logging.error(f"獲取 Redfish 版本時發生錯誤: {str(e)}")
            return "Unknown"

    def _get_fio_version(self):
        """獲取 fio 版本字串，如 fio-3.37；失敗則回傳 N/A"""
        try:
            result = subprocess.run(["fio", "--version"], capture_output=True, text=True)
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except Exception:
            pass
        try:
            result = subprocess.run(["fio", "-v"], capture_output=True, text=True)
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except Exception:
            pass
        return "N/A"

def write_test_summary(csv_path, server_info, fio_result):
    """寫入測試摘要到 CSV 檔案"""
    try:
        # 確保 results 目錄存在
        os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        
        # 檢查檔案是否存在
        file_exists = os.path.exists(csv_path)
        
        with open(csv_path, 'a', newline='') as f:
            writer = csv.writer(f)
            
            # 如果檔案不存在，寫入標題行
            if not file_exists:
                writer.writerow([
                    '測試時間',
                    '系統型號',
                    'BMC 型號',
                    'Redfish 版本',
                    '測試類型',
                    'IOPS',
                    '吞吐量 (MB/s)',
                    '延遲 (ms)',
                    'CPU 型號',
                    'CPU 核心數',
                    '記憶體大小 (GB)',
                    '作業系統版本',
                    '核心版本',
                    '測試裝置',
                    '測試執行時間'
                ])
            
            # 寫入測試結果
            writer.writerow([
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                server_info.get('local_model', 'N/A'),
                server_info.get('bmc_model', 'N/A'),
                server_info.get('redfish_version', 'N/A'),
                fio_result.get('test_type', 'N/A'),
                fio_result.get('iops', 'N/A'),
                fio_result.get('throughput', 'N/A'),
                fio_result.get('latency', 'N/A'),
                server_info.get('cpu_model', 'N/A'),
                server_info.get('cpu_cores', 'N/A'),
                server_info.get('memory_size', 'N/A'),
                server_info.get('os_version', 'N/A'),
                server_info.get('kernel_version', 'N/A'),
                fio_result.get('device', 'N/A'),
                fio_result.get('execution_time', 'N/A')
            ])
    except Exception as e:
        logging.error(f"寫入測試摘要時發生錯誤: {str(e)}") 