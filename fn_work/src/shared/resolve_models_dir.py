"""全局模型目录解析（R107）——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

落地口径（R107）：

- 仓库根锚定：``Path(__file__)`` 上溯（src/shared → src → fn_work → 仓库根）
  拼 ``fn_work/models``——**cwd 无关**（任何工作目录实跑同值，训练/列表/评测/
  报告/推理五消费点共用唯一落点）；
- ``repo_root`` 覆盖参数：显式给仓库根（str/os.PathLike/Path）则以其为锚
  ——测试隔离用（tmp 根，不污染真 fn_work/models）；缺省 None 走文件位置锚；
- 目录不存在时创建（``mkdir(parents=True, exist_ok=True)``）——首次训练/
  列表前目录自动在位；创建失败（权限/路径被文件占用等）→ OSError 原样透传
  （不吞不改写——调用方如实报错）。
"""
from __future__ import annotations

from pathlib import Path

__all__ = ["resolve_models_dir"]

#: 缺省仓库根（本文件位置上溯：shared → src → fn_work → 仓库根；resolve 绝对化）。
_DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[3]

#: 全局模型目录在仓库内的相对位置（repo_root 锚下）。
_MODELS_RELPATH = ("fn_work", "models")


def resolve_models_dir(repo_root=None) -> Path:
    """解析全局模型目录 fn_work/models（仓库根锚定，cwd 无关）。

    输入: repo_root（可选仓库根 str/os.PathLike/Path——测试覆盖用；缺省按
        本文件位置上溯到仓库根）/ 输出: 绝对路径 Path（缺省锚恒绝对；显式
        给根则按其所指拼接 fn_work/models）/ 错误: 目录不可创建→OSError 透传
        （如根路径被普通文件占用→NotADirectoryError、权限不足→PermissionError）。
    """
    root = Path(repo_root) if repo_root is not None else _DEFAULT_REPO_ROOT
    models_dir = Path(root, *_MODELS_RELPATH)
    models_dir.mkdir(parents=True, exist_ok=True)  # 不存在则建（失败 OSError 透传）
    return models_dir
