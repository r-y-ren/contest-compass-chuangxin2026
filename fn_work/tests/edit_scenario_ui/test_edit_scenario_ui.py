"""edit_scenario_ui 单测：纯静态区块资产的结构/接线/消毒断言（无浏览器——
e2e 路径在 test_scenario_editor_e2e.py，playwright 覆盖交互闭环）。

用例名统一 test_scenario_editor_ 前缀；`pytest -k scenario_editor` 可连带
发现 e2e 族（scenario_editor_e2e）。
"""
import pytest

from src.edit_scenario_ui.edit_scenario_ui import EDITOR_SECTION_ID, edit_scenario_ui

#: 七类样式白名单（与 validate_scenario_schema.SCENARIO_STYLE_WHITELIST 同口径）。
_SEVEN_STYLES = (
    "tone",
    "sweep",
    "chirp",
    "bandlimited_noise",
    "partial_band",
    "pulse",
    "composite",
)

#: 法定频段预设（MHz，与 check_band_whitelist.BAND_WHITELIST 同口径）。
_BAND_PRESETS = ("2400.0,2483.5", "5725.0,5829.0")

#: 正常卡（build_scenario_cards 产物形状）。
_GOOD_CARD = {
    "name": "tone_demo",
    "desc": "定频音演示",
    "style_tags": ["tone"],
    "risk": "low",
    "backend_hint": "sim",
}

#: 损坏占位卡（同产物形状的 error 分支）。
_BROKEN_CARD = {"name": "corrupt_one", "error": "UnicodeDecodeError: boom"}


def test_scenario_editor_returns_static_section_with_dual_modes():
    """① 产出为 str 且含区块根 id+表单/YAML 双面板与模式切换钮（hidden 初始单显）。"""
    block = edit_scenario_ui([])
    assert isinstance(block, str)
    assert f'id="{EDITOR_SECTION_ID}"' in block
    assert 'id="editor-panel-form"' in block
    assert 'id="editor-panel-yaml"' in block
    assert 'id="editor-panel-yaml" hidden' in block  # 初始表单模式，YAML 面板隐藏
    assert 'id="editor-btn-mode-form"' in block
    assert 'id="editor-btn-mode-yaml"' in block


def test_scenario_editor_form_fields_cover_schema_and_guard_domains():
    """② 表单控件覆盖 schema 必填/可选键与红线取值域：style 七类白名单、fs、
    可选数值键、bands 2.4G/5.8G 预设、安全声明必选项 shielded_box/dut_scope。"""
    block = edit_scenario_ui([])
    for field_id in (
        "editor-f-style",
        "editor-f-fs",
        "editor-f-freq",
        "editor-f-bw",
        "editor-f-power",
        "editor-f-duration",
        "editor-f-duty",
        "editor-f-repeats",
        "editor-f-backend",
        "editor-f-band",
        "editor-f-shield",
        "editor-f-dut",
    ):
        assert f'id="{field_id}"' in block
    for style in _SEVEN_STYLES:
        assert f'value="{style}"' in block
    for preset in _BAND_PRESETS:
        assert f'value="{preset}"' in block
    assert "shielded_box" in block and "dut_scope" in block


def test_scenario_editor_wires_crud_endpoints_with_native_fetch():
    """③ 三操作接线既有 CRUD 端点（POST/PUT/DELETE /api/scenarios）且用原生
    fetch——不引用 Vue（区块自足，不依赖页面 Vue 实例）。"""
    block = edit_scenario_ui([])
    assert "fetch('/api/scenarios'" in block  # POST 新建 + GET 卡片刷新
    assert "fetch('/api/scenarios/' + encodeURIComponent(target)" in block
    assert "method: 'POST'" in block
    assert "method: 'PUT'" in block
    assert "method: 'DELETE'" in block
    assert "Vue" not in block


def test_scenario_editor_error_list_renders_lines_from_400_body():
    """④ 错误清单逐条上屏基建在位：#editor-errors 容器+detail.error 按行切分
    （400 响应体 {'detail': {'field','error'}} 的多行清单逐行成 li）。"""
    block = edit_scenario_ui([])
    assert 'id="editor-errors"' in block
    assert "errorLinesFromBody" in block
    assert ".split('\\n')" in block  # JS 源中的 '\n' 字面（r 模板保真）


def test_scenario_editor_cards_embedded_with_script_escape_and_options():
    """⑤ cards 内嵌 window.__EDITOR_CARDS__（'</' 转义防提前闭 script）且
    正常卡/损坏卡都进目标下拉 option。"""
    block = edit_scenario_ui([_GOOD_CARD, _BROKEN_CARD])
    assert "window.__EDITOR_CARDS__" in block
    assert '"tone_demo"' in block and '"corrupt_one"' in block
    assert '<option value="tone_demo">tone_demo</option>' in block
    assert '<option value="corrupt_one">corrupt_one</option>' in block
    hostile = [{"name": "x</script>y", "desc": "", "style_tags": [], "risk": "low",
                "backend_hint": "sim"}]
    hostile_block = edit_scenario_ui(hostile)
    assert 'name": "x<\\/script>y"' in hostile_block  # JSON 内嵌已转义
    assert "x</script>y" not in hostile_block.split("window.__EDITOR_CARDS__", 1)[1]


def test_scenario_editor_cards_not_list_valueerror():
    """⑥ cards 非 list→ValueError 指错（空 list 合法——空态区块照常产出）。"""
    with pytest.raises(ValueError, match="cards"):
        edit_scenario_ui({"name": "not-a-list"})
    empty = edit_scenario_ui([])
    assert 'id="scenario-editor"' in empty
    target_select = empty.split('id="editor-target"', 1)[1].split("</select>", 1)[0]
    assert target_select.count("<option ") == 1  # 仅「— 新建 —」占位项，无场景选项


