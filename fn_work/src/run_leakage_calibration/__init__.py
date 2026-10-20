"""自漏标定入口（R100）：两相位 TX 关/开 → 逐频点 coupling_db → leakage.json。

子模块名与包同名，不在包 __init__ 重导出（避免 `import ...run_leakage_calibration as m`
解析到函数而非模块）——请从 `src.run_leakage_calibration.run_leakage_calibration`
导入，或 `from src.run_leakage_calibration.run_leakage_calibration import
run_leakage_calibration`。
"""
