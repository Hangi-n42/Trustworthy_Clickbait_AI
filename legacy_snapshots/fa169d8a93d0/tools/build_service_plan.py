from pathlib import Path
import argparse, re, math
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
base=Path(__file__).resolve().parents[1]/'docs/preliminary_v0.1'
parser=argparse.ArgumentParser(description='Build the service plan Word copy from its Markdown source.')
parser.add_argument('--output',type=Path,default=base/'INVESTMENT_NEWS_SERVICE_PLAN.docx')
args=parser.parse_args()
args.output.parent.mkdir(parents=True,exist_ok=True)
lines=(base/'INVESTMENT_NEWS_SERVICE_PLAN.md').read_text().splitlines()
d=Document();s=d.sections[0];s.page_width=Cm(21);s.page_height=Cm(29.7)
s.top_margin=Cm(1.65);s.bottom_margin=Cm(1.7);s.left_margin=s.right_margin=Cm(1.8)
s.footer_distance=Cm(.75)
for nm in ['Normal','Title','Heading 1','Heading 2','List Bullet']:
 st=d.styles[nm];st.font.name='Pretendard SemiBold';st._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Pretendard SemiBold');st.font.color.rgb=RGBColor(0,0,0)
 st.font.size=Pt(10.5);st.paragraph_format.space_after=Pt(6);st.paragraph_format.line_spacing=1.2
for nm,size in [('Title',26),('Heading 1',17),('Heading 2',12.5)]:
 st=d.styles[nm];st.font.size=Pt(size);st.paragraph_format.space_before=Pt(12);st.paragraph_format.space_after=Pt(8);st.paragraph_format.keep_with_next=True
for nm in ['Title','Heading 1','Heading 2']:d.styles[nm].font.bold=False
d.styles['Title'].paragraph_format.space_before=Pt(0)
d.styles['List Bullet'].paragraph_format.left_indent=Cm(.32);d.styles['List Bullet'].paragraph_format.first_line_indent=Cm(-.32)
def text(p,t):
 t=t.replace("<br>","\n")
 if re.search(r'\[[^\]]+\]\([^\)]+\)',t):
  for part in re.split(r'(\[[^\]]+\]\([^\)]+\))',t):
   m=re.fullmatch(r'\[([^\]]+)\]\(([^\)]+)\)',part)
   if m:
    h=OxmlElement('w:hyperlink');h.set(qn('r:id'),p.part.relate_to(m[2],RT.HYPERLINK,is_external=True))
    r=OxmlElement('w:r');pr=OxmlElement('w:rPr');f=OxmlElement('w:rFonts')
    for attr in ['ascii','hAnsi','eastAsia']:f.set(qn('w:'+attr),'Pretendard SemiBold')
    pr.append(f);r.append(pr);tx=OxmlElement('w:t');tx.text=m[1];r.append(tx);h.append(r);p._p.append(h)
   elif part:text(p,part)
  return
 for chunk in re.split(r'(\*\*.*?\*\*)',t):
  if chunk.startswith('**'):r=p.add_run(chunk[2:-2]);r.bold=True
  else:
   for b in re.split(r'(https?://[^\s]+)',chunk):
    if b.startswith('http'):
     p.add_run().add_break()
     h=OxmlElement('w:hyperlink');h.set(qn('r:id'),p.part.relate_to(b,RT.HYPERLINK,is_external=True));r=OxmlElement('w:r');pr=OxmlElement('w:rPr');f=OxmlElement('w:rFonts');f.set(qn('w:ascii'),'Pretendard SemiBold');pr.append(f);z=OxmlElement('w:sz');z.set(qn('w:val'),'17');pr.append(z);r.append(pr);tx=OxmlElement('w:t');tx.text=re.sub(r'([/._-])', lambda m: m.group(0)+'\u200b', b);r.append(tx);h.append(r);p._p.append(h)
    else:p.add_run(b)