def test_scenario_editor_card_refresh_after_success():
    """⑦ 成功后刷新场景卡片：#editor-cards 视图+GET /api/scenarios 刷新路径在位。"""
    block = edit_scenario_ui([])
    assert 'id="editor-cards"' in block
    assert "refreshCards" in block
    assert "fetch('/api/scenarios')" in block


def test_scenario_editor_dispatches_scenarios_updated_on_success():
    """R110：保存/删除成功路径各派发一次 scenarios-updated（同一 window 的
    CustomEvent）；派发助手定义在位且失败分支不调用。"""
    block = edit_scenario_ui([])
    notify = block.split("function notifyScenariosUpdated", 1)[1].split(
        "function refreshCards", 1
    )[0]
    assert "window.dispatchEvent(new CustomEvent('scenarios-updated'" in notify
    assert "try {" in notify and "catch (e)" in notify  # 派发异常不反杀编辑器
    # save 成功分支（showErrors([]) 之后）与 delete 成功分支各一次
    save_fn = block.split("function save(content, target)", 1)[1].split(
        "function requireNewName", 1
    )[0]
    assert save_fn.count("notifyScenariosUpdated(") == 1
    assert "return refreshCards()" in save_fn
    delete_fn = block.split("function deleteTarget()", 1)[1].split(
        "$('editor-btn-form-save')", 1
    )[0]
    assert delete_fn.count("notifyScenariosUpdated(") == 1
    # 失败分支（!resp.ok）不派发
    failure_segment = save_fn.split("if (!resp.ok)", 1)[1].split(
        "notifyScenariosUpdated(", 1
    )[0]
    assert "showErrors" in failure_segment and "return false" in failure_segment


def test_scenario_editor_form_mode_multi_band_guard_wired():
    """⑧ B24 N2 多频段丢带防护：表单仅表达单一频段——countBands 检测 YAML
    文本频段条目数，>1 时（切表单即警示+）表单保存被阻止（saveFromForm 先于
    save() 检查），警示文案原文在位；表单面板附单频段提示。"""
    block = edit_scenario_ui([])
    assert "countBands" in block  # 频段计数助手在位
    assert "warnMultiBandInForm" in block  # 切表单时的实时警示
    # saveFromForm 内守门：countBands 检查先于 save(formToYaml(), target) 调用
    form_save = block.split("function saveFromForm", 1)[1].split("function ", 1)[0]
    assert "countBands" in form_save and "return;" in form_save
    assert "save(formToYaml(), target)" in form_save
    guard_pos = form_save.index("countBands")
    save_pos = form_save.index("save(formToYaml(), target)")
    assert guard_pos < save_pos  # 守门先于提交
    assert (
        "该场景含多频段，表单模式保存将只保留所选频段——请用 YAML 模式" in block
    )  # 警示文案原文（B24 N2 规约口径）
    assert "表单模式仅能表达单一频段" in block  # 表单面板静态提示


def test_scenario_editor_stale_errors_cleared_on_mode_switch_and_yaml_input():
    """⑨ B24 观察②（B31 随批顺修）：#editor-errors 陈旧警示清空——模式切换
    setMode 先 showErrors([]) 再按需重发多带警示；YAML textarea input 事件
    （重贴/编辑）即清空（警示不跨输入存活，保存时按需重现）。"""
    block = edit_scenario_ui([])
    # setMode 内清空先于多带警示重发
    setmode = block.split("function setMode", 1)[1].split("function ", 1)[0]
    assert "showErrors([]);" in setmode
    assert setmode.index("showErrors([]);") < setmode.index("warnMultiBandInForm()")
    # YAML 重贴/编辑清空：input 监听挂 #editor-yaml 且回调清错误清单
    yaml_input = "$('editor-yaml').addEventListener('input',"
    assert yaml_input in block
    handler = block.split(yaml_input, 1)[1].split(";", 1)[0]
    assert "showErrors([])" in handler


def test_scenario_editor_loads_raw_text_on_target_change():
    """⑩ R103：目标 change → GET /api/scenarios/{name} 原文→textarea+切 YAML
    （_load_scenario_into_editor 叶子在位；loadedTarget 记录；失败清载入态）。"""
    block = edit_scenario_ui([])
    assert "function _load_scenario_into_editor(name)" in block
    loader = block.split("function _load_scenario_into_editor", 1)[1].split(
        "targetSel.addEventListener", 1
    )[0]
    assert "fetch('/api/scenarios/' + encodeURIComponent(name))" in loader
    assert "$('editor-yaml').value = body.content" in loader
    assert "loadedTarget = name" in loader
    assert "setMode('yaml')" in loader
    assert "loadedTarget = ''" in loader  # 失败路径清载入态
    change_handler = block.split(
        "targetSel.addEventListener('change', function () {", 1
    )[1].split("});", 1)[0]
    assert "_load_scenario_into_editor(next)" in change_handler


def test_scenario_editor_form_save_blocked_when_target_not_loaded():
    """⑪ R103 前端第一道防线：已选目标且 loadedTarget 不符→表单保存先于
    countBands/save 阻止并上屏提示；新建（无目标）不受影响。"""
    block = edit_scenario_ui([])
    form_save = block.split("function saveFromForm", 1)[1].split("function ", 1)[0]
    # 门禁 I1：表单模式只用于新建——已选目标一律拒绝（无论原文是否载入）。
    target_guard = form_save.index("if (target) {")
    assert target_guard < form_save.index("countBands")
    assert target_guard < form_save.index("save(formToYaml(), target)")
    assert "表单模式仅用于新建" in form_save
    assert "表单模式已阻止保存（表单仅用于新建）" in form_save
    assert "表单模式仅能表达单一频段" in block  # 既有表单提示保留
