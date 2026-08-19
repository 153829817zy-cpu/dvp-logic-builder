"""EDC DVP 自动构建逻辑规则 - 知识库"""

KNOWLEDGE_BASE = {
    "title": "EDC 项目 DVP 自动构建逻辑规则 - 学习总结",
    "overview": (
        "DVP（Data Validation Plan，数据核查计划）Excel 文件描述了临床试验 eCRF 数据的核查需求。"
        "本工具读取 DVP 表格，通过 Cursor SDK 调用 AI 智能体自动识别核查类型，"
        "并生成 EDC 2.0 逻辑核查规则草案，供 DBD 人员在【项目配置 - CRF 构建 - 逻辑规则】中参考或导入。"
    ),
    "classification_engine": {
        "name": "Cursor SDK",
        "doc": "https://cursor.com/cn/docs/sdk/python",
        "description": "核查类型不再使用正则/规则引擎，由超级管理员配置的 Cursor Agent 根据分类 Prompt 进行 AI 识别。",
    },
    "dvp_columns": [
        {"name": "序号", "desc": "核查条目序号"},
        {"name": "核查ID", "desc": "核查唯一标识，可为空"},
        {"name": "适用访视", "desc": "规则适用的访视/事件，如「默认计划内事件」"},
        {"name": "数据库名称（表单名）", "desc": "eCRF 表单名称"},
        {"name": "核查变量标签", "desc": "目标字段的中文标签"},
        {"name": "核查内容", "desc": "DVP 原始核查说明，当前不作为规则生成核心依据"},
        {"name": "质疑描述", "desc": "触发核查失败时的质疑文案，是规则生成的核心输入"},
        {"name": "核查方式", "desc": "通常为「系统核查」，对应 EDC 逻辑核查规则"},
    ],
    "check_types": [
        {
            "type": "REQUIRED",
            "label": "必填核查",
            "description": "检查字段是否缺失，无需额外条件表达式",
            "pattern": "[字段名]不能缺失",
            "example_dvp": "[知情同意书签署日期]不能缺失。",
            "edc_syntax": "对于「目标对象」，期望{isNA(目标对象)}，则触发质疑",
            "readable_rule": "对于[目标字段]，期望不为缺失，则触发质疑",
            "generation_logic": (
                "由 Cursor SDK Agent 根据「质疑描述」语义识别；"
                "可在「超级管理」中配置分类 Prompt 与模型。"
            ),
        },
        {
            "type": "CONDITIONAL_REQUIRED",
            "label": "条件必填核查",
            "description": "当某条件字段满足特定取值时，目标字段不能为空",
            "pattern": "[条件字段]为<值>，[目标字段]不能缺失",
            "example_dvp": "[是否再次签署知情同意书]为<是>，[版本号]不能缺失",
            "edc_syntax": "对于「目标对象」，当{<条件字段> = '值'}，期望{isNA(目标对象)}，则触发质疑",
            "readable_rule": "对于[目标字段]，当[条件字段]等于「是」，期望不为缺失，则触发质疑",
            "generation_logic": (
                "由配置的大模型（LLM）识别条件字段、条件值与目标字段；"
                "生成条件表达式与 isNA 结果表达式。"
            ),
        },
        {
            "type": "COMPARISON",
            "label": "比较/范围核查",
            "description": "字段值与其他字段或常量进行比较（扩展类型，需手写逻辑语句）",
            "pattern": "[字段]应[大于/小于/等于][值或字段]",
            "example_dvp": "[年龄]应大于等于18且小于等于65",
            "edc_syntax": "对于<目标对象>，期望 inrange(字段, 下限, 上限, 1)，则触发质疑",
            "readable_rule": "需根据质疑描述手工编写或完善比较表达式",
            "generation_logic": "当前版本标记为需人工完善，输出质疑描述供 DBD 参考。",
        },
        {
            "type": "LAB",
            "label": "实验室核查",
            "description": "涉及实验室检查结果与正常值范围的临床判定，使用 lbIsNormal / notLbIsNormal 等函数",
            "pattern": "[检查结果]填写在/不在[正常值范围]内，[临床意义]填写不为<值>",
            "example_dvp": "[检查结果]填写在[正常值范围]内，[临床意义]填写不为<正常>，请核对。",
            "edc_syntax": "对于「检查结果」，当且仅当{临床评估 != '正常'}，期望{lbIsNormal(检查结果, 正常值范围)}，则触发质疑",
            "readable_rule": "当检查结果在正常值范围内但临床评估被判定异常时触发质疑（或反之）",
            "generation_logic": (
                "根据质疑描述自动判断使用 lbIsNormal 还是 notLbIsNormal；"
                "条件字段为临床评估，关系为 !=（不为期望值）；"
                "触发模式为当且仅当（iff=true）。"
            ),
        },
        {
            "type": "CUSTOM",
            "label": "自定义逻辑核查",
            "description": "无法自动识别的复杂逻辑，需 DBD 手工编写规则语句",
            "pattern": "其他复杂表达式",
            "example_dvp": "跨表单日期比较、函数调用等",
            "edc_syntax": "对于<目标对象>，期望<自定义表达式>（可选）当<条件>，则/否则触发质疑",
            "readable_rule": "参考 EDC 操作手册中的函数库（dateApart、timeDiff、include 等）手工编写",
            "generation_logic": "保留原始 DVP 描述，提示用户使用逻辑规则编辑器完善。",
        },
    ],
    "edc_rule_syntax": {
        "logic_check_template": "对于「目标对象」（当{<条件表达式>}）期望{<结果表达式>}，则触发质疑",
        "rule_types": ["逻辑核查", "衍生计算", "动态激活", "表内激活"],
        "key_functions": [
            {"name": "notna(x)", "desc": "判断 x 不为缺失值"},
            {"name": "isna(x)", "desc": "判断 x 为缺失值"},
            {"name": "include(x, [v1,v2])", "desc": "判断 x 在可选值集合内"},
            {"name": "inrange(x, lb, ub, 1)", "desc": "判断 x 在区间内"},
            {"name": "dateApart(x, y)", "desc": "计算两个日期的差值"},
            {"name": "timeDiff(u, x, y)", "desc": "计算两个日期时间的间隔"},
        ],
        "operators": ["+", "-", "*", "/", "=", "!=", "<", ">", "<=", ">=", "And", "Or", "Not"],
        "object_path": "项目-版本-事件组-事件[记录]-表单[记录]-字段组[记录]-字段",
        "path_symbols": {
            "[*s]": "同访视及表单下多路径对象的向量计算",
            "[*]": "同层级全部记录",
            "[$]": "相对于目标对象的路径定位",
        },
    },
    "workflow": [
        "1. 准备符合模板的 DVP Excel 文件（参考 DVP文件.xlsx）",
        "2. 在本工具上传 Excel，系统自动解析并分类核查条目",
        "3. 预览生成的逻辑规则草案（含可读语句与 EDC 表达式建议）",
        "4. 在 RDMP/EDC 【CRF 构建 - 逻辑规则】中创建规则，配置目标对象路径",
        "5. 语法校验通过后保存，部署至 UAT 测试，再部署至 PROD",
    ],
    "notes": [
        "DVP 中的字段标签需与 eCRF 字段中文名一致，便于对象选择器匹配",
        "自动生成的规则 OID 建议使用 DVP 核查ID 或 序号前缀（如 DVP_001）",
        "条件必填规则中「为<是>」会解析为等于比较，编码值需在 EDC 数据字典中确认",
        "复杂跨表单逻辑仍需人工完善表达式；实验室函数（lbIsNormal / notLbIsNormal）已支持自动生成",
        "规则部署前需先完成 eCRF 部署",
    ],
    "test_project": "测试项目-模板",
    "template_file": "DVP文件.xlsx",
}
