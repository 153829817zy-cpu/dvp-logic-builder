"""基于 06 逻辑规则库构建全量规则画像索引。"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from config import BASE_DIR


SOURCE_FILE = BASE_DIR.parent / 'Reference and Test Materials' / '07 逻辑规则库.json'
DATABASE_FILE = BASE_DIR / 'data' / 'rule_profile.sqlite'
PROJECT_NAMES_FILE = BASE_DIR / 'data' / 'rule_profile_project_names.json'
PROJECTS_INDEX_FILE = BASE_DIR / 'data' / 'projects_index.json'
PROJECT_INFO_FILE = BASE_DIR.parent / 'Reference and Test Materials' / '08 项目信息.json'

_INSERT_RE = re.compile(
    r"^INSERT INTO .*? VALUES \("
    r"(?P<id>\d+), '(?P<oid>(?:\\.|''|[^'])*)', '(?P<name>(?:\\.|''|[^'])*)', "
    r"(?P<scene>-?\d+), (?P<status>-?\d+), (?P<project_id>\d+), "
    r"(?P<version_id>\d+), (?P<snapshot_id>\d+), (?P<trace_key>\d+), "
    r"(?P<is_oid_up>-?\d+), '(?P<created_time>[^']*)', '(?P<updated_time>[^']*)'\);$"
)

SCENE_LABELS = {0: '逻辑核查', 1: '衍生计算', 2: '表内激活', 3: '动态激活'}
CATEGORY_LABELS = {
    'REQUIRED': '无条件必填核查',
    'CONDITIONAL_REQUIRED': '条件必填核查',
    'DATE_TIME': '日期/时间核查',
    'RANGE': '数值与范围核查',
    'CONSISTENCY': '一致性/互斥核查',
    'LAB': '实验室核查',
    'OTHER_LOGIC': '其他逻辑核查',
    'DERIVATION': '衍生计算',
    'IN_FORM_ACTIVATION': '表内激活',
    'DYNAMIC_ACTIVATION': '动态激活',
}
SIGNAL_LABELS = {
    'MISSING': '直接缺失信号',
    'CONDITIONAL_MISSING': '条件缺失信号',
    'DATE_TIME': '日期时间信号',
    'NUMERIC_RANGE': '数值范围信号',
    'LAB_NORMALITY': '实验室正常性信号',
    'CONSISTENCY': '一致性信号',
    'MUTUAL_EXCLUSION': '互斥信号',
    'PROTOCOL_DEVIATION': '方案偏离信号',
    'ELIGIBILITY': '入排标准信号',
    'DUPLICATE': '重复性信号',
    'DERIVATION': '衍生计算信号',
    'ACTIVATION': '激活信号',
    'OTHER': '其他信号',
}
MISSING_TYPE_LABELS = {
    'STANDARD_FORM': '普通表单缺失',
    'VISIT_SPECIFIC_FORM': '指定访视表单缺失',
    'REPEAT_FORM_INFERRED': '可重复表单缺失（语义推断）',
    'CROSS_VISIT_SAME_FORM_INFERRED': '不同访视的相同表单缺失（语义推断）',
    'NOT_MISSING': '非缺失规则',
}
SCOPE_LABELS = {
    'STANDARD': '表单内',
    'VISIT_SPECIFIC': '单访视',
    'CROSS_VISIT': '跨访视',
    'REPEAT_RECORD_INFERRED': '重复记录（语义推断）',
}
COMPLEXITY_LABELS = {
    'SIMPLE': '简单',
    'MEDIUM': '中等',
    'COMPLEX': '复杂',
    'VERY_COMPLEX': '高复杂',
}


def _unescape_sql(value: str) -> str:
    return value.replace("''", "'").replace("\\'", "'").replace('\\\\', '\\')


def parse_rule_line(line: str) -> Optional[dict]:
    match = _INSERT_RE.match(line.rstrip('\r\n'))
    if not match:
        return None
    row = match.groupdict()
    for key in ('id', 'scene', 'status', 'project_id', 'version_id', 'snapshot_id', 'trace_key', 'is_oid_up'):
        row[key] = int(row[key])
    row['oid'] = _unescape_sql(row['oid'])
    row['name'] = _unescape_sql(row['name'])
    return row


def parse_rule_json(row: dict) -> Optional[dict]:
    """读取 07 逻辑规则库 JSON 的原始记录。"""
    required = ('id', 'oid', 'name', 'scene', 'status', 'project_id', 'version_id', 'snapshot_id', 'trace_key', 'is_oid_up')
    if not isinstance(row, dict) or any(key not in row for key in required):
        return None
    try:
        return {
            'id': int(row['id']), 'oid': str(row['oid']), 'name': str(row['name']),
            'scene': int(row['scene']), 'status': int(row['status']), 'project_id': int(row['project_id']),
            'version_id': int(row['version_id']), 'snapshot_id': int(row['snapshot_id']),
            'trace_key': int(row['trace_key']), 'is_oid_up': int(row['is_oid_up']),
            'created_time': str(row.get('created_time') or ''), 'updated_time': str(row.get('updated_time') or ''),
        }
    except (TypeError, ValueError):
        return None


def iter_rule_rows(source_file: Path):
    """流式读取 SQL 或 JSON 规则库，避免将 5GB 级规则库一次性载入内存。"""
    if source_file.suffix.lower() != '.json':
        with source_file.open('r', encoding='utf-8', errors='replace') as handle:
            for line in handle:
                yield parse_rule_line(line)
        return

    decoder = json.JSONDecoder()
    buffer = ''
    started = False
    with source_file.open('r', encoding='utf-8', errors='replace') as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            eof = not chunk
            buffer += chunk
            while True:
                buffer = buffer.lstrip()
                if not started:
                    if not buffer:
                        break
                    if buffer[0] != '[':
                        raise ValueError('07 逻辑规则库 JSON 顶层必须为数组')
                    started = True
                    buffer = buffer[1:]
                    continue
                if not buffer:
                    break
                if buffer[0] == ',':
                    buffer = buffer[1:]
                    continue
                if buffer[0] == ']':
                    return
                try:
                    raw_row, end = decoder.raw_decode(buffer)
                except json.JSONDecodeError:
                    if eof:
                        raise ValueError('07 逻辑规则库 JSON 格式不完整')
                    break
                buffer = buffer[end:]
                yield parse_rule_json(raw_row)
            if eof:
                return


def classify_rule(name: str, scene: int) -> str:
    if scene == 1:
        return 'DERIVATION'
    if scene == 2:
        return 'IN_FORM_ACTIVATION'
    if scene == 3:
        return 'DYNAMIC_ACTIVATION'
    missing = any(word in name for word in ('缺失', '未填写', '未填', '为空', '空值'))
    conditional = any(word in name for word in ('填写为', '选择', '勾选', '不为空', '等于', '为<'))
    if missing and conditional:
        return 'CONDITIONAL_REQUIRED'
    if missing:
        return 'REQUIRED'
    if any(word in name for word in ('实验室', '正常值', '参考范围', '临床意义', '检查结果')):
        return 'LAB'
    if any(word in name for word in ('日期', '时间', '年龄')) and any(
        word in name for word in ('早于', '晚于', '不等于', '间隔', '相差', '先于', '后于', '大于', '小于')
    ):
        return 'DATE_TIME'
    if (
        any(word in name for word in ('大于', '小于', '超过', '低于', '高于', '超出范围', '不在正常范围', '≥', '≤'))
        or re.search(r'(?:>|<)\s*-?\d', name)
        or re.search(r'\d+(?:\.\d+)?[^，。；]*范围', name)
    ):
        return 'RANGE'
    if any(word in name for word in ('不一致', '未填写为', '同时', '互斥', '应为', '不符合', '请核对', '请核查')):
        return 'CONSISTENCY'
    return 'OTHER_LOGIC'


def normalize_template(name: str) -> str:
    value = re.sub(r'\[[^\]]+\]', '[字段]', name)
    value = re.sub(r'<[^>]+>', '<值>', value)
    value = re.sub(r"(?<![A-Za-z])'[^']*'", '<值>', value)
    value = re.sub(r'\b[VD]\d+\b', '<访视>', value, flags=re.IGNORECASE)
    value = re.sub(r'\b\d+[WDM]\b', '<访视周期>', value, flags=re.IGNORECASE)
    value = re.sub(r'\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b', '<日期>', value)
    value = re.sub(r'(?<![A-Za-z])\d+(?:\.\d+)?(?:%|mg|g|kg|ml|mL|mmol/L|次|天|小时|分钟)?', '<数值>', value)
    return re.sub(r'\s+', ' ', value).strip()


def analyze_rule(name: str, scene: int) -> dict:
    """从可读规则中提取信号、结构范围、缺失子类型和复杂度。"""
    field_count = len(re.findall(r'\[[^\]]+\]', name))
    visit_tokens = set(re.findall(
        r'\b[VD]\d+\b|筛选期|基线|随机入组|用药后\d+天|术后\d+天|访视\d+|第\d+天|长期随访[（(]?\d+[WMD]',
        name,
        flags=re.IGNORECASE,
    ))
    repeat_inferred = bool(re.search(r'第\d+(?:次|条)|重复(?:记录|表单|行)|同一条|每条记录|记录序号', name))
    cross_visit = len(visit_tokens) >= 2
    missing = any(word in name for word in ('缺失', '未填写', '未填', '为空', '空值', 'Missing'))
    conditional = any(word in name for word in ('填写为', '选择', '勾选', '不为空', '等于', '为<', 'Fill in as'))

    if repeat_inferred:
        scope_type = 'REPEAT_RECORD_INFERRED'
    elif cross_visit:
        scope_type = 'CROSS_VISIT'
    elif visit_tokens:
        scope_type = 'VISIT_SPECIFIC'
    else:
        scope_type = 'STANDARD'

    if not missing:
        missing_type = 'NOT_MISSING'
    elif repeat_inferred:
        missing_type = 'REPEAT_FORM_INFERRED'
    elif cross_visit:
        missing_type = 'CROSS_VISIT_SAME_FORM_INFERRED'
    elif visit_tokens:
        missing_type = 'VISIT_SPECIFIC_FORM'
    else:
        missing_type = 'STANDARD_FORM'

    if scene == 1:
        signal_type = 'DERIVATION'
    elif scene in (2, 3):
        signal_type = 'ACTIVATION'
    elif '方案偏离' in name:
        signal_type = 'PROTOCOL_DEVIATION'
    elif any(word in name for word in ('入选标准', '纳入标准', '排除标准', '入排标准')):
        signal_type = 'ELIGIBILITY'
    elif any(word in name for word in ('同时勾选', '互斥', '不能同时')):
        signal_type = 'MUTUAL_EXCLUSION'
    elif any(word in name for word in ('重复录入', '重复记录', '存在重复', '不能重复')):
        signal_type = 'DUPLICATE'
    elif missing and conditional:
        signal_type = 'CONDITIONAL_MISSING'
    elif missing:
        signal_type = 'MISSING'
    elif any(word in name for word in ('实验室', '正常值', '参考范围', '临床意义')):
        signal_type = 'LAB_NORMALITY'
    elif any(word in name for word in ('日期', '时间', '年龄')) and any(
        word in name for word in ('早于', '晚于', '不等于', '间隔', '相差', '先于', '后于')
    ):
        signal_type = 'DATE_TIME'
    elif any(word in name for word in ('大于', '小于', '超过', '低于', '高于', '范围', '≥', '≤')):
        signal_type = 'NUMERIC_RANGE'
    elif any(word in name for word in ('不一致', '未填写为', '应为', '不符合', '不等于')):
        signal_type = 'CONSISTENCY'
    else:
        signal_type = 'OTHER'

    operator_count = len(re.findall(r'填写为|不等于|等于|早于|晚于|大于|小于|≥|≤|>|<|且|或|同时|并且', name))
    score = 1.0 + min(field_count, 6) * 0.55 + min(operator_count, 5) * 0.45
    score += 1.3 if conditional else 0
    score += 1.8 if cross_visit else 0
    score += 1.5 if repeat_inferred else 0
    score += 0.8 if len(name) >= 80 else 0
    score += 0.8 if scene in (1, 2, 3) else 0
    if score < 3:
        complexity_level = 'SIMPLE'
    elif score < 5:
        complexity_level = 'MEDIUM'
    elif score < 7:
        complexity_level = 'COMPLEX'
    else:
        complexity_level = 'VERY_COMPLEX'

    return {
        'signal_type': signal_type,
        'signal_label': SIGNAL_LABELS[signal_type],
        'missing_type': missing_type,
        'missing_type_label': MISSING_TYPE_LABELS[missing_type],
        'scope_type': scope_type,
        'scope_label': SCOPE_LABELS[scope_type],
        'complexity_level': complexity_level,
        'complexity_label': COMPLEXITY_LABELS[complexity_level],
        'complexity_score': round(score, 2),
        'field_count': field_count,
        'operator_count': operator_count,
    }


def select_latest_version_snapshots(source_file: Path) -> tuple[dict[int, tuple[int, int]], int, int]:
    """临时口径：每项目最大 version_id 下的最大 snapshot_id。"""
    selections: dict[int, tuple[int, int]] = {}
    source_rows = 0
    skipped_rows = 0
    for row in iter_rule_rows(source_file):
        if row is None:
            skipped_rows += 1
            continue
        source_rows += 1
        candidate = (row['version_id'], row['snapshot_id'])
        if candidate > selections.get(row['project_id'], (0, 0)):
            selections[row['project_id']] = candidate
    return selections, source_rows, skipped_rows


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE project_selections (
            project_id INTEGER PRIMARY KEY,
            version_id TEXT NOT NULL,
            snapshot_id TEXT NOT NULL,
            rule_count INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE rules (
            id INTEGER NOT NULL,
            oid TEXT NOT NULL,
            name TEXT NOT NULL,
            scene INTEGER NOT NULL,
            scene_label TEXT NOT NULL,
            status INTEGER NOT NULL,
            project_id INTEGER NOT NULL,
            version_id TEXT NOT NULL,
            snapshot_id TEXT NOT NULL,
            trace_key TEXT NOT NULL,
            is_oid_up INTEGER NOT NULL,
            created_time TEXT,
            updated_time TEXT,
            category TEXT NOT NULL,
            category_label TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            signal_label TEXT NOT NULL,
            missing_type TEXT NOT NULL,
            missing_type_label TEXT NOT NULL,
            scope_type TEXT NOT NULL,
            scope_label TEXT NOT NULL,
            complexity_level TEXT NOT NULL,
            complexity_label TEXT NOT NULL,
            complexity_score REAL NOT NULL,
            field_count INTEGER NOT NULL,
            operator_count INTEGER NOT NULL,
            template TEXT NOT NULL
        );
        CREATE INDEX idx_rules_category ON rules(category);
        CREATE INDEX idx_rules_signal ON rules(signal_type);
        CREATE INDEX idx_rules_missing ON rules(missing_type);
        CREATE INDEX idx_rules_complexity ON rules(complexity_level);
        CREATE INDEX idx_rules_scene ON rules(scene);
        CREATE INDEX idx_rules_project ON rules(project_id);
        CREATE INDEX idx_rules_oid ON rules(oid);
        """
    )


