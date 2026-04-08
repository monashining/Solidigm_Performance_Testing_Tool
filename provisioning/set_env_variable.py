#!/usr/bin/env python3
import platform
import os
import json

# 自動偵測 distro 名稱（簡化後以小寫比對）
def get_linux_distro():
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("ID="):
                    return line.strip().split("=")[1].strip('"').lower()
    except:
        return "unknown"

def set_env_variable(project_root):
    distro = get_linux_distro()
    print(f"📦 Detected OS: {distro}")
    
    # 使用絕對路徑尋找設定檔案
    config_path = os.path.join(project_root, "provisioning", "set_env_variable.json")
    with open(config_path) as f:
        config = json.load(f)

    if distro not in config:
        print(f"❌ Unsupported OS: {distro}")
        return

    env_path = os.path.expanduser(config[distro]["env_file"])
    export_cmd = config[distro]["export_cmd"].format(path=project_root)

    with open(env_path, "a") as f:
        f.write(f"\n# Added by SPTT\n{export_cmd}\n")
    print(f"✅ Environment variable added to {env_path}")

if __name__ == "__main__":
    # 獲取專案根目錄（上一層目錄）
    project_root = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
    set_env_variable(project_root)
