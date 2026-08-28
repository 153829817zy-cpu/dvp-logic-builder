"""从原始 DVP 摘取可做“构建—刷新—逆向预检”闭环的最小测试集。"""

from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADERS = ['序号', '核查ID', '适用访视', '数据库名称\n（表单名）', '核查变\n量标签', '核查内容', '质疑描述', '核查方式']

# 覆盖：普通表单必填/条件必填、可重复表单必填/条件必填、不同条件值。
SAMPLE_SEQS = [1, 13, 14, 37, 39, 92, 94, 516, 533]
CASE_NOTES = {
    1: ('普通表单 · 必填', '签署知情同意书日期为空时应触发质疑', 'IS_NA 必填规则'),
    13: ('普通表单 · 条件必填', '是否检查=否且未查原因为空时应触发质疑', '条件表达式 + IS_NA'),
    14: ('普通表单 · 条件必填', '是否检查=是且检查日期为空时应触发质疑', '条件表达式 + IS_NA'),
    37: ('普通表单 · 条件必填', '糖尿病病史=有且糖尿病分型为空时应触发质疑', '条件表达式 + IS_NA'),
    39: ('普通表单 · 条件必填', '治疗方式=其他且其他治疗方式为空时应触发质疑', 'CodeList 条件值映射 + IS_NA'),
    92: ('可重复表单 · 必填', '新增一条病史记录且开始日期为空时应触发质疑', '可重复字段组中的 IS_NA'),
    94: ('可重复表单 · 条件必填', '同一条病史记录中是否持续=否且结束日期为空时应触发质疑', '可重复字段组条件 + IS_NA'),
    516: ('可重复表单 · 必填', '新增一条不良事件且开始日期为空时应触发质疑', '可重复字段组中的 IS_NA'),
    533: ('可重复表单 · 条件必填', '同一条不良事件中是否进行了纠正治疗=有且纠正治疗措施为空时应触发质疑', '可重复字段组条件 + IS_NA'),
}


def _read_source_rows(source: Path) -> dict[int, tuple]:
    wb = load_workbook(source, read_only=True, data_only=True)
    ws = wb['Sheet4']
    result = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        try:
            seq = int(row[0])
        except (TypeError, ValueError):
            continue
        if seq in SAMPLE_SEQS:
            result[seq] = tuple(row[:8])
    wb.close()
    missing = [str(seq) for seq in SAMPLE_SEQS if seq not in result]
    if missing:
        raise ValueError(f'源 DVP 未找到序号: {", ".join(missing)}')
    return result


def _style_sheet(ws, widths):
    header_fill = PatternFill('solid', fgColor='1F4E78')
    for cell in ws[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 34
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)


def create_workbook(source: Path, output: Path):
    rows = _read_source_rows(source)
    wb = Workbook()
    ws = wb.active
    ws.title = 'DVP测试样例'
    ws.append(HEADERS)
    for seq in SAMPLE_SEQS:
        ws.append(rows[seq])
    _style_sheet(ws, [8, 12, 30, 32, 22, 46, 48, 16])

    guide = wb.create_sheet('测试说明')
    guide.append(['DVP 序号', '测试类型', '建议操作', '预期结果', '逆向预检验证点'])
    for seq in SAMPLE_SEQS:
        kind, action, expected = CASE_NOTES[seq]
        guide.append([
            seq,
            kind,
            action,
            'DVP 解析成功；字段/访视/表单均能在当前 RDMP 项目匹配时，grammarCheck 应通过。',
            f'构建并刷新规则后，在“规则详情”点击“逆向预检”；应保留原始条件、质疑文案与 {expected}。',
        ])
    _style_sheet(guide, [12, 26, 46, 58, 66])
    guide.sheet_view.showGridLines = False

    ws.sheet_view.showGridLines = False
    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[2]
    create_workbook(
        root / 'Reference and Test Materials/01_业务样例与规则/03_DVP_-_729_20260729.xlsx',
        root / 'Reference and Test Materials/DVP逆向构建测试样例.xlsx',
    )
