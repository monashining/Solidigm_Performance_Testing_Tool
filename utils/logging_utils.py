import os
import logging
from utils.os_utils import get_os_info

def setup_logging(log_file):
    """
    設定日誌紀錄，確保所有日誌輸出到檔案並顯示在終端機。
    
    :param log_file: 要儲存日誌的檔案路徑
    """
    # 確保日誌目錄存在
    log_dir = os.path.dirname(log_file)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir)

    log_formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # File Handler - 指定 UTF-8 編碼以避免中文亂碼
    file_handler = logging.FileHandler(log_file, mode='a', encoding='utf-8')
    file_handler.setFormatter(log_formatter)

    # Console Handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(log_formatter)

    # 清除舊的 handler 並加入新的
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.handlers = []  # 清空舊 handler
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    # 🧠 印出系統資訊
    os_info = get_os_info()
    logging.info(f"🧠 Detected OS: {os_info.get('PRETTY_NAME', 'unknown')}")
    logging.info("✅ Logging setup complete.")
