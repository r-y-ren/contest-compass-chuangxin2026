"""域解析单一真值纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 共享函数节。

〔新增·演进轮⑪ 2026-11-08（R151/R152）：sim 域识别域分离部署——backend→
域+域模型文件路径+跨域覆写校验由此承载；改造前四处运行期硬编码模型文件名
（infer_style_entry/view_cv_evaluation/launch_classifier_training/
build_report）收编于本函数单一真值（先例
spectral_template_match/build_joint_feature 同型上提；B84 实施勘正：
原盘点第五处 serve_console 系装配注释非硬编码——76c5676/functions 在案）。〕

落地口径（B84 实现转正）：

- 两形归一：索引条目类名形（SimBackend/B210Backend）与 SigMF global
  ``jam:backend`` 小写形（sim/b210）查表映射；None/未知串/非 str →
  'undetermined'（不抛——调用方以 note 承载）；
- 域模型文件路径：sim→``<models_dir>/style_classifier_sim.json``、
  b210→``<models_dir>/style_classifier.json``；undetermined→真机域缺省文件
  （生效域 b210）。models_dir 缺省走 shared resolve_models_dir（仓库根锚，
  cwd 无关）；注入目录不建不写（纯解析，落盘由调用方）；
- 跨域校验（target_path 可选，窄校验硬约束）：仅 target_path 解析后恰为
  **另一域**正典模型文件（按传入 models_dir 或缺省锚比对文件名+目录）→
  ValueError（消息含两域名与路径）；无关路径（tmp 测试产物/合法相对路径）
  一律放行。真机域文件名 style_classifier.json 与 B82 回归锁路径零动。
"""
from __future__ import annotations

from pathlib import Path

from src.shared.resolve_models_dir import resolve_models_dir

__all__ = ["resolve_domain_model"]

#: backend 两形归一映射：索引条目类名形（SimBackend/B210Backend）与 SigMF
#: global ``jam:backend`` 小写形（sim/b210）→ 域名（None/未知不在此表→undetermined）。
_BACKEND_TO_DOMAIN = {
    "SimBackend": "sim",
    "sim": "sim",
    "B210Backend": "b210",
    "b210": "b210",
}

#: 域→模型文件名（域文件名单一真值；undetermined 无独立文件——缺省真机域
#: 由调用方以 note 承载）。真机域文件名与 test_b82_heldout_regression 钉死
#: 路径零动（R152 口径）。
_DOMAIN_FILES = {
    "sim": "style_classifier_sim.json",
    "b210": "style_classifier.json",
}


def resolve_domain_model(backend, models_dir=None, target_path=None) -> tuple[str, Path]:
    """域解析：backend → (domain, 域模型文件路径)；可选跨域覆写校验。

    输入: backend（str|None——索引条目类名形或 jam:backend 小写形；None/未知→
        undetermined）/ models_dir（可选目录 str/os.PathLike/Path——测试隔离
        用；缺省 resolve_models_dir() 仓库根锚，cwd 无关）/ target_path（可选
        目标文件——仅跨域校验时传，train_classifier 防覆写消费）
    输出: (domain, model_path)——domain∈{'sim','b210','undetermined'}；
        undetermined 时 model_path=真机域缺省文件（note 语义由调用方承载）
    错误: target_path 与 backend 推出的域不一致→ValueError（消息含两域名与
        路径，不写文件）；backend 未知不抛（undetermined 如实）
    """
    # 两形归一：类名形/小写形查表；None/未知串/非 str 一律 undetermined（不抛）。
    domain = (
        _BACKEND_TO_DOMAIN.get(backend, "undetermined")
        if isinstance(backend, str)
        else "undetermined"
    )
    # 生效域（路径与校验用）：undetermined 缺省真机域 b210（与返回路径同口径）。
    effective = "b210" if domain == "undetermined" else domain
    base = Path(models_dir) if models_dir is not None else resolve_models_dir()
    model_path = base / _DOMAIN_FILES[effective]
    if target_path is not None:
        # 窄校验（硬约束）：仅 target_path 解析后恰为**另一域**正典模型文件
        # （按传入 models_dir 或缺省锚比对文件名+目录）才 ValueError；无关
        # 路径（tmp 测试产物/合法相对路径）一律放行——真机域文件名与 B82
        # 回归锁路径零动。
        other = "b210" if effective == "sim" else "sim"
        other_canonical = (base / _DOMAIN_FILES[other]).resolve()
        if Path(target_path).resolve() == other_canonical:
            raise ValueError(
                f"跨域覆写拒绝: target_path {Path(target_path).resolve()} 为 {other} 域"
                f"正典模型文件，与 backend {backend!r} 推出的域 {domain}"
                f"（生效缺省 {effective}）不一致——sim 域与 b210 域模型文件"
                f"不得互相覆写（未写任何文件）"
            )
    return domain, model_path