def build_rule_profile_database(
    source_file: Path = SOURCE_FILE,
    database_file: Path = DATABASE_FILE,
) -> dict:
    selections, source_rows, skipped_rows = select_latest_version_snapshots(source_file)
    temporary_file = database_file.with_suffix('.sqlite.tmp')
    temporary_file.unlink(missing_ok=True)
    database_file.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(temporary_file)
    _create_schema(connection)
    selected_counts: Counter = Counter()
    batch = []
    for row in iter_rule_rows(source_file):
        if row is None or selections.get(row['project_id']) != (row['version_id'], row['snapshot_id']):
            continue
        category = classify_rule(row['name'], row['scene'])
        analysis = analyze_rule(row['name'], row['scene'])
        batch.append((
            row['id'], row['oid'], row['name'], row['scene'], SCENE_LABELS.get(row['scene'], f"场景 {row['scene']}"),
            row['status'], row['project_id'], str(row['version_id']), str(row['snapshot_id']), str(row['trace_key']),
            row['is_oid_up'], row['created_time'], row['updated_time'], category, CATEGORY_LABELS[category],
            analysis['signal_type'], analysis['signal_label'], analysis['missing_type'], analysis['missing_type_label'],
            analysis['scope_type'], analysis['scope_label'], analysis['complexity_level'], analysis['complexity_label'],
            analysis['complexity_score'], analysis['field_count'], analysis['operator_count'],
            normalize_template(row['name']),
        ))
        selected_counts[row['project_id']] += 1
        if len(batch) >= 5000:
            connection.executemany('INSERT INTO rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', batch)
            batch.clear()
        if batch:
            connection.executemany('INSERT INTO rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', batch)

    connection.executemany(
        'INSERT INTO project_selections(project_id, version_id, snapshot_id, rule_count) VALUES (?,?,?,?)',
        [
            (project_id, str(pair[0]), str(pair[1]), selected_counts[project_id])
            for project_id, pair in sorted(selections.items())
        ],
    )
    metadata = {
        'source': source_file.name,
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'selection_mode': 'LATEST_ID_PROVISIONAL',
        'selection_note': '临时使用每项目最大版本 ID 下的最大快照 ID；待补齐发布/部署元数据后替换。',
        'source_rows': source_rows,
        'selected_rows': sum(selected_counts.values()),
        'skipped_rows': skipped_rows,
    }
    connection.executemany(
        'INSERT INTO metadata(key, value) VALUES (?, ?)',
        [(key, json.dumps(value, ensure_ascii=False)) for key, value in metadata.items()],
    )
    connection.commit()
    connection.close()
    temporary_file.replace(database_file)
    return metadata


