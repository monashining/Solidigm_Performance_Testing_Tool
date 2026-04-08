# 支援的測試案例類型總覽

## 測試類型分類

本工具支援以下 **4 種主要測試類型**：

### 1. Bandwidth Test (頻寬測試)
**目的**: 測試 SSD 的讀寫頻寬效能

**支援的產品系列**:
- ✅ D3 Product Family
- ✅ D5 Product Family  
- ✅ D7 Product Family

**測試案例檔案**:
- `D3_Bandwith_test_cases.json`
- `D5_Bandwith_test_cases.json`
- `D7_Bandwith_test_cases.json`

**常見測試項目**:
- 128KB Sequential Read/Write
- 4KB Random Read/Write
- 8KB Random Read/Write
- 16KB Random Read/Write (部分產品)
- Random Prefill (預處理)

---

### 2. Consistency Test (一致性測試)
**目的**: 測試 SSD 在長時間運行下的效能一致性

**支援的產品系列**:
- ✅ D5 Product Family
- ✅ D7 Product Family

**測試案例檔案**:
- `D5_Consistency_test_cases.json`
- `D7_Consistency_test_cases.json`

**常見測試項目**:
- Consistency_4KB_Random_Read/Write
- Consistency_8KB_Random_Read/Write
- Consistency_16KB_Random_Read/Write
- Consistency_4KB/8KB_Mixed_RW_70_30 (70% Read / 30% Write)
- Consistency_128KB_Seq_Read/Write (部分產品)

---

### 3. Latency Test (延遲測試)
**目的**: 測試 SSD 的 I/O 延遲表現

**支援的產品系列**:
- ✅ D5 Product Family
- ✅ D7 Product Family

**測試案例檔案**:
- `D5_Latency_test_cases.json`
- `D7_Latency_test_cases.json`

**常見測試項目**:
- 4KB Read/Write QD1/QD32
- 4KB Random Read/Write QD1/QD32
- 8KB Random Read/Write QD1/QD32
- 16KB Read/Write QD1/QD32 (部分產品)

---

### 4. QoS Test (服務品質測試)
**目的**: 測試 SSD 的服務品質，重點關注延遲一致性和持續負載下的效能

**支援的產品系列**:
- ✅ D5 Product Family
- ✅ D7 Product Family

**測試案例檔案**:
- `D5_QoS_test_cases.json`
- `D7_QoS_test_cases.json`

**常見測試項目**:
- QoS_4KB_Random_Read/Write QD1 (p99, p99.9, p99.99)
- QoS_8KB_Random_Read/Write QD1 (p99, p99.9, p99.99)
- QoS_4KB/8KB_Random_Read/Write QD32 (p99, p99.9, p99.99)

---

## 產品系列支援矩陣

| 測試類型 | D3 Family | D5 Family | D7 Family |
|---------|:---------:|:---------:|:---------:|
| **Bandwidth** | ✅ | ✅ | ✅ |
| **Consistency** | ❌ | ✅ | ✅ |
| **Latency** | ❌ | ✅ | ✅ |
| **QoS** | ❌ | ✅ | ✅ |

---

## 測試執行選項

在主程式中，您可以選擇：

1. **[1] Bandwidth test** - 執行頻寬測試
2. **[2] Consistency test** - 執行一致性測試
3. **[3] Latency test** - 執行延遲測試
4. **[4] QoS test** - 執行服務品質測試
5. **[5] Execute all tests sequentially** - 依序執行所有測試 (Bandwidth → Consistency → Latency → QoS)

---

## 測試案例詳細說明

### Bandwidth Test 詳細項目

**Sequential Tests (順序讀寫)**:
- `128KB_Seq_Read` - 128KB 順序讀取
- `128KB_Seq_Write` - 128KB 順序寫入

**Random Tests (隨機讀寫)**:
- `4KB_Random_Read` - 4KB 隨機讀取
- `4KB_Random_Write` - 4KB 隨機寫入
- `8KB_Random_Read` - 8KB 隨機讀取
- `8KB_Random_Write` - 8KB 隨機寫入
- `16KB_Random_Read` - 16KB 隨機讀取 (部分產品)
- `16KB_Random_Write` - 16KB 隨機寫入 (部分產品)

**Prefill Tests (預處理)**:
- `Only_4K_Random_Prefill` - 4KB 隨機預處理
- `Only_8K_Random_Prefill` - 8KB 隨機預處理
- `Only_16K_Random_Prefill` - 16KB 隨機預處理 (部分產品)

### Consistency Test 詳細項目

**Random Tests**:
- `Consistency_4KB_Random_Read/Write`
- `Consistency_8KB_Random_Read/Write`
- `Consistency_16KB_Random_Read/Write`

**Mixed Tests (混合讀寫)**:
- `Consistency_4KB_Mixed_RW_70_30` - 70% Read / 30% Write
- `Consistency_8KB_Mixed_RW_70_30` - 70% Read / 30% Write

**Sequential Tests (部分產品)**:
- `Consistency_128KB_Seq_Read/Write`

### Latency Test 詳細項目

**QD1 Tests (Queue Depth 1)**:
- `4KB Read/Write QD1`
- `4KB Random Read/Write QD1`
- `8KB Random Read/Write QD1`
- `16KB Read/Write QD1` (部分產品)

**QD32 Tests (Queue Depth 32)**:
- `4KB Read/Write QD32`
- `4KB Random Read/Write QD32`
- `8KB Random Read/Write QD32`
- `16KB Read/Write QD32` (部分產品)

### QoS Test 詳細項目

**Percentile Tests (百分位數測試)**:
- `QoS_4KB_Random_Read/Write QD1 p99` - 99 百分位數
- `QoS_4KB_Random_Read/Write QD1 p99.9` - 99.9 百分位數
- `QoS_4KB_Random_Read/Write QD1 p99.99` - 99.99 百分位數
- `QoS_8KB_Random_Read/Write QD1 p99/p99.9/p99.99`
- `QoS_4KB/8KB_Random_Read/Write QD32 p99/p99.9/p99.99` (部分產品)

---

## 總結

- **總測試類型**: 4 種 (Bandwidth, Consistency, Latency, QoS)
- **總產品系列**: 3 個 (D3, D5, D7)
- **總測試案例檔案**: 9 個 JSON 檔案
- **D3 Family 支援**: 僅 Bandwidth 測試
- **D5/D7 Family 支援**: 全部 4 種測試類型





















