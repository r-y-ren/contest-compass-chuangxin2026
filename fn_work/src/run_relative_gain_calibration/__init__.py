"""相对增益标定入口（R166）：自发自收逐档 → 档间差值 → relative_gain.json。

子模块名与包同名，不在包 __init__ 重导出（避免 `import ...run_relative_gain_calibration as m`
解析到函数而非模块）——请从 `src.run_relative_gain_calibration.run_relative_gain_calibration`
导入，或 `from src.run_relative_gain_calibration.run_relative_gain_calibration import
run_relative_gain_calibration`。
"""
