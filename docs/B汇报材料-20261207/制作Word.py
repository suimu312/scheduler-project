from pathlib import Path
import json
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH

folder = Path(__file__).resolve().parent
source = folder.parents[1] / 'examples/results/B-MAIN-REAL-20261207-03'
audit = json.loads((source/'runtime-audit.json').read_text(encoding='utf-8-sig'))
assert audit['actual_model_attempts'] == 24 and audit['rounds'] == 3
assert audit['P3_P4_gate']['passed'] and audit['conflict_trace_branch_exercised'] is False

doc = Document()
section = doc.sections[0]
section.page_width, section.page_height = Inches(8.5), Inches(11)
section.top_margin = section.bottom_margin = Inches(1)
section.left_margin = section.right_margin = Inches(1)
section.header_distance = section.footer_distance = Inches(.45)

for name in ['Normal', 'Title', 'Subtitle', 'Heading 1', 'Heading 2', 'Caption', 'Header', 'Footer']:
    style = doc.styles[name]
    style.font.name = 'Times New Roman'
    style.font.color.rgb = RGBColor(0, 0, 0)
    rf = style.element.get_or_add_rPr().get_or_add_rFonts()
    for key in ['asciiTheme','hAnsiTheme','eastAsiaTheme','cstheme']:
        rf.attrib.pop(qn('w:'+key), None)
    rf.set(qn('w:ascii'), 'Times New Roman')
    rf.set(qn('w:hAnsi'), 'Times New Roman')
    rf.set(qn('w:eastAsia'), '宋体')
doc.styles['Normal'].font.size = Pt(12)
doc.styles['Normal'].paragraph_format.line_spacing = 1.1
doc.styles['Normal'].paragraph_format.space_after = Pt(6)
doc.styles['Title'].font.size = Pt(18)
doc.styles['Subtitle'].font.size = Pt(12)
doc.styles['Subtitle'].font.italic = False
doc.styles['Title'].paragraph_format.space_after = Pt(8)
doc.styles['Heading 1'].font.size = Pt(15)
doc.styles['Heading 1'].paragraph_format.space_before = Pt(12)
doc.styles['Heading 1'].paragraph_format.space_after = Pt(6)
doc.styles['Caption'].font.size = Pt(10)
doc.styles['Caption'].font.italic = False
for border in doc.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'):
    border.set(qn('w:val'), 'nil')

def paragraph(text, style=None):
    return doc.add_paragraph(text, style)

def note(text):
    p = paragraph(text)
    p.paragraph_format.space_after = Pt(4)
    for r in p.runs:
        r.font.size = Pt(10)
    return p

doc.core_properties.title = 'B模块进展汇报'
doc.core_properties.subject = '现状、问题、计划及运行证据'
doc.core_properties.author = 'B'
paragraph('B 模块进展汇报', 'Title')
paragraph('角色配置与多轮讨论机制', 'Subtitle')
note('汇报人：B    日期：2026年12月7日')

doc.add_heading('一、现状', level=1)
paragraph('我负责角色配置与讨论机制，已实现六个业务角色配置，以及独立陈述、定向质询、结构化投票和防趋同检查。多轮讨论已接入 D 的收敛判据，由代码检查讨论是否满足出口条件。[1]')
paragraph('12月7日保存的真实运行记录显示：run_id=B-REAL-20261207-085151-347814，三轮共24次真实尝试，离线及接口错误均0次。第1轮 agreement 已为1.0，受最少3轮限制，第3轮才判 converge，未验证分歧收敛。闸门放行 ≠ 进入 P4。[2][3]')

doc.add_heading('二、问题', level=1)
paragraph('本次真实运行中四个角色立场一致，未产生对立冲突，因此没有验证冲突质询与原话追溯分支。本次未接入真实语义相似度服务，使用字面检测并标记降级。[2][3]')
paragraph('REALD 是另一运行：50次真实调用、四轮，条款重合度0.478–0.511，D 判 continue，预算不足停人工闸门；这不是 agreement。DEMO-WX 的20次为演示桩预算。三组数据不可合并。[4][5]')

doc.add_heading('三、计划', level=1)
paragraph('配合 A 确定回边预算：REALD 的 P3 已用49/54，余5不足一轮。B 建议显式追加独立重谈额度；待 A/B 确认后接入，不标记已解决。核对路由、模块入口与演示数据。[4]')

doc.add_heading('参考文献与运行来源', level=1)
note('[1] docs/B多轮讨论交付.md（2026-12-07修订）。')
note('[2] B-MAIN-REAL-20261207-03/runtime-audit.json。')
note('[3] 同目录 discussion_minutes.json、vote_matrix.json、acceptance.json。')
note('[4] examples/results/REALD/state.json、artifacts/discussion_minutes.json；docs/E-交回问题单-跨模块三处.md。')
note('[5] docs/index.html，run_id=DEMO-WX，20为模拟预算计数。')
note('[2][3] 的目录前缀为 examples/results/。原始记录保持不变。')
note('附录共3页，展示已保存的真实运行数据。截图由原始记录排版生成，不是软件现场运行界面。')

appendices = [
    ('附录一：角色独立陈述', '01-真实讨论.png', '图1  第三轮 A1、A2 的陈述原文与证据引用。完整四角色陈述见 discussion_minutes.json。', 'discussion_minutes.json'),
    ('附录二：投票与验收', '02-投票验收.png', '图2  第三轮四角色票型与理由；24次真实调用为三轮合计。', 'vote_matrix.json、acceptance.json'),
    ('附录三：三轮一致与闸门检查', '03-多轮收敛.png', '图3  三轮一致与闸门函数审计字段；未验证分歧收敛，闸门放行 ≠ 进入 P4。', 'runtime-audit.json'),
]
for title, image, caption, filename in appendices:
    doc.add_page_break()
    doc.add_heading(title, level=1)
    paragraph(caption)
    p = paragraph('')
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(5)
    p.add_run().add_picture(str(folder/image), width=Inches(6.5))
    paragraph('来源：'+filename, 'Caption')
    note('原始目录：merge-b-main/examples/results/\nB-MAIN-REAL-20261207-03/')
    if image == '03-多轮收敛.png':
        note('审计记录时间：2026年12月7日08:54（北京时间）。本次整理未重新调用模型或执行验收。')

footer = section.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer.add_run('第 ')
field = OxmlElement('w:fldSimple')
field.set(qn('w:instr'), 'PAGE')
footer._p.append(field)
footer.add_run(' 页')
for run in footer.runs:
    run.font.size = Pt(9)

output = folder / 'B模块进展汇报-含截图-20261207.docx'
doc.save(output)
print(output)
