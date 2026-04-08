import os
from utils.bmc_config_manager import BMCConfigManager

def select_bmc_config_and_server(config_dir=None):
    """
    讓使用者互動式選擇 BMC 設定檔與伺服器，回傳 BMCConfigManager 實例、config 路徑與 current_server 設定。
    """
    if config_dir is None:
        # 使用專案根目錄
        config_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "provisioning")
    
    configs = [f for f in os.listdir(config_dir) if f.startswith("bmc_config") and f.endswith(".json")]
    if not configs:
        raise FileNotFoundError(f"在 {config_dir} 找不到任何 bmc_config*.json 檔案")
    print("請選擇要使用的 BMC 設定檔：")
    for idx, fname in enumerate(configs, 1):
        print(f"{idx}. {fname}")
    while True:
        try:
            choice = int(input("請輸入編號: ")) - 1
            if 0 <= choice < len(configs):
                break
            else:
                print("請輸入有效的編號。")
        except Exception:
            print("請輸入數字。")
    config_path = os.path.join(config_dir, configs[choice])
    bmc_manager = BMCConfigManager(config_path=config_path)
    # 讓使用者選擇 current_server
    servers = bmc_manager.list_servers()
    print("可用伺服器：")
    for idx, sid in enumerate(servers, 1):
        print(f"{idx}. {sid} ({servers[sid]['hostname']})")
    while True:
        try:
            s_choice = int(input("請選擇伺服器編號: ")) - 1
            if 0 <= s_choice < len(servers):
                break
            else:
                print("請輸入有效的編號。")
        except Exception:
            print("請輸入數字。")
    server_id = list(servers.keys())[s_choice]
    bmc_manager.set_current_server(server_id)
    current_server = bmc_manager.get_current_server_config()
    print(f"已載入設定檔：{config_path}")
    print(f"目前伺服器：{current_server['hostname']} ({current_server['bmc_ip']})")
    return bmc_manager, config_path, server_id 