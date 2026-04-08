# 所有支援的產品型號清單

本文檔列出所有 D3、D5、D7 產品系列中已配置的測試案例產品型號。

---

## D3 Product Family

### Bandwidth Test (頻寬測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `S4520-M2-SATA-480GB-1120-testing` | `D3_Bandwith_test_cases.json` |
| `S4520-2.5-SATA-480GB` | `D3_Bandwith_test_cases.json` |
| `S4520-M2-SATA-480GB` | `D3_Bandwith_test_cases.json` |

**總計**: 3 個產品型號

---

## D5 Product Family

### Bandwidth Test (頻寬測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `P5430-U2-PCIE4-7.67TB` | `D5_Bandwith_test_cases.json` |
| `P5336-U2-PCIE4-30.72TB` | `D5_Bandwith_test_cases.json` |
| `P5336-U2-PCIE4-61.44TB` | `D5_Bandwith_test_cases.json` |
| `P5336-U2-PCIE4-122.88TB` | `D5_Bandwith_test_cases.json` |

**總計**: 4 個產品型號

### Consistency Test (一致性測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `D5-P5336-U2-61.44TB-Veriy SPPT` | `D5_Consistency_test_cases.json` |
| `D5-P5336-U2-61.44TB` | `D5_Consistency_test_cases.json` |
| `D5-P5336-U2-122.88TB` | `D5_Consistency_test_cases.json` |

**總計**: 3 個產品型號

### Latency Test (延遲測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `D5-P5336-U2-61.44TB-Veriy SPPT` | `D5_Latency_test_cases.json` |
| `D5-P5336-U2-61.44TB` | `D5_Latency_test_cases.json` |
| `D5-P5336-U2-122.88TB` | `D5_Latency_test_cases.json` |

**總計**: 3 個產品型號

### QoS Test (服務品質測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `PS5336-U2-PCIE4-61.44TB-Veriy SPPT` | `D5_QoS_test_cases.json` |
| `PS5336-U2-PCIE4-61.44TB` | `D5_QoS_test_cases.json` |
| `PS5336-U2-PCIE4-122.88TB` | `D5_QoS_test_cases.json` |

**總計**: 3 個產品型號

**D5 Family 總計**: 13 個產品型號（含重複，實際 4 個唯一型號）

---

## D7 Product Family

### Bandwidth Test (頻寬測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `P1010-U2-PCIE5-7.68TB-AMD-EPYC-Genoa` | `D7_Bandwith_test_cases.json` |
| `P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa` | `D7_Bandwith_test_cases.json` |
| `P1010-U2-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm` | `D7_Bandwith_test_cases.json` |
| `P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm` | `D7_Bandwith_test_cases.json` |
| `P1010-U2-PCIE5-7.68TB` | `D7_Bandwith_test_cases.json` |
| `P1010-E1S-PCIE5-7.68TB` | `D7_Bandwith_test_cases.json` |
| `P1010-E1S-PCIE5-3.84TB` | `D7_Bandwith_test_cases.json` |
| `P1010-E3S-PCIE5-7.68TB` | `D7_Bandwith_test_cases.json` |
| `P1010-U2-PCIE5-15.36TB` | `D7_Bandwith_test_cases.json` |
| `P5810-U2-PCIE4-3.2TB` | `D7_Bandwith_test_cases.json` |

**總計**: 10 個產品型號

### Consistency Test (一致性測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `PS1010-E3S-PCIE5-SE-7.68TB` | `D7_Consistency_test_cases.json` |

**總計**: 1 個產品型號

### Latency Test (延遲測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `PS1010-E3S-PCIE5-SE-7.68TB` | `D7_Latency_test_cases.json` |

**總計**: 1 個產品型號

### QoS Test (服務品質測試)

| 產品型號 | 測試案例檔案 |
|---------|------------|
| `PS1010-E3S-PCIE5-SE-7.68TB` | `D7_QoS_test_cases.json` |
| `D7-P1010-U2-7.68TB` | `D7_QoS_test_cases.json` |

**總計**: 2 個產品型號

**D7 Family 總計**: 14 個產品型號（含重複，實際約 11-12 個唯一型號）

---

## 統計摘要

### 依產品系列

| 產品系列 | Bandwidth | Consistency | Latency | QoS | 總計 |
|---------|:---------:|:-----------:|:-------:|:---:|:----:|
| **D3** | 3 | 0 | 0 | 0 | **3** |
| **D5** | 4 | 3 | 3 | 3 | **13** |
| **D7** | 10 | 1 | 1 | 2 | **14** |
| **總計** | **17** | **4** | **4** | **5** | **30** |

### 依測試類型

| 測試類型 | D3 | D5 | D7 | 總計 |
|---------|:--:|:--:|:--:|:----:|
| **Bandwidth** | 3 | 4 | 10 | **17** |
| **Consistency** | 0 | 3 | 1 | **4** |
| **Latency** | 0 | 3 | 1 | **4** |
| **QoS** | 0 | 3 | 2 | **5** |

---

## 產品型號詳細列表（依字母順序）

### D3 Family
1. S4520-2.5-SATA-480GB
2. S4520-M2-SATA-480GB
3. S4520-M2-SATA-480GB-1120-testing

### D5 Family
1. D5-P5336-U2-61.44TB
2. D5-P5336-U2-61.44TB-Veriy SPPT
3. D5-P5336-U2-122.88TB
4. P5336-U2-PCIE4-122.88TB
5. P5336-U2-PCIE4-30.72TB
6. P5336-U2-PCIE4-61.44TB
7. P5430-U2-PCIE4-7.67TB
8. PS5336-U2-PCIE4-61.44TB
9. PS5336-U2-PCIE4-61.44TB-Veriy SPPT
10. PS5336-U2-PCIE4-122.88TB

### D7 Family
1. D7-P1010-U2-7.68TB
2. P1010-E1S-PCIE5-3.84TB
3. P1010-E1S-PCIE5-7.68TB
4. P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa
5. P1010-E1S-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm
6. P1010-E3S-PCIE5-7.68TB
7. P1010-U2-PCIE5-15.36TB
8. P1010-U2-PCIE5-7.68TB
9. P1010-U2-PCIE5-7.68TB-AMD-EPYC-Genoa
10. P1010-U2-PCIE5-7.68TB-AMD-EPYC-Genoa-Solidigm
11. P5810-U2-PCIE4-3.2TB
12. PS1010-E3S-PCIE5-SE-7.68TB

---

## 備註

1. **產品型號命名規則**:
   - D3 Family: `S4520-{FormFactor}-{Interface}-{Capacity}`
   - D5 Family: `P5336/P5430-{FormFactor}-{Interface}-{Capacity}` 或 `D5-P5336-{FormFactor}-{Capacity}`
   - D7 Family: `P1010/P5810/PS1010-{FormFactor}-{Interface}-{Capacity}` 或 `D7-P1010-{FormFactor}-{Capacity}`

2. **重複型號說明**:
   - 某些產品型號在不同測試類型中出現（如 D5 的 P5336 系列）
   - 某些產品型號有變體（如 D7 的 P1010 系列有多種配置）

3. **測試覆蓋率**:
   - D3 Family: 僅支援 Bandwidth 測試
   - D5 Family: 支援所有 4 種測試類型
   - D7 Family: 支援所有 4 種測試類型，但 Consistency/Latency/QoS 的產品型號較少

---

**最後更新**: 2025-01-24

