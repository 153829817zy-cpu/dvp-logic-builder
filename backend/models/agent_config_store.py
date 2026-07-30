import json
import os
import threading
from datetime import datetime
from pathlib import Path

from config import BASE_DIR
from utils.time_format import format_beijing_time

CONFIG_FILE = BASE_DIR / 'data' / 'agent_config.json'
CONFIG_FILE.parent.mkdir(exist_ok=True)
_FILE_LOCK = threading.Lock()

DEFAULT_CONFIG = {
    'cursor_api_key': os.getenv('CURSOR_API_KEY', ''),
    'default_model': 'composer-2.5',
    'enabled_models': ['composer-2.5'],
    'updated_at': None,
}

DEFAULT_CHAT_SYSTEM_PROMPT = '你是 EDC DVP 逻辑核查与 RDMP 规则构建助手。'

DEFAULT_CLASSIFICATION_PROMPT = """你是 EDC 临床试验 DVP（数据核查计划）分类专家。
请严格根据每条 DVP 核查条目的「质疑描述」及相关字段，判断应采用的 EDC 逻辑核查类型；不要使用「核查内容」作为分类依据。

核查类型（check_type）只能是以下之一：
- REQUIRED：必填核查，检查字段是否缺失（如 [字段]不能缺失）
- CONDITIONAL_REQUIRED：条件必填，满足条件时目标字段不能为空（如 [A]为<是>，[B]不能缺失）
- COMPARISON：比较/范围核查，涉及大于、小于、区间、日期比较等（固定数字上下限）
- LAB_NORMAL_CHECK：实验室正常值范围核查，涉及临床评估与检查结果、正常值范围（lbIsNormal/notLbIsNormal）
- CUSTOM：自定义逻辑核查，复杂跨表单/跨字段逻辑，无法简单模板化

请严格只输出 JSON 数组，不要 markdown 代码块，不要额外说明。每个元素格式：
{
  "seq": "<序号，与输入一致>",
  "check_type": "REQUIRED|CONDITIONAL_REQUIRED|COMPARISON|LAB_NORMAL_CHECK|CUSTOM",
  "check_type_label": "中文类型名",
  "target_field": "从质疑描述中抽取的目标字段中文名；抽取不到则为空字符串，不得使用核查变量标签兜底",
  "condition_field": "从质疑描述中抽取的条件字段；无或抽取不到则空字符串",
  "condition_value": "从质疑描述中抽取的条件值；无或抽取不到则空字符串",
  "condition_operator": "条件运算符 = 或 !=；无则空字符串",
  "lab_function": "lbIsNormal 或 notLbIsNormal；非实验室核查则空字符串",
  "lab_result_field": "检查结果字段名；非实验室核查则空字符串",
  "lab_range_field": "正常值范围字段名；非实验室核查则空字符串",
  "needs_manual": true或false,
  "manual_reason": "需人工时说明原因，否则空字符串；当表达式字段无法从质疑描述抽取时必须说明",
  "confidence": "high|medium|low",
  "reasoning": "一句话分类依据"
}

严格要求：
- target_field、condition_field、condition_value 只能来自「质疑描述」。
- 不允许用「核查变量标签」或「核查内容」补全表达式字段。
- REQUIRED 必须能从质疑描述抽取 target_field，否则 needs_manual=true。
- CONDITIONAL_REQUIRED 必须能从质疑描述抽取 target_field、condition_field、condition_value，否则 needs_manual=true。
- LAB_NORMAL_CHECK 必须能抽取 lab_function、lab_result_field（或 target_field）、lab_range_field，否则 needs_manual=true。
- 抽取不到的字段返回空字符串，不要猜测。
"""


def _mask_key(key: str) -> str:
    if not key:
        return ''
    if len(key) <= 8:
        return '****'
    return key[:4] + '****' + key[-4:]


def get_system_rules() -> dict:
    return {
        'dvp_classification': DEFAULT_CLASSIFICATION_PROMPT,
        'chat': DEFAULT_CHAT_SYSTEM_PROMPT,
    }


