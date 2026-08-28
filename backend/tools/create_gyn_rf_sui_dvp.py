"""为 RDMP 项目 629 生成基于当前 eCRF 的 DVP v0.1 草案。"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADERS = ['序号', '核查ID', '适用访视', '数据库名称\n（表单名）', '核查变\n量标签', '核查内容', '质疑描述', '核查方式']
PROJECT = '评价妇科射频治疗仪用于轻中度压力性尿失禁治疗的安全性和有效性的前瞻性、多中心、随机对照、优效性设计临床试验'

V1 = 'V1 筛选期（-14~0天）'
TREATMENT_VISITS = [
    'V2 治疗期_治疗30天1个疗程首次治疗',
    'V2 治疗期_治疗30天1个疗程第2次治疗',
    'V2 治疗期_治疗30天1个疗程第3次治疗',
    'V2治疗期_治疗30天1个疗程第4次治疗',
    'V2 治疗期_巩固治疗第1次治疗',
    'V2 治疗期_巩固治疗第2次治疗',
    'V2 治疗期_巩固治疗第3次治疗',
    'V2 治疗期_巩固治疗第4次治疗',
]
V3 = 'V3 随访期1（末次治疗后30天±7天）'
V4 = 'V4 随访期2（末次治疗后90天±15天）'


def required(rows, visit, form, field):
    rows.append([None, None, visit, form, field, f'[{field}]不能缺失。', f'[{field}]缺失，请核对。', '系统核查'])


def conditional_required(rows, visit, form, condition, value, field):
    rows.append([
        None, None, visit, form, field,
        f'[{condition}]填写为<{value}>，[{field}]不能缺失。',
        f'[{condition}]填写为<{value}>，[{field}]缺失，请核对。',
        '系统核查',
    ])


def build_rows():
    rows = []
    # 筛选期：知情、基本资料、检查和主要疗效基线。
    for field in ('知情同意书签署日期', '首次知情同意书签署时使用的方案版本号', '是否再次签署知情同意书'):
        required(rows, V1, '知情同意书签署', field)
    conditional_required(rows, V1, '再次签署知情同意书', '是否再次签署知情同意书', '是', '再次签署知情同意书日期')
    for field in ('出生日期', '性别', '身高', '体重'):
        required(rows, V1, '人口学资料', field)
    conditional_required(rows, V1, '人口学资料', '民族', '其他', '其他')

    for form, flag, fields in [
        ('生命体征', '是否进行生命体征检查', ('检查日期',)),
        ('TCT检查', '是否进行TCT检查', ('检查日期', '检查结果')),
        ('妊娠试验', '是否进行妊娠检查', ('检查日期', '检查类型', '检查结果')),
        ('阴道检查_外生殖器及外阴部（适用筛选期及首次治疗当天）', '是否进行阴道检查', ('检查日期', '盆腔器官脱垂', '外阴部有无气味、分泌物或皮疹')),
        ('阴道检查_阴道口闭合检查', '是否进行阴道口闭合检查', ('检查日期', '阴道口闭合情况')),
        ('盆腔彩超', '是否进行盆腔彩超检查', ('检查日期', '临床评估')),
    ]:
        required(rows, V1, form, flag)
        for field in fields:
            conditional_required(rows, V1, form, flag, '是', field)
    conditional_required(rows, V1, '妊娠试验', '是否进行妊娠检查', '否', '未检查原因')
    conditional_required(rows, V1, '阴道检查_外生殖器及外阴部（适用筛选期及首次治疗当天）', '外阴部有无气味、分泌物或皮疹', '有', '有，请描述')
    conditional_required(rows, V1, '盆腔彩超', '临床评估', '异常', '异常描述')

    for form, flag, fields in [
        ('一小时尿垫试验', '是否进行1小时尿垫试验', ('试验日期', '初始尿垫重量', '最终尿垫重量')),
        ('膀胱过度活动症症状评分（OABSS）', '是否进行OABSS评分', ('评分日期', '白天排尿次数：从早晨起床到晚上入睡的时间内，小便的次数是多少？', '夜间排尿次数：从晚上入睡到早晨起床的时间内，因为小便起床的次数是多少？', '尿急：是否有突然想解小便，同时难以忍受的现象发生？', '急迫性尿失禁：是否有突然想解小便，同时无法忍受并出现尿失禁的现象？')),
        ('尿失禁问卷表简表（ICI-Q-SF）', '是否进行尿失禁问卷表简表评分', ('评分日期', '您漏尿的次数？', '在通常情况下，您的漏尿量是多少？', '总体上看，漏尿对您日常生活影响程度如何？', '什么时候发生漏尿？')),
        ('尿失禁生活质量量表（I-QOL）', '是否收集尿失禁生活质量量表', ('评分日期', '1、我害怕不能及时赶到厕所', '2、我担心咳嗽/打喷嚏时会尿失禁', '22、尿失禁等问题使我对性生活有顾虑')),
        ('VAS评分', '是否进行VAS评分', ('评分日期', 'VAS评价结果')),
    ]:
        required(rows, V1, form, flag)
        for field in fields:
            conditional_required(rows, V1, form, flag, '是', field)

    required(rows, V1, '排尿日记', '是否完整记录排尿日记')
    conditional_required(rows, V1, '排尿日记', '是否完整记录排尿日记', '否', '未完整记录原因')
    for field in ('开始记录日期', '结束记录日期', '饮水总次数', '排尿总次数', '是否发生尿失禁'):
        conditional_required(rows, V1, '排尿日记', '是否完整记录排尿日记', '是', field)
    conditional_required(rows, V1, '排尿日记', '是否发生尿失禁', '是', '尿失禁发生次数')
    conditional_required(rows, V1, '排尿日记', '是否发生尿失禁', '是', '尿失禁发生情景')
    conditional_required(rows, V1, '排尿日记', '尿失禁发生情景', '其他', '其他，请描述')

    # 治疗期：每次治疗都单独列出，避免多访视文本导致对象解析歧义。
    for visit in TREATMENT_VISITS:
        required(rows, visit, '治疗问询', '是否进行本次治疗')
        for field in ('治疗日期', '治疗开始时间', '治疗结束时间', '功率', '温度'):
            conditional_required(rows, visit, '治疗记录', '是否进行本次治疗', '是', field)
        conditional_required(rows, visit, '治疗问询', '是否进行本次治疗', '否', '未治疗原因')
        conditional_required(rows, visit, '治疗问询', '未治疗原因', '其他', '其他，请描述')

    # 末次治疗后 30 / 90 天：核心疗效量表与局部安全性。
    for visit in (V3, V4):
        for form, flag, fields in [
            ('膀胱过度活动症症状评分（OABSS）', '是否进行OABSS评分', ('评分日期', '白天排尿次数：从早晨起床到晚上入睡的时间内，小便的次数是多少？', '夜间排尿次数：从晚上入睡到早晨起床的时间内，因为小便起床的次数是多少？', '尿急：是否有突然想解小便，同时难以忍受的现象发生？', '急迫性尿失禁：是否有突然想解小便，同时无法忍受并出现尿失禁的现象？')),
            ('尿失禁问卷表简表（ICI-Q-SF）', '是否进行尿失禁问卷表简表评分', ('评分日期', '您漏尿的次数？', '在通常情况下，您的漏尿量是多少？', '总体上看，漏尿对您日常生活影响程度如何？', '什么时候发生漏尿？')),
            ('尿失禁生活质量量表（I-QOL）', '是否收集尿失禁生活质量量表', ('评分日期', '1、我害怕不能及时赶到厕所', '2、我担心咳嗽/打喷嚏时会尿失禁', '22、尿失禁等问题使我对性生活有顾虑')),
            ('VAS评分', '是否进行VAS评分', ('评分日期', 'VAS评价结果')),
            ('阴道检查_随访期', '是否进行阴道检查', ('检查日期', '阴道黏膜颜色或性质有无异常', '阴道黏膜有无受损或萎缩')),
        ]:
            required(rows, visit, form, flag)
            for field in fields:
                conditional_required(rows, visit, form, flag, '是', field)
        conditional_required(rows, visit, '阴道检查_随访期', '阴道黏膜颜色或性质有无异常', '有', '有，请描述')
        conditional_required(rows, visit, '阴道检查_随访期', '阴道黏膜有无受损或萎缩', '有', '有，请描述')
        required(rows, visit, '排尿日记', '是否完整记录排尿日记')
        conditional_required(rows, visit, '排尿日记', '是否完整记录排尿日记', '否', '未完整记录原因')
        for field in ('开始记录日期', '结束记录日期', '饮水总次数', '排尿总次数', '是否发生尿失禁'):
            conditional_required(rows, visit, '排尿日记', '是否完整记录排尿日记', '是', field)
        conditional_required(rows, visit, '排尿日记', '是否发生尿失禁', '是', '尿失禁发生次数')
        conditional_required(rows, visit, '排尿日记', '尿失禁发生情景', '其他', '其他，请描述')

    for index, row in enumerate(rows, 1):
        row[0] = index
        row[1] = f'GYN-RF-{index:03d}'
    return rows


def style(ws, widths):
    fill = PatternFill('solid', fgColor='1F4E78')
    for cell in ws[1]:
        cell.font = Font(color='FFFFFF', bold=True)
        cell.fill = fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 34
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(index)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)


def create(output: Path):
    wb = Workbook()
    ws = wb.active
    ws.title = 'DVP'
    ws.append(HEADERS)
    for row in build_rows():
        ws.append(row)
    style(ws, [8, 16, 40, 42, 38, 60, 60, 14])
    ws.sheet_view.showGridLines = False

    guide = wb.create_sheet('编制说明')
    guide.append(['项目', PROJECT])
    guide.append(['版本', 'DVP 草案 v0.1'])
    guide.append(['数据来源', 'RDMP 项目 629；版本 1985506576071520256；快照 1998926723788406784；读取日期 2026-08-26。'])
    guide.append(['本版覆盖', '筛选期、8 次治疗/巩固治疗、末次治疗后 30 天和 90 天随访的必填、条件必填及主要疗效数据完整性核查。'])
    guide.append(['暂不纳入', '访视窗、治疗日期/时间先后、日期差、量表自动计算复核、实验室正常值范围、入排标准医学判断、AE/SAE/合并用药完整性；这些需依据已批准方案、SAP 和数据管理计划确认后补充。'])
    guide.append(['使用说明', '首个工作表可直接导入当前系统。导入前请先由医学监查/数据管理确认条件值“是、否、有、异常、其他”与 eCRF CodeList 显示值一致。'])
    guide.append(['注意', '本文件不会发布或创建 RDMP 规则；请先在系统中构建并完成 grammarCheck。'])
    for row in guide.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical='top', wrap_text=True)
    guide.column_dimensions['A'].width = 18
    guide.column_dimensions['B'].width = 118
    guide.sheet_view.showGridLines = False
    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    return len(build_rows())


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    destination = root / 'tmp/aa7516b84764/dvp/妇科射频尿失禁_DVP_草案_v0.1.xlsx'
    print({'rows': create(destination), 'output': str(destination)})