def _connect(database_file: Path = DATABASE_FILE) -> sqlite3.Connection:
    if not database_file.exists():
        raise FileNotFoundError('规则画像索引尚未生成')
    connection = sqlite3.connect(database_file)
    connection.row_factory = sqlite3.Row
    return connection


@lru_cache(maxsize=1)
def load_project_catalog() -> dict[int, dict]:
    """合并 08 项目信息与本地 RDMP 缓存，补全项目名称、编号。"""
    projects: dict[int, dict] = {}

    def add(project_id, project_name=None, project_code=None) -> None:
        try:
            pid = int(project_id)
        except (TypeError, ValueError):
            return
        name = str(project_name or '').strip()
        code = str(project_code or '').strip()
        row = projects.setdefault(pid, {'project_name': '', 'project_code': ''})
        if name and name != str(pid):
            row['project_name'] = name
        if code:
            row['project_code'] = code

    if PROJECT_INFO_FILE.exists():
        try:
            payload = json.loads(PROJECT_INFO_FILE.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            payload = []
        if isinstance(payload, list):
            for row in payload:
                if isinstance(row, dict):
                    add(row.get('id') or row.get('project_id'), row.get('project_name'), row.get('project_code'))

    for path in (PROJECT_NAMES_FILE, PROJECTS_INDEX_FILE):
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            for project_id, project_name in payload.items():
                add(project_id, project_name)
        elif isinstance(payload, list):
            for row in payload:
                if not isinstance(row, dict):
                    continue
                add(
                    row.get('rdmp_project_id') or row.get('project_id') or row.get('projectId') or row.get('id'),
                    row.get('rdmp_project_name') or row.get('project_name') or row.get('projectName') or row.get('name'),
                    row.get('project_code') or row.get('projectCode'),
                )

    for path in (BASE_DIR / 'tmp').glob('*/rdmp/project_basic.json'):
        try:
            row = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(row, dict):
            add(
                row.get('projectId') or row.get('project_id') or row.get('id'),
                row.get('projectName') or row.get('project_name') or row.get('name'),
                row.get('projectCode') or row.get('project_code'),
            )
    return projects


def load_project_names() -> dict[int, str]:
    return {project_id: row['project_name'] for project_id, row in load_project_catalog().items() if row['project_name']}


def _with_percent(rows: list[dict], total: int) -> list[dict]:
    denominator = total or 1
    return [
        {**row, 'percent': round(row['count'] * 100 / denominator, 2)}
        for row in rows
    ]


def load_rule_profile_summary(database_file: Path = DATABASE_FILE) -> dict:
    connection = _connect(database_file)
    metadata = {
        row['key']: json.loads(row['value'])
        for row in connection.execute('SELECT key, value FROM metadata')
    }
    project_count = connection.execute('SELECT COUNT(*) FROM project_selections').fetchone()[0]
    scene_counts = [dict(row) for row in connection.execute(
        'SELECT scene, scene_label AS label, COUNT(*) AS count FROM rules GROUP BY scene, scene_label ORDER BY scene'
    )]
    category_counts = [dict(row) for row in connection.execute(
        'SELECT category, category_label AS label, COUNT(*) AS count FROM rules GROUP BY category, category_label ORDER BY count DESC'
    )]
    signal_counts = [dict(row) for row in connection.execute(
        'SELECT signal_type, signal_label AS label, COUNT(*) AS count FROM rules GROUP BY signal_type, signal_label ORDER BY count DESC'
    )]
    missing_type_counts = [dict(row) for row in connection.execute(
        "SELECT missing_type, missing_type_label AS label, COUNT(*) AS count FROM rules WHERE missing_type != 'NOT_MISSING' GROUP BY missing_type, missing_type_label ORDER BY count DESC"
    )]
    scope_counts = [dict(row) for row in connection.execute(
        'SELECT scope_type, scope_label AS label, COUNT(*) AS count FROM rules GROUP BY scope_type, scope_label ORDER BY count DESC'
    )]
    complexity_counts = [dict(row) for row in connection.execute(
        "SELECT complexity_level, complexity_label AS label, COUNT(*) AS count FROM rules GROUP BY complexity_level, complexity_label ORDER BY CASE complexity_level WHEN 'SIMPLE' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'COMPLEX' THEN 3 ELSE 4 END"
    )]
    project_counts = [dict(row) for row in connection.execute(
        'SELECT project_id, COUNT(*) AS count FROM rules GROUP BY project_id ORDER BY count DESC, project_id'
    )]
    status_counts = [dict(row) for row in connection.execute(
        "SELECT status, CASE status WHEN 0 THEN '启用' WHEN 1 THEN '停用' ELSE '其他' END AS label, COUNT(*) AS count FROM rules GROUP BY status ORDER BY status"
    )]
    connection.close()
    total_rules = int(metadata.get('selected_rows') or 0)
    missing_total = sum(row['count'] for row in missing_type_counts)
    project_catalog = load_project_catalog()
    project_counts = [
        {
            **row,
            'project_name': project_catalog.get(row['project_id'], {}).get('project_name', ''),
            'project_code': project_catalog.get(row['project_id'], {}).get('project_code', ''),
            'name_status': 'resolved' if project_catalog.get(row['project_id'], {}).get('project_name') else 'missing',
        }
        for row in project_counts
    ]
    return {
        **metadata,
        'project_count': project_count,
        'project_name_count': sum(1 for row in project_counts if row['project_name']),
        'missing_rule_count': missing_total,
        'scene_counts': _with_percent(scene_counts, total_rules),
        'category_counts': _with_percent(category_counts, total_rules),
        'signal_counts': _with_percent(signal_counts, total_rules),
        'missing_type_counts': _with_percent(missing_type_counts, missing_total),
        'scope_counts': _with_percent(scope_counts, total_rules),
        'complexity_counts': _with_percent(complexity_counts, total_rules),
        'project_counts': _with_percent(project_counts, total_rules),
        'status_counts': _with_percent(status_counts, total_rules),
    }


def list_rule_profile_rules(
    *,
    page: int = 1,
    size: int = 20,
    keyword: str = '',
    category: str = '',
    signal_type: str = '',
    missing_type: str = '',
    complexity_level: str = '',
    scene: Optional[int] = None,
    project_id: Optional[int] = None,
    database_file: Path = DATABASE_FILE,
) -> dict:
    page = max(1, page)
    size = max(1, min(size, 200))
    clauses = []
    params: list = []
    if keyword:
        clauses.append('(oid LIKE ? OR name LIKE ? OR template LIKE ?)')
        like = f'%{keyword}%'
        params.extend([like, like, like])
    if category:
        clauses.append('category = ?')
        params.append(category)
    if signal_type:
        clauses.append('signal_type = ?')
        params.append(signal_type)
    if missing_type:
        clauses.append('missing_type = ?')
        params.append(missing_type)
    if complexity_level:
        clauses.append('complexity_level = ?')
        params.append(complexity_level)
    if scene is not None:
        clauses.append('scene = ?')
        params.append(scene)
    if project_id is not None:
        clauses.append('project_id = ?')
        params.append(project_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ''
    connection = _connect(database_file)
    total = connection.execute(f'SELECT COUNT(*) FROM rules{where}', params).fetchone()[0]
    rows = [dict(row) for row in connection.execute(
        f'SELECT * FROM rules{where} ORDER BY project_id, id LIMIT ? OFFSET ?',
        [*params, size, (page - 1) * size],
    )]
    connection.close()
    project_catalog = load_project_catalog()
    for row in rows:
        project = project_catalog.get(row['project_id'], {})
        row['project_name'] = project.get('project_name', '')
        row['project_code'] = project.get('project_code', '')
    return {'items': rows, 'total': total, 'page': page, 'size': size}


def main() -> None:
    parser = argparse.ArgumentParser(description='构建 06 规则库的全量画像索引')
    parser.add_argument('--source', type=Path, default=SOURCE_FILE)
    parser.add_argument('--database', type=Path, default=DATABASE_FILE)
    args = parser.parse_args()
    print(json.dumps(build_rule_profile_database(args.source, args.database), ensure_ascii=False))


if __name__ == '__main__':
    main()
