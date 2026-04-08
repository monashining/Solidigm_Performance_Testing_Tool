#!/bin/bash

# 確認使用者是否有輸入裝置名
if [ -z "$1" ]; then
  echo "❗ 用法: $0 /dev/nvmeX"
  echo "例如: $0 /dev/nvme4"
  exit 1
fi

NVME_DEV="$1"

echo "==============================="
echo "🔍 NVMe 健康檢查工具"
echo "裝置: $NVME_DEV"
echo "==============================="

# 顯示錯誤紀錄
echo -e "\n🚨 [1] NVMe Error Log:"
nvme error-log $NVME_DEV || echo "⚠️ 無法讀取 error-log"

# 顯示 SMART 資訊
echo -e "\n💡 [2] NVMe SMART Log:"
nvme smart-log $NVME_DEV || echo "⚠️ 無法讀取 smart-log"

# 顯示 dmesg 相關訊息
echo -e "\n🧾 [3] dmesg kernel logs:"
DEV_NAME=$(basename $NVME_DEV)
dmesg | grep -i "$DEV_NAME" || echo "⚠️ 無 dmesg 記錄"

echo -e "\n✅ 檢查完成"
