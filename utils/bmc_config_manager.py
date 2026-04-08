#!/usr/bin/env python3

import json
import os
from typing import Dict, Any, Optional
import logging
from datetime import datetime

class BMCConfigManager:
    def __init__(self, config_path: str = "../provisioning/bmc_config.json"):
        """
        初始化 BMC 配置管理器
        
        Args:
            config_path: BMC 配置檔案的相對路徑
        """
        self.config_path = os.path.abspath(os.path.join(os.path.dirname(__file__), config_path))
        self.config = self._load_config()
        self._setup_logging()

    def _setup_logging(self):
        """設置日誌"""
        self.logger = logging.getLogger(__name__)
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)

    def _load_config(self) -> Dict[str, Any]:
        """載入 BMC 配置檔案"""
        try:
            with open(self.config_path, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            self.logger.error(f"找不到配置檔案: {self.config_path}")
            raise
        except json.JSONDecodeError:
            self.logger.error(f"配置檔案格式錯誤: {self.config_path}")
            raise

    def _save_config(self):
        """儲存 BMC 配置檔案"""
        try:
            with open(self.config_path, 'w') as f:
                json.dump(self.config, f, indent=4)
            self.logger.info("配置檔案已成功儲存")
        except Exception as e:
            self.logger.error(f"儲存配置檔案時發生錯誤: {str(e)}")
            raise

    def get_current_server(self) -> str:
        """獲取當前使用的伺服器ID"""
        return self.config.get("current_server", "")

    def set_current_server(self, server_id: str) -> None:
        """設置當前使用的伺服器"""
        if server_id not in self.config["bmc_servers"]:
            raise ValueError(f"伺服器 {server_id} 不存在")
        self.config["current_server"] = server_id
        self._save_config()
        self.logger.info(f"已切換到伺服器: {server_id}")

    def get_current_server_config(self) -> Dict:
        """獲取當前伺服器的完整配置"""
        current_server = self.get_current_server()
        if not current_server:
            raise ValueError("未設置當前伺服器")
        return self.get_server(current_server)

    def get_server(self, server_id: str) -> Dict[str, Any]:
        """
        獲取指定伺服器的 BMC 配置
        
        Args:
            server_id: 伺服器 ID
            
        Returns:
            伺服器配置字典，如果找不到則返回 None
        """
        if server_id not in self.config["bmc_servers"]:
            raise ValueError(f"伺服器 {server_id} 不存在")
        return self.config["bmc_servers"][server_id]

    def add_server(self, server_id: str, server_info: Dict[str, Any]):
        """
        新增或更新伺服器 BMC 配置
        
        Args:
            server_id: 伺服器 ID
            server_info: 伺服器配置資訊
        """
        if server_id in self.config["bmc_servers"]:
            raise ValueError(f"伺服器 {server_id} 已存在")
        server_info["last_updated"] = datetime.now().strftime("%Y-%m-%d")
        self.config["bmc_servers"][server_id] = server_info
        self._save_config()
        self.logger.info(f"已成功新增/更新伺服器 {server_id} 的配置")

    def remove_server(self, server_id: str):
        """
        移除指定伺服器的 BMC 配置
        
        Args:
            server_id: 伺服器 ID
        """
        if server_id not in self.config["bmc_servers"]:
            raise ValueError(f"伺服器 {server_id} 不存在")
        if self.get_current_server() == server_id:
            self.config["current_server"] = ""
        del self.config["bmc_servers"][server_id]
        self._save_config()
        self.logger.info(f"已成功移除伺服器 {server_id} 的配置")

    def list_servers(self) -> Dict[str, Dict[str, Any]]:
        """
        列出所有伺服器的 BMC 配置
        
        Returns:
            所有伺服器的配置字典
        """
        return self.config["bmc_servers"]

    def update_default_settings(self, settings: Dict[str, Any]):
        """
        更新預設設定
        
        Args:
            settings: 新的預設設定
        """
        self.config["default_settings"].update(settings)
        self._save_config()
        self.logger.info("已成功更新預設設定")

    def get_default_settings(self) -> Dict[str, Any]:
        """
        獲取預設設定
        
        Returns:
            預設設定字典
        """
        return self.config["default_settings"]

# 使用範例
if __name__ == "__main__":
    # 建立配置管理器實例
    bmc_manager = BMCConfigManager()
    
    # 新增伺服器範例
    new_server = {
        "hostname": "TestServer",
        "bmc_ip": "192.168.1.102",
        "username": "admin",
        "password": "newpassword",
        "model": "PowerEdge R750",
        "location": "Lab C",
        "notes": "Test server",
        "redfish_version": "1.6.0"
    }
    bmc_manager.add_server("server3", new_server)
    
    # 列出所有伺服器
    servers = bmc_manager.list_servers()
    print("所有伺服器配置:")
    for server_id, server_info in servers.items():
        print(f"\n伺服器 {server_id}:")
        for key, value in server_info.items():
            if key != "password":  # 不顯示密碼
                print(f"  {key}: {value}")
    
    # 更新預設設定範例
    new_settings = {
        "timeout": 45,
        "retry_attempts": 5
    }
    bmc_manager.update_default_settings(new_settings)

    # 獲取當前伺服器配置
    try:
        current_server = bmc_manager.get_current_server_config()
        print(f"當前使用的伺服器: {current_server['hostname']}")
        print(f"IP地址: {current_server['bmc_ip']}")
    except ValueError as e:
        print(f"錯誤: {e}")

    # 切換到其他伺服器
    try:
        bmc_manager.set_current_server("server5")
        print("已切換到 server5")
    except ValueError as e:
        print(f"錯誤: {e}") 