# 统计方法（STATISTICS）

| 方法 | 实现 | 前置/说明 |
|---|---|---|
| 描述统计 | pandas/numpy 自实现 | n、均值、SD、中位数、IQR、频数/占比 |
| Cronbach Alpha | pingouin.cronbach_alpha | 返回 alpha+95%CI；反向题先反向计分 |
| McDonald Omega | 自实现：标准化一因子载荷 ω=(Σλ)²/[(Σλ)²+Σ(1−λ²)] | pingouin 无 Omega |
| CITC | 自实现（题项与余项总分相关） | 报告逐题值，不据此删题改数据 |
| KMO / Bartlett | factor_analyzer.calculate_kmo / calculate_bartlett_sphericity | KMO>0.60、Bartlett p<0.05 为常规判读注释 |
| 相关矩阵 | Pearson/Spearman（scipy） | 附 p 值与样本量 |
| EFA | factor_analyzer.FactorAnalyzer | 提取/旋转/因子数可配；载荷、共同度、方差解释 |

异常处理：零方差题项、常数列、样本量过小、矩阵奇异、缺失过多时明确警告/报错并说明处理策略（默认 listwise 并明示），不静默产出。阈值仅作报告注释，禁止为达标筛选/篡改样本。统计须用已知数据集对拍参考值后才标已验证（当前 UNVERIFIED）。
