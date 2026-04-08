#!/usr/bin/env python3

import requests
import json
import os
import base64
import sys
from utils.bmc_config_selector import select_bmc_config_and_server

def load_config(config_file='bmc_config.json'):
    """載入配置文件"""
    try:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        config_path = os.path.join(script_dir, config_file)
        with open(config_path, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"載入配置文件時發生錯誤: {str(e)}")
        return None

def list_sensors():
    """列出所有可用的感測器"""
    config = load_config()
    if not config:
        return

    current_server = config.get('current_server')
    if not current_server:
        print("配置文件中未找到 current_server")
        return

    server_config = config['bmc_servers'].get(current_server)
    if not server_config:
        print(f"未找到伺服器 {current_server} 的配置")
        return

    # 設定認證資訊
    username = server_config['username']
    password = server_config['password']
    auth_str = base64.b64encode('{}:{}'.format(username, password).encode()).decode()
    headers = {
        'Authorization': 'Basic {}'.format(auth_str)
    }

    try:
        url = f"https://{server_config['bmc_ip']}/redfish/v1/Chassis/Self/Sensors"
        response = requests.get(
            url,
            headers=headers,
            verify=False
        )
        response.raise_for_status()
        sensors = response.json()
        
        print("\n可用的感測器列表：")
        print("=" * 50)
        for sensor in sensors.get('Members', []):
            sensor_id = sensor['@odata.id'].split('/')[-1]
            print(f"- {sensor_id}")
        print("=" * 50)
        print("\n您可以在 bmc_config.json 中的 monitored_ssds 列表中添加要監控的感測器")
        print("例如：")
        print('"monitored_ssds": ["M2_AMB_TEMP_1", "CPU0_TEMP", "DIMMG0_TEMP"]')
        print("\n")
        
    except Exception as e:
        print(f"獲取感測器列表時發生錯誤: {str(e)}")

if __name__ == "__main__":
    bmc_manager, bmc_config_path, server_id = select_bmc_config_and_server()
    list_sensors() 