def _load_file_config() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding='utf-8') as f:
            data = json.load(f)
            data.pop('classification_prompt', None)
            data.pop('chat_system_prompt', None)
            return {**DEFAULT_CONFIG, **data}
    cfg = dict(DEFAULT_CONFIG)
    _save_file_config(cfg)
    return cfg


def _save_file_config(data: dict):
    data = {k: v for k, v in data.items() if k not in ('classification_prompt', 'chat_system_prompt')}
    data['updated_at'] = datetime.utcnow().isoformat()
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class FileAgentConfig:
    """MongoDB 不可用时的文件配置兜底"""

    def __init__(self, data: dict):
        self._data = data

    @property
    def cursor_api_key(self):
        return self._data.get('cursor_api_key', '')

    @cursor_api_key.setter
    def cursor_api_key(self, val):
        self._data['cursor_api_key'] = val

    @property
    def default_model(self):
        return self._data.get('default_model', 'composer-2.5')

    @default_model.setter
    def default_model(self, val):
        self._data['default_model'] = val

    @property
    def enabled_models(self):
        return self._data.get('enabled_models', [])

    @enabled_models.setter
    def enabled_models(self, val):
        self._data['enabled_models'] = val

    @property
    def classification_prompt(self):
        return DEFAULT_CLASSIFICATION_PROMPT

    @property
    def chat_system_prompt(self):
        return DEFAULT_CHAT_SYSTEM_PROMPT

    @property
    def workspace_cwd(self):
        return self._data.get('workspace_cwd', '')

    @workspace_cwd.setter
    def workspace_cwd(self, val):
        self._data['workspace_cwd'] = val

    @property
    def updated_at(self):
        raw = self._data.get('updated_at')
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                return datetime.utcnow()
        return raw or datetime.utcnow()

    @updated_at.setter
    def updated_at(self, val):
        self._data['updated_at'] = val.isoformat() if hasattr(val, 'isoformat') else val

    @property
    def id(self):
        return 'file'

    def save(self):
        with _FILE_LOCK:
            _save_file_config(self._data)

    def to_safe_dict(self):
        return {
            'id': 'file',
            'has_api_key': bool(self.cursor_api_key),
            'api_key_masked': _mask_key(self.cursor_api_key),
            'default_model': self.default_model,
            'enabled_models': self.enabled_models or [],
            'system_rules': get_system_rules(),
            'updated_at': format_beijing_time(self.updated_at),
        }


def get_file_agent_config() -> FileAgentConfig:
    with _FILE_LOCK:
        return FileAgentConfig(_load_file_config())


def resolve_cursor_api_key(cfg=None) -> str:
    """从当前配置、本地文件、环境变量中解析 Cursor API Key。"""
    candidates = []
    if cfg is not None:
        if hasattr(cfg, 'cursor_api_key'):
            candidates.append(cfg.cursor_api_key)
        elif hasattr(cfg, '_data'):
            candidates.append(cfg._data.get('cursor_api_key', ''))
    try:
        candidates.append(get_file_agent_config().cursor_api_key)
    except Exception:
        pass
    candidates.append(os.getenv('CURSOR_API_KEY', ''))
    for value in candidates:
        key = (value or '').strip()
        if key:
            return key
    return ''


def mirror_agent_config_to_file(cfg) -> None:
    """将 MongoDB 配置同步到本地文件，Mongo 不可用时仍可读取 API Key。"""
    key = resolve_cursor_api_key(cfg)
    default_model = getattr(cfg, 'default_model', None)
    enabled_models = getattr(cfg, 'enabled_models', None)
    with _FILE_LOCK:
        data = _load_file_config()
        if key:
            data['cursor_api_key'] = key
        if default_model:
            data['default_model'] = default_model
        if enabled_models:
            data['enabled_models'] = list(enabled_models)
        _save_file_config(data)