def table(rows):
 n=len(rows[0]);t=d.add_table(rows=0,cols=n);t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
 widths=[5.1,12.3] if n==2 else [3.6,7.05,6.75]
 if rows[0][0] in ['오류·조치','개입 조건']:widths=[3.3,7.0,7.1]
 for i,w in enumerate(widths):t.columns[i].width=Cm(w)
 for ri,row in enumerate(rows):
  cells=t.add_row().cells
  for ci,content in enumerate(row):
   c=cells[ci];c.width=Cm(widths[ci]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
   pr=c._tc.get_or_add_tcPr();sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E7EFF5' if ri==0 else 'FFFFFF');pr.append(sh)
   mar=OxmlElement('w:tcMar')
   for e in ['top','left','bottom','right']:
    v=OxmlElement('w:'+e);v.set(qn('w:w'),'95' if e in ['top','bottom'] else '110');v.set(qn('w:type'),'dxa');mar.append(v)
   pr.append(mar);p=c.paragraphs[0];p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=1.16;text(p,content)
   for r in p.runs:r.font.size=Pt(10)
  trpr=t.rows[-1]._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
  if ri==0:trpr.append(OxmlElement('w:tblHeader'))
 borders=OxmlElement('w:tblBorders')
 for e in ['top','left','bottom','right','insideH','insideV']:
  x=OxmlElement('w:'+e);x.set(qn('w:val'),'single');x.set(qn('w:sz'),'4');x.set(qn('w:color'),'D9D9D9');borders.append(x)
 t._tbl.tblPr.append(borders)
 p=d.add_paragraph();p.paragraph_format.space_after=Pt(4);p.paragraph_format.line_spacing=Pt(2);p.add_run().font.size=Pt(2)
i=0;break_next=False;refs=False;code=False
while i<len(lines):
 line=lines[i]
 if line.startswith('```'):
  code=not code;i+=1;continue
 if code:
  if line.strip():
   p=d.add_paragraph();p.paragraph_format.space_after=Pt(1);p.paragraph_format.line_spacing=1.0;text(p,line.strip())
   for r in p.runs:r.font.size=Pt(9.5)
  i+=1;continue
 if line.startswith('|'):
  rows=[]
  while i<len(lines) and lines[i].startswith('|'):
   if not re.match(r'^\|[\s:|\-]+$',lines[i]):rows.append([x.strip() for x in lines[i].strip('|').split('|')])
   i+=1
  table(rows);continue
 if line=='<!-- pagebreak -->':break_next=True
 elif line.startswith('# '):text(d.add_paragraph(style='Title'),line[2:])
 elif line.startswith('## '):
  p=d.add_paragraph(style='Heading 1');p.paragraph_format.page_break_before=break_next;break_next=False;text(p,line[3:].replace(',',''))
 elif line.startswith('### '):
  p=d.add_paragraph(style='Heading 2');p.paragraph_format.page_break_before=break_next;break_next=False;text(p,line[4:]);refs=line[4:]=='근거와 적용 범위'
 elif line.startswith('!['):
  m=re.match(r'!\[(.*?)\]\((.*?)\)',line);p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_before=Pt(5);p.paragraph_format.space_after=Pt(8)
  shape=p.add_run().add_picture(str(base/m[2]),width=Cm(17.4));shape._inline.docPr.set('descr',m[1])
 elif line.startswith('- '):
  p=d.add_paragraph(style='List Bullet');text(p,line[2:])
  if refs:
   p.paragraph_format.space_after=Pt(4);p.paragraph_format.line_spacing=1.13
   for r in p.runs:r.font.size=Pt(8.5)
 elif line.strip():
  p=d.add_paragraph();text(p,line)
  if line.startswith('기획서'):
   for r in p.runs:r.font.size=Pt(9);r.font.color.rgb=RGBColor.from_string('596674')
 i+=1
p=s.footer.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.RIGHT
r=p.add_run();f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');r._r.addnext(f)
for style in d.styles:
 for b in list(style.element.iter(qn('w:pBdr'))):b.getparent().remove(b)
for p in d.paragraphs:
 for b in list(p._p.iter(qn('w:pBdr'))):b.getparent().remove(b)
d.core_properties.title='투자 뉴스 이해 지원 서비스 기획서';d.core_properties.subject='사용자 영향과 AI 권한 및 인간 감독';d.core_properties.author='TRAITHON 프로젝트팀'
# Keep the expanded oversight section together without changing source text.
inside=False
for el in d.element.body:
 if el.tag==qn('w:p'):
  from docx.text.paragraph import Paragraph
  p=Paragraph(el,d)
  if p.text.startswith(('02 ','06 ','09 ')):inside=True
  elif p.text.startswith(('03 ','07 ')):inside=False
  if p.text=='권한의 경계':p.paragraph_format.page_break_before=True
  if inside:
   p.paragraph_format.space_after=Pt(4)
   p.paragraph_format.line_spacing=1.1
   if p.style.name=='Heading 2':p.paragraph_format.space_before=Pt(8)
 elif inside and el.tag==qn('w:tbl'):
  from docx.table import Table
  for row in Table(el,d).rows:
   for cell in row.cells:
    for p in cell.paragraphs:p.paragraph_format.line_spacing=1.08

d.save(args.output)
print('Wrote DOCX')
