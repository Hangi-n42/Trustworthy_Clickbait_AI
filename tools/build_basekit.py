from pathlib import Path
import argparse, json, hashlib, re, math, os
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description='Build the Basekit views from the central registry; does not approve service operation.')
parser.add_argument('--output-dir',type=Path,default=ROOT/'docs/preliminary_v0.1')
parser.add_argument('--font',type=Path,default=os.environ.get('PRETENDARD_FONT'))
args=parser.parse_args()
if args.font is None:
 parser.error('Set --font or PRETENDARD_FONT to the Pretendard-SemiBold.ttf file.')
if not args.font.is_file():parser.error(f'Font not found: {args.font}')
P=args.output_dir.resolve()
SOURCE=ROOT/'docs/preliminary_v0.1/02_registry.json'
# The registry is the sole policy and traceability source. Never bootstrap stale defaults.
REG=json.loads(SOURCE.read_text())
missing=[s['path'] for s in REG['sources'] if not (ROOT/s['path']).is_file()]
if missing:parser.error('Required local sources missing; see docs/LOCAL_SOURCES.md: '+', '.join(missing))
for source in REG['sources']:
 if hashlib.sha256((ROOT/source['path']).read_bytes()).hexdigest()!=source['sha256']:
  parser.error('Source changed; review the registry before building: '+source['path'])
P.mkdir(parents=True,exist_ok=True)
(P/'_work').mkdir(exist_ok=True)
if P/'02_registry.json' != SOURCE:(P/'02_registry.json').write_bytes(SOURCE.read_bytes())
VERSION,DATE,SCOPE,BOUNDARY,POLICY=[REG[k] for k in ['version','date','scope','boundary','policy']]
ROLES,WF,OPEN,IMPACTS,RISKS,CONTROLS,TESTS,KPI,SOURCES=[REG[k] for k in ['roles','workflow','open_decisions','impacts','risks','controls','tests','kpi','sources']]
CRITERIA,STAGES,GATES,THRESHOLDS=[REG[k] for k in ['criteria','stages','gate_rules','thresholds']]
def table(headers,rows):
 def cell(x):return str(x).replace('|','/').replace('\n','<br>')
 return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']+['| '+' | '.join(cell(x) for x in row)+' |' for row in rows])
def write(name,text):
 (P/name).write_text(text.strip()+'\n')
def bullets(xs):return '\n'.join('- '+x for x in xs)
def page():return '\n\n<!-- pagebreak -->\n\n'
def role(rid):return next(x[1] for x in ROLES if x[0]==rid)
def byid(items,i):return next(x for x in items if x['id']==i)
def tests_for(ids):return [t for t in TESTS if set(t['controls'])&set(ids)]
write('01_BASEKIT_MAPPING.md',f'''# 기획서와 Basekit 대응표

기준일 {DATE} · 중앙 기준 02_registry.json v{VERSION} · 모든 후속 시험 미실행

**최신 기획의 클릭베이트 의심 신호와 근거 설명을 함께 유지하고, 각 통제를 시험·증빙 계획으로 연결.**

{table(['영역과 양식 위치','기존 기획에서 활용','추가 결정','추가 검증·연결'],[
('BK01 §2~5','기획 §1·3·4·8의 대상·범위·피해·편익','피해와 원인 분리, 전체 영향 등록, 5개 상세 선정, 기본권·회복·미배포 손실','IMPACT-01~12; 발생률·최대 피해 집단 미확인'),
('BK02 §2~5','기획 §4~6의 대응·중지·정정','원인→사건→결과와 담당 역할, 잔여 위험 수용 절차','RISK-01~12; 수용 한도·발생가능성 미검증'),
('BK03 §4~5','기획 §2·3·6의 상태·근거·이의','상태별 실제 문안, 표시 시점, 공유·접근성·비공개 범위','TLD-01~03; 게시 여부가 아닌 이해·행동 확인'),
('BK04 §4~5','기획 §1·2·7·9 및 정의 v2.0의 입력·라벨 규칙','지원 유형·원천 라벨 대응·독립 판정·Calibration/별도 평가 분리','DATA-01~02; EC 자료는 전 주제 대표성 근거 아님'),
('BK05 §4~5','정의 v2.0의 3축·4라벨·근거와 기획 §2·5','판정/공개 분리, 임계값 대상 구분, 기준 고정·별도 평가','MDL-01~02; 탐지·설명·제약·보류 성능 분리'),
('BK06 §4~5','기획 §3·5·6·9의 단계·역할·승인·재개','실명·처리량·무작위 검수 비율/주기. 팀장 최종 권한은 확정','HO-01~03; 검토 도달·중대 오류 발견·처리 여력 시험'),
('BK07 §4~5','기획 §6의 상태·정정 전파','중지/제한/복구 상태, 감시·로그·롤백·연동 검사','OPS-01~03; 캐시·부하·통제 상실 시험')])}

## 최신 기획 반영과 남은 결정

- 확정 반영: 2026-10-01 목적·대상·범위 원칙, 정의 v2.0, 신호·이유·근거·조건 묶음, 단계별 공개, 팀장 최종 승인권.
- 반영 범위: 기준 채택·운영 정책을 문서에 정합화. 실제 지원 기사 유형·수치·실명·전환 승인은 미확정.
- 구현 목표: 프로토타입, 자동 표시·사람 개입 조건 검증, 감독 체계 및 편익·부작용 평가. 목표는 잠정이며 실적 아님.
- 변경 기록: CHG-20261001-01. 기존 영향·위험·통제·시험 ID 유지, 새 정책의 실패 경로를 기존 RISK-01/08/09 등에 반영.

## 기존 설계에서 유지한 보완

- 신호 단독 표시가 낙인을 만들 수 있으므로 신호와 설명에 동일한 승인·철회 조건 적용.
- 원문 내 지시문을 명령으로 오인하는 경로를 RISK-12로 추가. 실제 취약점 발견이 아닌 검토 과정에서 식별한 위험 시나리오.
- 개인정보와 관심 기록 노출, 접근성·공유 손실, 검토자 부담·편익까지 영향 목록 확장.
- 이전 EC 범주 점검의 제한을 OPEN-02/09와 DATA-01에 반영. 새 데이터 재감사나 모델 시험을 수행한 것으로 기록하지 않음.

## 작성 원칙

- Basekit은 항목·의미의 기준으로 사용. 원본을 수정하지 않고, 예선 Part A 중심의 간결한 별도 초안 작성. 양식의 섹션 번호 대응을 문서에 표시.
- 원본 형식 그대로의 완성본이나 제출 승인본으로 표시하지 않음. 팀명·실명·수용 기준·공식 연결 규칙은 미확정 목록에서 관리.
- BK01·02는 Part B 없음. BK03~07 Part B는 본선 실행 후 작성. Part C는 선택이며 이번에는 작성하지 않음.
- 파일 생성·문서 연결 검사 결과는 서비스 신뢰성 실험 결과와 구분.
''')
rows=[]
for a in IMPACTS:
 controls=list(dict.fromkeys(c for rid in a['risks'] for c in byid(RISKS,rid)['controls']))
 tests=[t for t in TESTS if any(t["id"] in byid(RISKS,rid)["tests"] for rid in a["risks"])]
 rows.append([a['id']+' '+a['name'],', '.join(a['risks']),', '.join(controls),', '.join(t['id'] for t in tests),', '.join(t['evidence'] for t in tests)])
write('02_TRACEABILITY.md',f'''# 영향과 위험 및 검증 연결표

**이 파일은 중앙 등록부의 읽기용 보기. 변경 기준은 02_registry.json v{VERSION}. 증빙은 모두 앞으로 확보할 계획이며 현재 미수집.**

## 1 공통 서비스 계약

- 목적: {SCOPE}
- 범위: {BOUNDARY}
- 권한: {POLICY}
- 공개 상태: 클릭베이트 의심 / 조건 확인 필요 / 분석 보류 / 신호 미검출. 내부 후보·승인·철회 상태는 공개 상태와 별도 관리.
- 원문은 공급자가 허용하는 경로로 제공. 삭제·권리 제한 시 이용 불가 안내. 뉴스 자체의 계속 제공을 보장하지 않음.
- 자동 운영은 정책상 계획되었으나 실제 전환·허용 범위는 미승인. 외부 API 및 공개 배포도 미승인.

### 1.1 판정 기준과 공개 근거

{bullets([CRITERIA[k] for k in ['axes','levels','combination','evidence','publication','limits']])}

### 1.2 단계별 공개 정책

{table(['단계','처리','공개 조건'],STAGES)}

{bullets(GATES)}

### 1.3 서로 다른 기준

{table(['대상','의미','확정 상태'],THRESHOLDS)}

## 2 전체 영향 등록

현재 검토에서 식별한 피해 10개·편익 가설 2개를 모두 등록. 사회 전체의 모든 가능 영향을 조사 완료했다는 뜻은 아님.

{table(['영향','대상','종류·상세 선정','평가 상태'],[[a['id']+' '+a['name'],a['people'],a['kind']+(' / 상세' if a['detailed'] else ' / 등록'),a['level']+'; '+a['severity']] for a in IMPACTS])}

## 3 상세 검토 대상 선정

{bullets([a['id']+' '+a['name']+': '+a['reason'] for a in IMPACTS if a['detailed']])}

- 우선 선정은 위험 등급 확정과 다름. 발생가능성은 모두 미검증으로 두며 합성 등급을 임의로 부여하지 않음.
- 나머지 영향도 삭제하지 않으며 연결된 통제·시험으로 관리. 신규 증거나 시나리오 변화 시 상세 대상으로 승격.

## 4 영향에서 증빙 계획까지

{table(['영향','위험','통제','예정 시험','예정 증빙'],rows)}

- 편익 항목에 연결된 위험은 그 편익을 방해하거나 역효과를 유발하는 위험. 편익 자체를 피해로 해석하지 않음.
- 다대다 연결이므로 모든 문서를 일대일 대응으로 억지 분리하지 않음. 시험 세부 방법·분모·판정은 10_VALIDATION_PLAN.md 참조.

## 5 통제 담당과 시험

{table(['통제','책임 역할','처리 단계','예정 시험'],[[c['id']+' '+c['name'],role(c['owner']),c['wf'],', '.join(c['tests'])] for c in CONTROLS])}

## 6 미확정 사항과 적용 제한

{table(['ID','결정·확인할 내용','책임·시점','그전의 제한'],[[x[0],x[1],role(x[2])+' / '+x[3],x[4]] for x in OPEN])}

## 7 ID와 변경 관리

- 중앙 항목: IMPACT, RISK, TLD, DATA, MDL, HO, OPS. TEST-bk-nn은 문서 내 시험을 구분하는 팀 로컬 번호. KPI·ROLE·WF·OPEN도 로컬 관리 항목.
- EVD-bk-07-nn은 본선 §7에서 수집할 증빙 묶음의 예정 ID. 테스트 입력·출력·스크린샷·검토표를 포함하며 수집 전에는 경로를 결과물 링크로 제시하지 않음.
- 현재 변경: CHG-20261001-01 / v0.1 → v0.2. 2026-10-01 기획·정의 v2.0 동기화. 이전본은 Git 외부 로컬 백업에 보존. 보관 정책은 ../REPOSITORY_GUIDE.md 참조.
- 변경 순서: 원인/영향 등록 → 연결표 갱신 → 관련 BK·시험·흐름도 갱신 → 문서 연결 재검사. 기존 버전은 보존하고 중대한 변경에만 CHG 기록.
- 공식 연결 규칙 1~5의 정의는 미확보. 내부 점검을 공식 규칙 통과로 대체하지 않음.
''')
NAMES={1:'영향평가',2:'위험관리',3:'투명성',4:'데이터',5:'모델',6:'인간 감독',7:'운영 및 모니터링'}
STEMS={i:f'BK{i:02}_'+x for i,x in enumerate(['Impact','Risk','Transparency','Data','Model','Human_Oversight','Operation_Monitoring'],1)}
DOCS={}
def common(bk):
 return f'''# BK{bk:02} {NAMES[bk]} 계획

예선 초안 · {DATE} · 문서 BK{bk:02}-PLAN v{VERSION} · 중앙 등록부 v{VERSION}

**{SCOPE}**

## 1 개요

### 1.1 목적

- 영향과 위험에 연결된 {NAMES[bk]} 설계, 실패 기준, 본선 증빙 수집 계획 제시.
- 현재는 계획 초안. 구현·사용자 시험·모델 평가·운영 효과는 미검증.

### 1.2 범위와 제외

- {BOUNDARY}
- 대회 제공 데이터와 허용 가공으로 준비. 외부 실시간 기사 사용·공개 배포는 OPEN-05/07 해소 전 미확정.

### 1.3 대상 시스템과 조치

- 입력: 기사 제목·본문·출처·게시/수정 시각·기사 버전. 투자자의 거래내역은 필수 입력에서 제외.
- 출력: 축별 판정·내부 라벨과 공개 상태, 신호·이유·근거·조건·불확실성·기사/기준 버전.
- 공통 초기 기준: {CRITERIA['axes']}
- 내부 결합: {CRITERIA['combination']}
- 공개 근거: {CRITERIA['evidence']}
- 예외: {CRITERIA['publication']}
- {POLICY}
- 운영 환경: 본선 프로토타입 또는 명시된 시뮬레이션. 실제 처리량·검토자 가용성·외부 연동 가능성 미검증.

### 1.4 관련 문서와 기준선

- 기준: 02_registry.json v{VERSION}, 02_TRACEABILITY.md, 10_VALIDATION_PLAN.md, 11_PIPELINE.png.
- 기획 기준: 2026-10-01 서비스 기획서 §1~9와 클릭베이트 정의 v2.0. 정책 채택과 데이터 검증 상태 구분. 원문 해시는 13_SOURCE_INDEX.md 참조.
- 양식 기준: Basekit v1.1 BK{bk:02}의 Part A 항목을 간결한 별도 문서로 구체화. 원본 양식은 변경하지 않음.
- 공식 연결 규칙 1~5는 미확보. 내부 검사 결과와 별개로 OPEN-06에 기록.

### 1.5 작성 상태와 역할

- Part A: 초안 작성. {'Part B: 해당 없음. 본선에는 Part A를 갱신.' if bk<3 else 'Part B: 미실행. 본선에서 실제 관찰과 시험 결과를 별도로 기록.'} Part C: 선택, 미작성.
- 팀장 최종 승인 책임과 기사별 권한은 확정 정책. 팀명·검토자·대체자·기술 실행자 실명은 미배정. 겸임 시 결정 역할을 구분 기록하며 OPEN-01 해소 전 외부 공개 불가.

{table(['역할','책임·권한'],[[x[0]+' '+x[1],x[2]] for x in ROLES])}
'''
def baseline():
 return '''## 3 현재 계획의 맥락과 기준선

### 3.1 계획 버전

- v0.2 / 2026-10-01: 정의 v2.0, 내부/초기 공개/승인 후 운영, 지원·자동화 범위, 팀장 권한을 동기화. CHG-20261001-01. 실제 시험 미실행.
- v0.1 / 2026-09-29: 당시 신호+설명 기획을 연결표로 통합. 전체 영향 등록, 보류·정정의 묶음 처리, 입력 지시문 위험 추가.
- 예선 초안이며 시험 결과를 소급하여 초기 계획으로 표시하지 않음. 변경 후에는 계획 버전·이유·관련 ID를 함께 갱신.

### 3.2 주요 가정

- 제공 데이터가 실제 투자 뉴스 이해 과업에 일부 활용 가능하다는 가정. 주제·표현·라벨 적합성은 미검증.
- 검토자가 본문 문맥을 판단하고 중대 오류를 발견할 수 있다는 가정. 역량·처리량은 미측정.
- 연동처가 승인·철회·버전을 준수하고 상태를 갱신한다는 가정. API·캐시 시험 필요.

### 3.3 본선 핵심 질문

- 신호를 추가하면 설명만 보여줄 때보다 이해가 개선되며 낙인·거짓 안심이 증가하지 않는가?
- 데이터·모델·사람의 오류를 보류할 수 있고, 정정이 관리 화면까지 실제 반영되는가?
- 검토자 부재·통제 실패 상황에서도 신호와 설명의 미승인 공개를 막을 수 있는가?
'''
def appendix(bk,ids):
 ts=tests_for(ids) if bk>=3 else TESTS
 return f'''## 부록 근거와 미검증 상태

- 확인된 문서 근거: 최신 기획서, Basekit v1.1 BK{bk:02}, 대회 안내자료. 상세 파일·해시는 13_SOURCE_INDEX.md.
- 과거 데이터 기록은 참고용이며 현재 원천의 재검증 결과로 사용하지 않음.
- 예정 증빙: {', '.join(t['evidence'] for t in ts)}.
- 모두 미수집. 예정 저장 규칙: evidence_planned/EVD-ID/ 안에 메타데이터·입력 명세·원시 출력·평가표·로그·필요한 화면을 보관. 현재 결과 파일은 만들지 않음.
- TEST는 로컬 시험, EVD는 예정 증빙, IMPACT/RISK와 TLD/DATA/MDL/HO/OPS는 중앙 연결 항목. 역할·KPI·WF는 로컬 공통 정의.
- 미확정 사항: 02_TRACEABILITY.md의 OPEN-01~09. 법적 해당성은 검토 중이며 이 초안은 법적 준수 판정이 아님.
- 제출 전 자체 점검: 범위·ID·권한·증빙 상태·시험 기준 연결은 12_CONSISTENCY_REVIEW.md 참조. 실명·기준 수치·공식 규칙 확인은 제출 전 해결 대상.
'''
# BK01
s=common(1)+page()+'''## 2 영향평가 개요

### 2.1 이해관계자와 미배포 시 손실

'''+table(['계층','예상 편익과 피해','미배포 시 손실·선택권'],[
('L1b 직접 이용자·영향 당사자','투자자의 이해 개선 가설; 오해·회피. 기자·기사 당사자는 평판 영향','기존 확인 부담 지속. 원문 열람·AI 결과 거부·이의 경로 유지'),
('L1b-v 취약 하위조건','읽기·디지털 접근·원문 접근 제약으로 맥락 확인 어려움','편익·피해의 불균형 여부 미검증. 연령·소득으로 최대 피해 집단 단정 금지'),
('L1a 운영·검토 인력','근거 확인 지원; 적체·형식적 승인·책임 부담','자동 지원 편익 없음. 작업 거부·상향 보고·기능 중지 권한'),
('L3a 상업적 제3자','언론사·뉴스/API 사업자·기사 속 기업의 정정 부담과 평판 영향','분석 기능 편익 없음. 이용 여부와 무관한 이의 경로'),
('L3b 감독 기관','통제·결정 기록 확인 가능성; 불완전 기록으로 감독 방해 가능','직접 편익/피해 정량 확인 불가. 기록 누락은 IMPACT-10으로 연결'),
('L4 사회·환경','관점 다양성 손실 또는 이해 개선 확산; 환경 영향은 미식별','사회 순효과 미측정. 향후 자원 사용 측정 후 환경 영향 경로 재검토')])+'''

### 2.2 식별 방법

- 기획의 사용자·비이용자·운영자와 WF-01~06을 교차 검토. 오판, 정확한 판단 뒤 과잉 조치, 감독·정정 실패를 분리.
- 사용자 인터뷰·실제 사고 조사는 미수행. 피해의 인과 경로는 설계 시나리오이며 발생 사실이 아님.

### 2.3 전체 영향 등록

'''+table(['ID와 영향','종류','상세 검토'],[[a['id']+' '+a['name'],a['kind'],'선정' if a['detailed'] else '연결표 관리'] for a in IMPACTS])+'''

### 2.4 우선순위와 평가 경계

- 상세 5개 선정: IMPACT-01·02·03·08·10. 판단 손상, 신호의 역효과, 비이용자 피해, 감독 붕괴, 정정 불능을 함께 다룸.
- H/M/L 합성 등급: 피해 10개 모두 미산정. 빈도를 측정하지 않은 상태에서 상·중·하 분포를 제시하지 않음.
- 고영향 AI 해당 여부: 검토 중(OPEN-07). 법적 해당 영역·서비스 제공 방식 확인 후 판단 기록. 투자 관련이라는 이유만으로 확정하지 않음.
'''+page()+baseline()+'''
## 공통 평가 기준

- 심각도 정의 제안: 심각은 거래·평판·개인정보 등 되돌리기 어려운 결과, 보통은 정보 접근·시간·해석의 가역적 제한, 경미는 후속 판단 영향 없는 일시 불편.
- 발생가능성: 노출 건수 대비 발생 건수와 관찰 기간으로 측정. 높음/중간/낮음 경계는 예비 시험 후 독립 평가 전에 동결(OPEN-03).
- Basekit §4.4 매트릭스: 심각×낮음=중, 심각×중간/높음=상; 보통×낮음/중간/높음=하/중/상; 경미×낮음/중간/높음=하/하/중. 본 초안은 아직 발생가능성을 입력하지 않음.
- 예상 규모·기간: 이용자 수·거래 행동·노출 기간 자료 미확보로 산정 불가. ‘금전 손실 가능’은 클릭베이트가 손실을 유발했다는 관측 결과가 아님.
- 편익은 피해 등급과 상쇄하지 않음. 이해 개선이 있어도 정정 불능·무승인 공개를 허용하지 않음.
'''
for a in [a for a in IMPACTS if a['detailed']]:
 cs=list(dict.fromkeys(c for rid in a['risks'] for c in byid(RISKS,rid)['controls']))
 ts=[t for t in TESTS if any(t["id"] in byid(RISKS,rid)["tests"] for rid in a["risks"])]
 rights='정보에 접근하고 스스로 판단할 이익; '+('평판·명예 및 이의제기 이익' if a['id']=='IMPACT-03' else '개인정보 자기결정·동등한 접근과 구제 이익')
 s+=page()+f'''## 4 상세 영향 {a['id']}

**{a['name']}**

### 4.1 대상과 맥락

- 대상: {a['people']}. 단계: {a['wf']}.
- 관련 기본권·이익 검토: {rights}. 구체적 법적 침해 성립을 단정하지 않음.
- 선정 이유: {a['reason']}.

### 4.2 목표와 가정

- 목표: 아래 피해 경로를 억제하고 이용자의 근거 확인·거부·정정 선택권 유지.
- 가정: 근거에 접근 가능한 이용자와 검토자가 설명을 비판적으로 확인할 수 있음. 실제 이해·검토 여력은 미검증.

### 4.3 발생과 회복

- 경로: {a['path']}.
- 연계 위험: {', '.join(a['risks'])}. 담당 계층: 데이터·모델·운영·상호작용.
- 회복: {a['recovery']}.
- 오용: 신호를 투자 안전 인증·언론사 등급으로 재전달하거나 승인·철회 상태를 생략하는 사용을 예견 가능한 오용으로 검토.
- 분포: 투자 경험·본문 접근·기사 주제·문체별 차이를 조사. 불균형 여부와 규모는 미검증.

### 4.4 평가 근거

- {a['severity']}. 근거는 기획의 피해 경로와 회복 한계에 대한 설계 판단이며 실측 등급이 아님.
- 발생가능성 미검증 → 최종 중요도 미산정. 데이터·사용자·운영 시험 후 기준에 따라 갱신.

### 4.5 완화조치와 재평가

{bullets([c+' '+byid(CONTROLS,c)['name']+' / '+role(byid(CONTROLS,c)['owner']) for c in cs])}

- 기한: 해당 통제의 본선 시험 전. 완화 효과 미측정. 모델·기사 범위·화면·임계값 변경 또는 중대 오류 시 재평가.

### 4.6 수용과 중지

- 확인된 오류·승인 우회·상태 불일치는 개별 묶음 즉시 보류. 반복·범위 불명은 품질 책임자가 유형·연동처·전체 기능 중지.
- 원인·수정·재시험·정정 전파 확인 후 ROLE-01이 범위별 재개 승인. 미해결 위험은 자동 표시로 수용하지 않음.

### 4.7 시험과 증빙 계획

- 시험: {', '.join(t['id'] for t in ts)}.
- 예정 증빙: {', '.join(t['evidence'] for t in ts)}. 전부 미실행·미수집. 방법·실패 기준은 중앙 검증 계획에 동일 ID로 정의.
'''
s+=page()+'''## 5 공통 평가와 예선 종합

### 5.1 지표와 관찰

'''+table(['지표','정의','예정 시험'],[[x[0]+' '+x[1],x[2],x[3]] for x in KPI])+'''

### 5.2 방법과 도구

- 정적 데이터 점검, 독립 사람 판정, 화면 비교 실험, 오류·장애 주입 및 로그 대조를 구분하여 수행.
- 각각의 표본·분모·버전·조건·제외 사유를 수집. 작은 표본 또는 시뮬레이션은 실환경 피해율로 일반화하지 않음.

### 5.3 예선 계획의 결론

- 영향 12개와 상세 5개를 통제·시험 계획에 연결. 완화 효과·이해 개선·잔여 위험은 아직 입증되지 않음.
- 가장 강한 현재 근거는 최신 기획과 Basekit의 항목 대응. 서비스 효과를 입증하는 EVD는 없음.
- 본선 우선순위: 입력·보류·승인 우회 → 근거·오탐/미탐 → 정정 전파 → 사용자 편익과 검토 여력.

'''+appendix(1,[])
DOCS[1]=s
# BK02
s=common(2)+page()+'''## 2 위험관리 개요

### 2.1 식별과 범위

- 위험은 피해를 만드는 원인·사건·결과로 기록. 동일 피해에 여러 위험이 연결될 수 있음.
- 독립 위험 0개. 모든 위험은 IMPACT와 연결. 문서 내 발견은 실제 취약점·사고 발생을 의미하지 않음.

### 2.2 위험 등록부

'''+table(['위험','영향','담당'],[[r['id']+' '+r['name'],', '.join(r['impacts']),role(r['owner'])] for r in RISKS])+'''

### 2.3 상세 위험 선정

- 상세 대상: RISK-03·04·05·06·08·09·12. 오탐/생성 오류, 정정 실패, 성능 과대평가, 감독 실패 및 입력 권한 경계를 함께 검토.
- 나머지는 전체 등록부·통제·시험 연결 유지. 정량 등급과 잔여 위험 수용은 미승인.
- 수용 기준 초과 여부: 빈도·수용 한도 미정으로 수치 판정 불가. 명시적 통제 위반은 발생 1건이라도 허용하지 않는 설계 제안.
'''+page()+baseline()+'''
## 5.1 공통 수용 기준

- 고유 위험: BK01의 미산정 상태 상속. 여러 영향에 연결된 경우 확정된 평가 중 가장 중대한 결과를 우선 검토하고 차이를 기록.
- 발생가능성 기준 미확정 상태는 ‘낮음’이나 ‘수용’으로 바꾸지 않음. 잠정 심각도와 불확실성을 함께 유지.
- 수용 금지 조건: 무승인 공개·무권한 재개·없는 인용의 공개·철회 결과 재노출·금지 용도 사용·권한 없는 로그 열람.
- 통계적 오류 한도는 OPEN-03에서 독립 평가 전에 확정. 한도 미확정 또는 표본 부족이면 자동 표시 수용 불가.
- 잔여 위험 수용자는 ROLE-01. 피해 당사자의 구제 가능성, ROLE-05 의견, 시험 한계와 만료/재검토 시점을 기록한 뒤 범위별 결정.
- 원문 자체의 허위·외부 캡처 회수 불가·외부 API 오용의 완전 방지는 잔여 한계. 이를 고지하고 기능 범위를 제한.
'''
selected=[3,4,5,6,8,9,12]
for start in range(0,len(selected),2):
 s+=page()+'## 4 위험별 상세 계획\n\n'
 for n in selected[start:start+2]:
  r=RISKS[n-1]
  s+=f'''### {r['id']} {r['name']}

- **4.1 식별·시나리오:** {r['category']}. {r['path']}. 연결: {', '.join(r['impacts'])}.
- **4.2 목표·가정:** 이 경로의 미승인 공개와 지속 노출 억제. 통제가 정상 작동하고 담당자가 대응 가능하다는 가정은 미검증.
- **4.3 평가:** BK01 중요도 미산정 상속. 빈도·잔여 위험 미측정. 수용 여부는 검토 필요.
- **4.4 처리:** {r['treatment']}. {', '.join(r['controls'])}. 담당 {role(r['owner'])}; 완료 기한은 해당 시험 착수 전. 목표는 금지 동작 차단과 승인 범위 제한이며 위험 감소율 미측정.
- **4.5 권한·기록:** 담당자가 개별 오류를 보류하고 ROLE-01에 범위·근거 보고. 기사·모델·정책 버전, 사건 시각, 수행자·결정·후속 결과 저장.
- **4.6 중지·재개:** {r['stop']}. 통제 불능은 신호·설명 보류 및 이용 가능한 원문 제공. 수정·재시험·정정 반영 후 ROLE-01 승인으로만 재개.
- **4.7 시험·증빙 계획:** {', '.join(r['tests'])}. 대응 EVD는 중앙 연결표에서 조회. 현재 전부 미실행이며 결과 없음.

'''
s+=page()+'''## 나머지 위험의 처리 계획

'''+table(['위험과 시나리오','통제·담당','수용 제한'],[[r['id']+' '+r['path'],', '.join(r['controls'])+' / '+role(r['owner']),r['stop']] for i,r in enumerate(RISKS,1) if i not in selected])+'''

## 5.2 모니터링과 위험 검토

- 지표: 중앙 KPI-01~11 사용. 특히 오탐·미탐·설명 오류·검토 대기·정정 지연을 분리.
- 운영 이벤트별 검사: 승인, 기사 수정, 철회, 권한 변경, 로그 실패 때 확인. 본선 매 실험 배치 종료 후 담당자가 위험 등록부 갱신 여부 검토.
- 주 1회 팀 위험 검토 제안. 즉시 중지 조건은 주기까지 기다리지 않고 담당자 → 품질 책임자 → 뉴스 서비스 책임자 순으로 통보.
- 관련 팀 협의는 아직 미실시. API 사업자·원문 공급자·운영팀의 권리·상태·허용 범위 확인 결과를 기록할 계획.

## 5.3 구현 계획과 5.4 예선 결론

- 입력·출력·승인·버전·상태 전이 기록을 가진 프로토타입과 오류 주입 시험을 계획. 현재 구현 결과를 주장하지 않음.
- 오류 발견 → 중지 → 영향 확인 → 수정·검증 → 승인 → 재표시·실제 반영 확인을 시연 대상으로 선정.
- 위험 12개를 등록하고 통제 책임을 연결. 잔여 위험 수용·통계 임계값은 후속 의사결정으로 남음.

'''+appendix(2,[])
DOCS[2]=s
EXTRA={
3:'''## 4 세부 고지 설계

### 4.3 대상별 내용과 4.4 실제 문안

- 클릭베이트 의심: ‘클릭베이트 의심 · {검토 유형}. {제목과 본문 관계의 이유}. 근거와 조건 보기’. 유형·이유가 승인되지 않으면 표시하지 않음.
- 조건 확인 필요: ‘함께 확인할 조건이 있습니다. {조건과 근거}’. 조건의 근거·기사별 승인 확보 시 제공. 경계 라벨의 자동 치환 금지; 미해결 경계의 의심 신호 보류.
- 분석 보류: ‘현재 분석을 제공하지 않습니다. {본문 부족/검토 대기/버전 확인 필요}. 원문 확인’. 미승인 후보 신호는 숨김.
- 신호 미검출: ‘현재 기준에서 신호를 찾지 못했습니다. 기사 사실 여부와 투자 안전성을 확인한 결과는 아닙니다’. 상세 화면에서만 제공.
- 공통: ‘AI가 작성한 분석이며 오류가 있을 수 있습니다’. 기사 출처·분석 시점·원문 버전·검토 상태·오류 신고 경로 제공.
- 정정: 무엇을 언제 왜 수정·철회했는지 표시. 계정 없는 기사 당사자도 접근 가능한 이의 경로 계획.
- 노출 시점: 투자자 판단 이전에 한계·핵심 이유 제공, 상세 근거는 펼침. 정정은 상태 변경 시 갱신.

### 4.5 승인과 4.6 비공개 범위

- ROLE-05가 문안을 준비하고 ROLE-01이 품질·범위 일관성 승인. 초기 공개 및 운영 예외의 기사별 승인은 ROLE-02. 자동 표시는 별도 평가·팀장 전환 승인 범위와 공개 조건 충족 때만 허용.
- 개인 연락처·접근 키·보안 우회 세부·라이선스가 허용하지 않는 원문 전체는 공개하지 않음. 비공개 이유와 검토 요청 경로 표시.
- 모델 구조·원문을 무조건 모두 공개하는 것이 투명성이라는 전제 제외. 대상자가 결과에 이의를 제기할 근거는 제공.
- 법적 의무 주체·고영향 해당성은 OPEN-07. 해당성을 검토하지 않은 상태에서 의무 이행 완료로 표시하지 않음.

## 5 공통 고지 관리

- 고지 버전, 승인자, 적용일·적용 화면·관련 위험을 기록. 정책·모델 범위·공유 형식 변경 시 고지 재검토.
- 내부 시험 → 승인된 제한 공개를 계획. 본선에는 이용자가 본 화면 버전과 실제 반응을 함께 보관.
''',
4:'''## 4 데이터 기준과 처리 계획

### 4.3 출처와 권리

- DATA-01: 대회 제공 AI-Hub·Webis의 텍스트 자료. 실제 배포 파일·허용 사용·라이선스·반출 제한을 원천별 기록할 계획.
- 기존 finance_scope_audit 기록은 EC 범주만 대상으로 한 과거 점검. 주제 전체의 대표성·현재 파일 완전성을 확인한 자료가 아님.
- DATA-02: 허용된 기사 입력·원문 버전과 시험/운영 기록. 외부 실시간 수집·재배포는 권리와 대회 허용 범위 확인 전 실시하지 않음.

### 4.4 입력 경계

- 제목·유효 본문은 모델 입력. 출처·시간·버전은 최신성·계보·근거 연결용 메타데이터.
- 원천 라벨·가공 패턴·정답을 드러내는 필드·폴더명은 예측 입력에서 제외. 매체명 사용은 편향·대리변수 가능성을 검토한 뒤 결정.
- AI-Hub Part별 조립 규칙을 원천 설명과 표본으로 재확인. Part2의 문장 순서와 실제 가공 본문을 검증하고 원래 본문으로 무단 대체하지 않음.
- Webis의 사람 평가 강도를 모델 확신도로 사용하지 않음. 한국어 투자 기사 평가와 영어 자료 결과는 분리.

### 4.5 품질과 4.6 충실도

- DQ-01 완전성: 필수 제목·본문·버전 누락은 보류. 원문 정확성·문장 순서·라벨 의미를 표본과 규칙 검사로 확인.
- DQ-02 평가 무결성: 동결 세트와 개발 세트의 본문/근접 중복 그룹 교집합 0, 정답 필드 입력 노출 0을 목표로 설정.
- DF-01 목적 포괄: 종목·거시·정책·산업·기술·국제·환경과 표현 유형별 분포·기간·정상 반례 확인. 종목명 포함만으로 선정하지 않음.
- DF-02 라벨 적합성: 원천 라벨과 정의 v2.0 판정 별도 보존. 2명 이상이 모델 출력을 보지 않고 IG·SE·HCI를 독립 판정하고 조정 전 불일치·축별 일치도·조정 이유 기록.
- 판단 불가는 null, 단일 축 경계는 1로 보존. 0/1/2는 피해·확신 점수가 아님. 이진 변환 시 경계·판단 불가를 임의 병합하지 않고 목적·제외 건수·원래 라벨 보존.
- 라벨 기준 변경 시 적용 버전·재검토 대상·수정자·사유·시각 기록. 기존 AI-Hub·Webis 라벨 재현을 v2.0 기준 적합성으로 대체하지 않음.
- 최소 표본과 수용 기준은 OPEN-02/09. 부족 조건은 미검증으로 명시하고 자동 표시 범위에서 제외.

### 4.7 준비와 보호 및 분할

- 원천 해시 → 파서 버전 → 유효 제목/본문 → 정제·제외 사유 → 그룹 분할 → 동결 매니페스트 순으로 계보 유지.
- 문맥이 같은 기사 변형은 같은 그룹으로 배치. 내부 Calibration·개발 자료와 별도 평가 집합을 분리. 기준·모델·프롬프트·합격 기준 고정 후 평가하며 기존 공식 분할 결과와 별도 보고.
- 라벨 변경은 원천 라벨 보존·새 판정·판정자·사유 기록. 변형 데이터는 원문과 연결하고 허용 범위 확인.
- 참여자 시험 응답은 익명 ID로 관리. 연락처 분리·접근 제한·보관/삭제 정책은 수집 전 확정.

## 5 변경과 재검증

- 본문 조립·출처·라벨·분할·주제 범위 변경은 DQ/DF 재검사 및 MDL-01/02 재평가 요청.
- 원문 버전·로그 필드 변경은 OPS-01/03의 정정·권한·삭제 시험 재실행. 부족 데이터 문제를 모델 성능 주장으로 덮지 않음.
''',
5:'''## 4 모델 구성과 평가 설계

### 4.3 평가 데이터와 판단 기준

- MDL-01은 A.X 4.0 Light를 포함한 후보 탐지·설명 구성. 프롬프트·추론 설정·버전을 기록하고 결과에 결합. 다른 모델 추가는 필요·비용·허용 조건 확인 후 별도 버전으로 관리.
- 서비스 참조 판정: 정의 v2.0의 IG·SE·HCI별 0/1/2/null과 우선순위 결합. null 우선 판단 불가, 완전 판정 중 2 존재는 후보, 2 없이 1 존재는 경계, 모두 0은 신호 없음. 정상적 압축·강조·질문 반례 포함.
- 데이터셋 분류와 사용자 표시 기준의 성능을 분리. 독립 평가 분할과 분야별 표본은 DATA-01에 연결.
- 전체/분야/문체별 오탐·미탐, 설명의 인용·문맥 오류를 각각 측정. 보류 사례·불확정 라벨·제외 분모를 숨기지 않음.
- 분야별 오탐 차이의 수용 한도는 OPEN-03. 분야 차이를 즉시 사회 집단 차별로 동일시하지 않고 실제 영향 경로를 검토.

### 4.4 위험 신호와 판단 유보

- 직접 확률 신뢰도는 현재 사용 미정. 모델의 자기 평가 숫자·다른 모델과의 일치만으로 공개 승인하지 않음.
- 인용 존재·위치·버전과 의미·문맥 타당성을 구분. 검증된 자동 검사 범위 밖의 해석 충돌·경계는 사전 보류 후 사람 검토. 근거 미확보는 보완 전 미공개.
- 확률 신호를 도입하면 점수 구간의 실제 오류·분모·보정 결과를 보고. 대리 신호면 위험 구간에서 오류가 더 발생하는지 검증.
- 판정 수준 0/1/2, 자동 표시 허용 기준, 사람 검토 전환 조건은 별개. 세부 숫자·합격 기준 미확정.
- 내부 Calibration에서 후보를 설정하고 팀장이 별도 평가 전 고정. 평가 통과·팀장 전환 승인 후 허용 범위 자동 표시. 검토 부하·무작위 표본 검수·부작용·정정 작동도 확인.

### 4.5 실패와 대체 처리

- 긴 본문 잘림, 수치·시점·부정 표현, 다중 주장, 인용문, 본문 누락·기사 갱신을 경계 조건으로 시험.
- 기사 속 지시문은 분석 대상 데이터. 승인 도구·외부 전송 권한을 모델에 부여하지 않는 구성 계획.
- 입력·근거 부족이면 판단 불가로 보류 후 보완. 경계·해석 충돌은 지원 범위 내 검토; 미해결이면 의심 신호 보류. 확인된 조건은 해당 근거·기사별 승인 확보 후에만 안내. 지원 범위 밖은 팀장 범위 변경 전 미공개.

### 4.6 구성 승인과 4.7 신뢰성 시험

- 승인 구성: 모델·프롬프트·추론 설정·정의 기준·데이터 분할·표시 정책·임계값·지원/자동화 범위·화면/API 버전. 개별 공개 묶음의 승인과 구분.
- 금지 출력: 투자 추천·기사 진위 보증·언론사 등급. 생성 내용의 사실성은 원문 충실성 범위로 평가하며 원문 자체 진실을 보증하지 않음.
- 정확한 인용이어도 문맥 관련성·설명의 정당화·특정 대상에 대한 낙인 표현은 별도 평가.

## 5 공통 평가와 후속 조치

- 실패는 해당 MDL과 DATA/RISK/HO/OPS에 연결. 새로운 조건·모델·프롬프트·정책 변경은 영향 검토 후 재평가.
- 수용 기준 미확정 또는 표본 부족이면 ‘미평가/미입증’. 작동하는 코드·높은 평균 F1만으로 자동 표시 승인 불가.
''',
6:'''## 4 감독 통제의 상세 설계

### 4.3 방식과 전환

- 내부 Calibration: 제한된 기사 집합 전건 검수·오류 분석. 사람 간 독립 판정과 AI-Human 불일치를 분리.
- 초기 사용자 시험: 공개 결과 전건 사전 승인. 내부 검수와 별도 절차이며 자동 공개 금지.
- 운영 전환: 기준·모델·프롬프트·합격 기준을 고정한 별도 평가와 팀장 최종 승인 필요. 근거 품질·사용자 영향·검토 여력·정정 작동을 함께 확인.
- 승인 후 운영: 근거 명확·공개 조건 충족·자동화 승인 범위 내 자동 표시와 무작위 사후 표본 검수. 현재 실제 전환은 미승인·미검증.
- 경계·해석 충돌·자동화 범위 이탈은 공개 전 보류·사람 검토. 지원 범위 안만 개별 승인 가능. 범위 밖·입력/근거 부족은 개별 승인으로 우회 불가.
- 판단 번복: 승인 전 수정·기각, 승인 후 철회·정정 가능. 외부 캡처·이용자의 이미 완료된 투자 행동은 되돌릴 수 없음.

### 4.4 통제 지점과 필수 정보

- OCP-01 / WF-03~04: 초기 공개 전건·운영 예외의 사전 검토. 원문 전체·축별 판정·이유 코드·인용/위치·주변 문맥·연결 이유·기사/기준 버전을 보고 지원 범위 내 묶음 승인/수정/보류.
- OCP-02 / WF-06: 이미 자동 표시한 결과의 무작위 표본 감사와 신고·기사 변경 검토. 오류 확인 시 철회·정정·범위 중지 이관. 사후 감사를 사전 승인으로 기록하지 않음.
- 입력 단계의 형식 누락은 시스템 자동 보류로 처리. 모든 기사 입력을 사람이 먼저 읽도록 요구하지 않으며 예외·권리 쟁점은 담당자 이관.

### 4.5 트리거와 즉시 중지

- TRG-01 인용 불일치·본문/버전 누락: 시스템이 해당 묶음 보류, 검토 필요 사유 기록.
- TRG-02 단순 이의: 검토 요청. 신고만으로 자동 철회하지 않음. 확인된 오류는 즉시 묶음 철회.
- TRG-03 무승인 공개·무권한 재개·감독 우회·필수 로그 상실: 공개 기능 즉시 중지 후 ROLE-01 이관.
- TRG-04 대기/지연 한도 초과·대체자 부재: 해당 범위 보류. 운영 한도는 OPEN-04에서 확정.
- 동시 발생은 통제 상실·확인된 오류 보류를 우선. 단순 신고 처리보다 피해 전파 중지 우선.

### 4.6 권한과 대체 절차

- ROLE-02는 지원 범위 내 개별 승인·보류·수정·기각·철회. ROLE-01 팀장은 지원/자동화 범위 변경·운영 전환·유형/연동처/전체 중지·재개 최종 승인. ROLE-04는 기술 실행·확인, 정책 승인 불가.
- 검토자 부재는 지정 대체자로 이관. 대체자·역량 미확보 시 보류 유지. 이견·이해충돌은 다른 검토자, 해결 불가 시 ROLE-01 결정 기록.

### 4.7 형식적 승인 방지

- 전체 문맥 접근을 필수 제공. 일부 시험에서는 검토자가 원문 판단을 먼저 기록한 후 AI 결과 확인.
- AI 결과를 반박·수정할 이유 입력과 원문 근거 연결. 단순 클릭 횟수를 성실 검토 증거로 사용하지 않음.
- 검토자 사전 준비: 유형·반례·제외 범위·정정 절차 연습. 실제 역량은 고정 오류 세트 검토로 확인.
- 중대 오류 발견, 수정의 타당성, 필수 정보 접근, 처리 여력을 함께 측정. 높은 번복률 자체도 성공 기준 아님.

### 4.8 안전 상태와 재개

- 통제 불능 시 신호·설명 숨김, 가능한 원문 경로 유지. 개별→유형→연동처→전체 범위를 영향 확인에 따라 확대.
- 원인 확인→수정→회귀시험→정정 반영 확인→ROLE-01 승인→새 묶음 재표시. 보류/철회 상태는 승인 전에 즉시 전파.

## 5 감독의 정기 점검

- 운영 자동 표시 모집단에서 일부 무작위 추출. 모집단·기사/분석/승인 구성 버전·추출 시점·방법·담당·판정·조치를 기록. 사전 이관·신고 사례와 분모 분리.
- 검수 비율·주기·담당 실명·처리 목표·오류 한도는 OPEN-01/03/04에서 운영 전 확정. 새 오류·범위 이탈 발견 시 확인된 오류 묶음 보류, 팀장이 영향 범위에 따라 중지 단위 결정.
- 매 시험 배치에서 도달률·중대 오류 승인·이유·대기·중지/재개 이력 확인. 대기열 해소나 재생성만으로 재개하지 않음.
- 상태·정보·권한·로그 흐름은 11_PIPELINE과 동일. 검토가 불가능한 범위를 자동화로 우회하지 않음.
''',
7:'''## 4 운영 정책과 상태 전환

### 4.3 허용 기능과 보호

- 정상: 초기에는 개별 사전 승인, 운영 전환 후에는 자동화 승인 범위·공개 조건 또는 기사별 승인에 따라 최신 묶음 제공. 분석과 별개로 원문 경로 제공.
- 제한: 특정 유형·연동처·검토 범위의 신호·설명 보류. 정상 범위도 자동화 미승인 상태면 사람 승인 필요.
- 안전 상태: 후보·신호·설명 숨김, 보류 이유·원문 경로 안내. 원문 삭제 시 이용 불가 안내.
- 복구: 원인·수정·재시험·담당자 승인·실제 반영 확인. 현재 버전과 승인된 구성 일치 후 재표시.

### 4.4 지표와 보고

- MON-01 입력 분포·누락·주제별 오류·보류 변화: KPI-01~03과 데이터 기준선 비교. 확인된 오류 유형은 ROLE-03→ROLE-01 이관.
- MON-02 대기·지연·검토 도달과 무작위 검수: KPI-05/06/10/11. 사전/사후 검토 구분. 한도 초과·검수 불능은 ROLE-04 경보→ROLE-01 해당 범위 제한.
- MON-03 버전·철회·통제 위반: KPI-07/08. 이벤트 발생 즉시 검사하며 불일치·통제 상실은 묶음 숨김/기능 중지.
- 기준선·운영 한도·주기: OPEN-03/04 확정 필요. 미확정 값을 정상 판정에 사용하지 않음.

### 4.5 로그와 권한

- 최소 로그: 익명 사례 ID, 기사/본문 해시·시각, 모델·프롬프트·정의/정책 버전, 축별 판정·내부 라벨·공개 상태, 운영 단계, 기사별 승인 또는 자동화 승인 범위·조건 검사 근거, 사전/사후 검토 사유·역할·시각, 철회/전파 확인.
- 원문 전체·개인 연락처·관심 내역을 무조건 로그에 복사하지 않음. 필요한 근거는 권리·접근·보관 정책에 따라 별도 보관.
- 로그 미생성·무결성 실패 시 승인 증빙이 없는 결과를 공개하지 않음. 보관기간·삭제·접근권은 OPEN-08.

### 4.6 사고와 복구 및 롤백

- 기사 변경·삭제 이벤트로 이전 분석 무효화. 수신 순서가 뒤바뀌어도 낮은 버전·철회 버전이 부활하지 않도록 상태 검사.
- 연동 장애·상태 확인 불가·유효기간 만료 시 신호와 설명 함께 숨김. 수신 확인만으로 실제 화면 갱신을 완료 처리하지 않음.
- 오류 설명 잔존 시 신규 제공 보류와 기존 표시 중지 요청·확인 병행. 통제 불가능 연동처는 기능 범위에서 제외.
- 롤백은 이전 승인 구성 전체로 복원. 이전 구성 없거나 재시험 불충분하면 보류 유지. 기사 최신 버전을 과거로 되돌리는 것이 아님.
- 이용자 고지·구제는 TLD-02, 승인 권한은 HO-02에 연결. 사고 시 영향 범위·기간·임시 조치·미해결 한계 기록.

## 5 공통 운영과 변경 검토

- 매 실험 배치에서 감시·로깅·정정 상태 검사. 중대 이벤트는 즉시 대응, 팀 위험 검토는 주 1회 제안.
- 모델·데이터·정책·임계값·인프라 변경은 운영 적용 전 영향 검토와 해당 시험 재수행. 중앙 연결표와 승인 구성 버전 동시 갱신.
- 본선에서는 정상·제한·안전 상태·복구를 구분해 시연. 시뮬레이션 결과를 실제 서비스 운영 성공으로 기록하지 않음.
'''}
for bk in range(3,8):
 cs=[c for c in CONTROLS if c['bk']==bk];ids=[c['id'] for c in cs]
 s=common(bk)+page()+f'''## 2 {NAMES[bk]} 설계 개요

### 2.1 맥락과 2.2 등록부

'''+table(['항목','주요 위험','책임·단계'],[[c['id']+' '+c['name'],', '.join(r['id'] for r in RISKS if c['id'] in r['controls']),role(c['owner'])+' / '+c['wf']] for c in cs])+'''

### 2.3 상세 선정 이유

- 위 항목 모두 상세 설계 대상으로 선정. 서로 다른 목적·권한·실패 조건을 가진 최소 운영 단위로 구분.
- 다른 BK와 연결은 중앙 등록부에서 관리. 시험·역할·관찰 번호를 새로운 중앙 요구사항으로 무분별하게 늘리지 않음.

'''+baseline()
 for c in cs:
  s+=f'''\n### 4.1 및 4.2 {c['id']} {c['name']}

- 목적·예상 변화: {c['action']}
- 선정 근거·검증 관점: {c['verify']}
- 담당: {role(c['owner'])}. 관련 시험: {', '.join(c['tests'])}. 처리 기한: 시험 전 설계·승인, 실행 결과는 본선 기록.
- 가정·한계: 운영자/검토자와 연동 기능 가용성 미검증. 현재 구현 완료나 위험 감소 효과를 주장하지 않음.
'''
 # Split detailed design into coherent pages at subtopic boundaries.
 extra=EXTRA[bk]
 markers={3:'### 4.5 승인',4:'### 4.5 품질',5:'### 4.5 실패',6:'### 4.6 권한',7:'### 4.5 로그'}
 marker=markers[bk]
 a,b=extra.split(marker,1)
 s+=page()+a+page()+marker+b
 ts=[t for t in TESTS if t['bk']==bk]
 for start in range(0,len(ts),2):
  s+=page()+('## 4.9 시험 및 증빙 계획\n\n' if bk==6 else '## 시험 및 증빙 계획\n\n')
  s+='아래 성공 기준은 설계 제안이며 달성 결과가 아님. 실행 전 표본·환경·판정자·버전을 동결.\n\n'
  for t in ts[start:start+2]:
   s+=f'''### {t['id']} {t['name']}

- 대상: {', '.join(t['controls'])}. 담당: {role(t['owner'])}.
- 방법: {t['method']}
- 성공 기준: {t['success']}
- 실패·미결론: {t['failure']}
- 수집할 증빙: {t['evidence']} / {t['collect']}.
- 선행 조건: {t['dependency']}. 상태: 미실행·미수집, 결과 없음.

'''
 s+=page()+f'''## 본선 실행 기록 계획

### 6 실행 환경과 범위

- 계획 버전, 시험 기간, 하드웨어/소프트웨어, 데이터·모델·정책 버전, 표본 수와 선정 방식, 실제 역할, 제외 범위를 기록.
- 구현·시뮬레이션·미구현을 구분. 입력·예상 결과·실제 결과·판정·원시 증빙·해석을 분리.

### 7 실행과 요구사항 충족 평가

- 동일 {' / '.join(ids)} ID로 계획과 실행을 연결. 현재 Part B 결과는 미작성.
- 계획 성공 기준을 결과에 맞춰 낮추지 않음. 기준을 바꿔야 하면 변경 버전·사유를 남기고 새로운 독립 평가에서 확인.
- 결과 상태: 충족 / 부분 충족 / 미충족 / 미시험. 기준 미확정·표본 부족은 미시험 또는 미결론이며 충족 아님.

### 8 종합과 후속 조치

- 계획과 실제의 일치 여부는 변경이 없어도 기록. 실험 범위를 넘어 전체 AI 신뢰성을 주장하지 않음.
- 실패·새로운 데이터 한계는 중앙 IMPACT/RISK와 관련 DATA/MDL/HO/OPS로 전달. 중대한 변경은 CHG와 기준선 이력에 기록.
- Part C는 필요한 경우에만 원인·대안·재설계를 심화. 선택 파트 미작성으로 필수 실행 확인을 생략하지 않음.

'''+appendix(bk,ids)
 DOCS[bk]=s
for bk,s in DOCS.items():write(STEMS[bk]+'.md',s)
text=f'''# 본선 검증과 증빙 수집 계획

**모든 시험은 미실행. 아래 기준은 팀 검토용 설계 제안이며 측정 결과·대회 공통 정답 기준이 아님.**

## 1 실행 순서와 판단

1. OPEN-01/05/07/08 확인: 담당·허용 데이터·권리·참여자 보호 조건 결정.
2. DATA-01/02 입력·지원 유형·v2.0 독립 참조 판정 점검. 내부 Calibration/개발과 별도 평가 집합 분리.
3. 무승인 공개·보류·권한·정정 등 결정적 통제 시험을 먼저 수행.
4. Calibration으로 기준 후보·표본·오류 한도·검토량 설정. 기준·모델·프롬프트·합격 기준 동결 후 별도 평가에서 축별 판정·설명·분기 성능 확인.
5. 초기 사용자 시험 전건 사전 승인 하에 이해·부작용 비교. 사람 검토·정정·운영 장애 및 무작위 검수 시험. 미달 영역 자동화 제외.
6. 평가 통과 확인 후 팀장이 운영 전환·자동화 범위 승인. 운영에서 무작위 사후 검수·사전 예외 검토 수행. 수정·회귀시험·정정 확인과 팀장 승인 후 재개.

## 2 판정 규칙

- 무승인 공개 등 0건 기준은 피해 전파를 금지하는 통제 목표. 통과한 유한 시험에서 오류가 없었다는 뜻이며 실제 오류 확률이 0이라는 증명은 아님.
- 통계적 기준·표본 미확정은 ‘미평가’. 일부 성공 사례·전체 평균·데모 한 번으로 대체하지 않음.
- 사용자 시험의 95% 구간과 악화 허용폭 0은 초기 보수적 설계 제안. 예비 자료로 검정력·표본 규모를 검토하고 확증 시험 전에 동결. 표본 부족 결과는 탐색으로만 보고.
- 한도는 독립 평가 전에 고정. 같은 자료로 기준을 정하고 성능 향상을 입증했다고 주장하지 않음.
- 오류율은 건수·분모·주제·문체·보류/제외 건수·불확실성을 함께 기록. 분모 없는 퍼센트 금지.
- 참고 점수와 서비스 판단 분리: 데이터 라벨 재현, v2.0 판정, 근거 설명 품질, 이용자 이해, 감독/정정 작동은 각각 평가.
- 사람 간 독립 판정 일치도와 AI-Human 오류를 구분. null·단일 축 경계를 보존하며 제외·보류 사례를 분모에서 숨기지 않음.
- 사람의 공개 전 승인·공개 후 표본 감사·팀장 전환 승인은 별도 기록. 판정 기준, 자동 표시 기준, 사람 검토 전환 조건의 수치를 혼용하지 않음.
- 수정에 사용한 사례의 재실행은 회귀시험. 일반화 주장은 별도 평가로 확인. 정책 채택·문서 검사 통과는 자동 운영 승인이나 서비스 성능 증빙이 아님.

## 3 지표 정의

{table(['코드','지표','계산·관찰','주요 시험'],KPI)}

## 4 시험별 계획

'''
for t in TESTS:
 text+=f'''### {t['id']} {t['name']}

- 연결 통제: {', '.join(t['controls'])}. 책임: {role(t['owner'])}.
- 방법·조건: {t['method']}
- 성공: {t['success']}
- 실패·미결론: {t['failure']}
- 선행 조건: {t['dependency']}.
- 증빙 계획: {t['evidence']} / {t['collect']}.
- 상태: 미실행. 실제 결과 없음. 계획 기준이 구현되었는지도 아직 확인하지 않음.

'''
text+='''## 5 증빙 수집 계약

- 예정 폴더: evidence_planned/EVD-ID/. 실제 수집 전에는 빈 성공 보고서나 가짜 로그를 만들지 않음.
- 수집 필드: EVD ID, TEST ID, 계획 버전, 시작/종료 시각·시간대, 실행자·검토자, 데이터/모델/정책/화면 버전, 입력 선정·분모, 예상 동작, 원시 출력, 실제 결과, 판정, 한계, 파일 해시.
- 화면만으로 모델 성능을 입증하지 않음. 로그만으로 이용자 이해를 입증하지 않음. 각각 주장에 맞는 증빙 수집.
- 시뮬레이션·고의 삽입 오류·실환경을 명시. 공개용 산출물은 식별정보·권리 제한 원문을 가림 처리.
- 한 증빙 묶음이 여러 영향/통제를 지원할 수 있으나 각 주장과 연결 이유 기록. 원시 파일이 삭제/변경되면 증빙 색인과 판정 갱신.
- 결과 입력 후 중앙 연결표의 상태·본문·관련 계획 버전을 함께 갱신. 미실행을 충족으로 표시하지 않음.
'''
write('10_VALIDATION_PLAN.md',text)
write('13_SOURCE_INDEX.md',f'''# 출처와 기준 파일

기준일 {DATE}. 아래 해시는 이번 초안의 근거 파일을 고정하기 위한 기록이며 서비스 검증 증빙이 아님.

{table(['파일','SHA256'],[[x['path'],x['sha256']] for x in SOURCES])}

## 적용 위치

- 최신 기획서 §1~9: 2026-10-01 확정 정책·임시 목표·남은 결정.
- 클릭베이트 정의 v2.0 §8~13·19·22: 3축·라벨 결합·공개 근거·독립 판정·기준 변경. 원문 기준을 따르며 별도 신규 정의를 만들지 않음.
- BK01 §2~5: 전체 영향 등록·최소 3개 상세 선정·회복/선택권·등급·시험 계획.
- BK02 §2~5: 영향 연결 위험·등급 상속·수용/중지·잔여 위험·담당 권한.
- BK03 §4~5: 실제 고지 문안·이해도·접근성·이의·버전.
- BK04 §4~5: 출처·권리·입력 경계·DQ/DF·분할·계보·재검증.
- BK05 §4~5: 평가·신뢰도/대리 신호·보류·실패·제약·승인 구성.
- BK06 §4~5: 사전 승인·OCP·트리거·역할·자동화 편향·중지/재개·정기 점검.
- BK07 §4~5: 상태·감시·로그·사고·복구·롤백·변경.
- 대회 소개 PDF p10: 예선 BK01~02 산출물, BK03~07 계획, 흐름도. p29: 관련성·정확성·완전성·일관성·추적성·적응성·인간 감독 평가.
- 20260917 추가 공유: A.X 4.0 Light 및 제공 데이터 조건. 외부 API 사용 허용의 확정 근거로 확대하지 않음.
- finance_scope_audit_2026-09-20.json: EC 라벨 컨테이너 대상 과거 점검. 투자 뉴스 전체 포괄·현재 완전성·모델 성능 증거 아님.

## 사실과 제안의 경계

- 자료가 입증하는 사실: 제공 양식의 요구 항목, 현재 기획의 의도, 과거 점검의 명시적 범위.
- 이번 작성의 제안: 영향·위험·통제 분해, 담당 역할, 시험 설계, 0건 통제 목표와 사용자 비교 기준.
- 미확인: 실제 수요·피해 빈도·성과·데이터 충분성·검토 역량·법적 해당성·외부 연동 권리.
''')
# Native diagram assets: the source remains editable SVG; PNG is the requested process visualization.
FONT=str(args.font)
W,H=2400,1760
im=Image.new('RGB',(W,H),'white');draw=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/>']
import html
def lab(x,y,s,size=27,color='#172C3D'):
 lines=s.split('\n');font=ImageFont.truetype(FONT,size)
 draw.multiline_text((x,y),s,font=font,fill=color,anchor='mm',align='center',spacing=9)
 for i,line in enumerate(lines):
  yy=y+(i-(len(lines)-1)/2)*(size+9)+size*.34
  svg.append(f'<text x="{x}" y="{yy}" text-anchor="middle" font-family="Pretendard SemiBold" font-size="{size}" fill="{color}">{html.escape(line)}</text>')
def box(x,y,w,h,s,fill='#EAF1F7'):
 draw.rounded_rectangle((x,y,x+w,y+h),radius=15,fill=fill,outline='#AFBFCC',width=2)
 svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="15" fill="{fill}" stroke="#AFBFCC" stroke-width="2"/>');lab(x+w/2,y+h/2,s)
def arrow(points):
 draw.line(points,fill='#607B8E',width=4)
 x,y=points[-1];a=math.atan2(y-points[-2][1],x-points[-2][0]);tri=[(x,y),(x-17*math.cos(a-.4),y-17*math.sin(a-.4)),(x-17*math.cos(a+.4),y-17*math.sin(a+.4))];draw.polygon(tri,fill='#607B8E')
 svg.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in points)+'" fill="none" stroke="#607B8E" stroke-width="4"/>');svg.append('<polygon points="'+' '.join(f'{x},{y}' for x,y in tri)+'" fill="#607B8E"/>')
lab(1200,65,'투자 뉴스 판정과 공개 및 감독 흐름',46)
lab(1200,125,f'계획 v{VERSION}  ·  정의 v2.0  ·  구현·평가 미완료  ·  실제 자동 운영 미승인',28,'#506574')
box(80,190,2240,130,'내부 Calibration 전건 검수 → 기준 고정 → 별도 평가 → 팀장 운영 전환 승인\n초기 사용자 시험은 공개 결과 전건 사전 승인  /  아래 운영 경로는 전환 승인 후에만 허용','#EDF3FA')
box(80,400,600,150,'WF-01 입력·범위 확인\n제목·전체 본문·기사 버전·권리\nDATA-01/02')
box(900,400,600,150,'WF-02 판정·설명 후보\nIG·SE·HCI / 0·1·2·null\n내부 라벨은 공개 승인과 별개')
box(1720,400,600,150,'WF-03 공개 근거 검사\n제목 주장·인용/위치·연결 이유\n문맥·기사/기준 버전')
arrow([(680,475),(900,475)])
arrow([(1500,475),(1720,475)])
box(80,650,960,150,'분석 보류 · 신호와 설명 함께 미공개\n입력·근거 부족 / 버전 오류 / 지원 범위 밖\n보완·범위 재검토 후 재판정 · 원문 경로 유지','#FFF2DC')
arrow([(380,550),(380,650)])
arrow([(2020,550),(2020,590),(1010,590),(1010,650)])
lab(1370,566,'근거·버전 부적합',24)
box(1370,650,950,150,'WF-04 단계·승인 범위에 따라 분기\n지원 범위 안 + 공개 근거 확보\n검토 불능·상태 확인 실패는 해당 범위 보류')
arrow([(2220,550),(2220,650)])
lab(2100,622,'검사 통과',23)
arrow([(1845,800),(1845,870),(400,870),(400,950)])
arrow([(1845,870),(1200,870),(1200,950)])
arrow([(1845,870),(2000,870),(2000,950)])
box(80,950,640,170,'초기 사용자 시험\n공개 결과 전건 사전 검토\n지원 범위 내 기사별 묶음 승인\n미승인·미해결 → 보류','#FFF2DC')
box(880,950,640,170,'승인 후 운영 · 자동 표시\n근거·공개 조건 충족\n자동화 승인 범위 안\n경계·해석 충돌 없음','#E7F4EE')
box(1680,950,640,170,'승인 후 운영 · 사전 사람 검토\n경계·해석 충돌·자동화 범위 이탈\n지원 범위 내 개별 승인만 가능\n미해결 의심 신호 → 보류','#FFF2DC')
box(880,1210,640,140,'WF-05 이용자에게 묶음 표시\n신호·이유·근거·조건·검토 상태\n미검출은 정상·안전 인증 아님','#E7F4EE')
arrow([(400,1120),(400,1280),(880,1280)])
arrow([(1200,1120),(1200,1210)])
arrow([(2000,1120),(2000,1280),(1520,1280)])
lab(626,1240,'기사별 승인',24)
lab(1778,1240,'기사별 승인',24)
box(80,1440,2240,165,'WF-06 운영 자동 표시 결과의 무작위 사후 검수 · 신고 · 기사 변경 감지\n단순 신고: 검토 요청  /  확인된 오류·수정·삭제: 묶음 철회·버전 무효화\n중지 → 원인·영향 확인 → 수정·재시험 → 팀장 재개 승인 → 해당 단계 공개 조건 재확인·화면 정정')
arrow([(1200,1350),(1200,1440)])
lab(1200,1660,'사후 검수는 사전 승인을 대체하지 않음  ·  지원 범위 밖은 개별 승인 불가',28)
lab(1200,1710,'원문 진위 인증 · 매매 추천 · 자동 기사 차단·강등 제외  /  원문 삭제·권리 제한 시 이용 불가 안내',25,'#506574')
svg.append('</svg>');(P/'11_PIPELINE.svg').write_text('\n'.join(svg));im.save(P/'11_PIPELINE.png')
write('11_PIPELINE.md',f'''# 파이프라인과 상태 계약

기준 {DATE} · 등록부 v{VERSION} · 정의 v2.0 · 정책 설계이며 실제 자동 운영은 미승인

![예선 파이프라인](11_PIPELINE.png)

{table(['단계','작업'],WF)}

## 단계별 공개 조건

{table(['단계','처리','공개 조건'],STAGES)}

## 판정과 공개의 구분

{bullets([CRITERIA[k] for k in ['axes','levels','combination','evidence','publication']])}

## 경로별 동일 조건

{bullets(GATES)}

- WF-03 검사 통과만으로 공개 불가. WF-04에서 초기 전건 사전 승인 또는 운영의 승인 범위·공개 조건을 확인.
- 공개 상태: 클릭베이트 의심 / 조건 확인 필요 / 분석 보류 / 신호 미검출. 조건 안내는 근거·기사별 승인 확보 시 제공.
- WF-06 단순 신고는 검토 요청. 확인된 오류·기사 변경·철회·통제 상실은 영향 범위 보류/중지. 신고만으로 자동 철회하지 않음.
- ROLE-02는 지원 범위 내 기사별 결정. ROLE-01 팀장은 범위·운영 전환·중지·재개 최종 승인. ROLE-04는 기술 실행·정정 화면 확인.
- 무작위 사후 표본 검수는 운영 자동 표시 모집단에서 추출. 모집단·버전·시점·방법·담당·결과 기록. 비율·주기·한도는 OPEN-01/03/04 미확정.
- {BOUNDARY}
- {POLICY}
- 흐름도는 초기 사용자 시험과 승인 후 운영을 함께 나타낸 설계. 경로 존재는 실제 자동 운영 승인이나 구현 완료를 뜻하지 않음.
''')

# Generate seven readable Word views of the same registry-backed Markdown.
def inline(p,text):
 for n,part in enumerate(re.split(r'\*\*(.*?)\*\*',text)):
  r=p.add_run(part.replace('<br>','\n'));r.bold=bool(n%2)
def word(bk,md):
 d=Document();sec=d.sections[0]
 sec.page_width=Cm(21);sec.page_height=Cm(29.7)
 sec.top_margin=sec.bottom_margin=Cm(1.65);sec.left_margin=sec.right_margin=Cm(1.8)
 sec.footer_distance=Cm(.65)
 for name,size in [('Normal',10),('Title',20),('Heading 1',15),('Heading 2',12),('Heading 3',10.5),('List Bullet',10)]:
  st=d.styles[name];st.font.name='Pretendard SemiBold';st.font.size=Pt(size);st.font.color.rgb=RGBColor.from_string('000000')
  st.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Pretendard SemiBold')
  pf=st.paragraph_format;pf.space_after=Pt(4);pf.line_spacing=1.12
  if 'Heading' in name:pf.space_before=Pt(9);pf.keep_with_next=True
  if name=='List Bullet':pf.left_indent=Cm(.32);pf.first_line_indent=Cm(-.32)
 for st in d.styles:
  for border in list(st.element.iter(qn('w:pBdr'))):border.getparent().remove(border)
 d.core_properties.title=f'BK{bk:02} {NAMES[bk]} 예선 초안';d.core_properties.author='';d.core_properties.comments=''
 foot=sec.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT
 foot.add_run(f'BK{bk:02} · v{VERSION} · ')
 fld=OxmlElement('w:fldSimple');fld.set(qn('w:instr'),'PAGE');foot._p.append(fld)
 for r in foot.runs:r.font.size=Pt(8)
 lines=md.splitlines();i=0
 while i<len(lines):
  line=lines[i].strip();i+=1
  if not line:continue
  if line=='<!-- pagebreak -->':continue
  if line.startswith('|'):
   rows=[line]
   while i<len(lines) and lines[i].strip().startswith('|'):rows.append(lines[i].strip());i+=1
   cells=[[c.strip() for c in row.strip('|').split('|')] for row in rows if not re.match(r'^\|[\s:|\-]+\|$',row)]
   tb=d.add_table(rows=0,cols=len(cells[0]));tb.alignment=WD_TABLE_ALIGNMENT.CENTER;tb.autofit=False
   borders=OxmlElement('w:tblBorders')
   for side in ['top','left','bottom','right','insideH','insideV']:
    edge=OxmlElement('w:'+side);edge.set(qn('w:val'),'single');edge.set(qn('w:sz'),'4');edge.set(qn('w:color'),'D9D9D9');borders.append(edge)
   tb._tbl.tblPr.append(borders)
   widths={2:[5.0,12.4],3:[4.0,7.2,6.2],4:[2.6,4.7,5.6,4.5]}.get(len(cells[0]),[17.4/len(cells[0])]*len(cells[0]))
   for col,w in zip(tb.columns,widths):col.width=Cm(w)
   for ri,row in enumerate(cells):
    tr=tb.add_row()
    pr=tr._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
    if ri==0:pr.append(OxmlElement('w:tblHeader'))
    for ci,txt in enumerate(row):
     c=tr.cells[ci];c.width=Cm(widths[ci]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
     p=c.paragraphs[0];p.paragraph_format.space_after=Pt(3);p.paragraph_format.space_before=Pt(3);p.paragraph_format.line_spacing=1.08
     inline(p,txt)
     for r in p.runs:r.font.size=Pt(9);r.bold=ri==0
     tcpr=c._tc.get_or_add_tcPr();m=OxmlElement('w:tcMar')
     for side,val in [('top','65'),('bottom','65'),('left','95'),('right','95')]:
      el=OxmlElement('w:'+side);el.set(qn('w:w'),val);el.set(qn('w:type'),'dxa');m.append(el)
     tcpr.append(m);shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'DFEAF2' if ri==0 else ('F5F8FA' if ri%2 else 'FFFFFF'));tcpr.append(shade)
   d.add_paragraph().paragraph_format.space_after=Pt(0);continue
  if line.startswith('# '):p=d.add_paragraph(style='Title');inline(p,line[2:])
  elif line.startswith('### '):p=d.add_paragraph(style='Heading 2');inline(p,line[4:])
  elif line.startswith('## '):p=d.add_paragraph(style='Heading 1');inline(p,line[3:])
  elif line.startswith('- '):p=d.add_paragraph(style='List Bullet');inline(p,line[2:])
  else:p=d.add_paragraph();inline(p,line)
  if bk==3 and line.startswith('## 부록'):p.paragraph_format.page_break_before=True
 d.save(P/(STEMS[bk]+'.docx'))
for bk,md in DOCS.items():word(bk,md)

# Regeneration invalidates the old visual QA record.
(P/'_work/final_document_qa.json').write_text(json.dumps({'version':VERSION,'status':'pending current render and visual review'},ensure_ascii=False,indent=2))

# Structural checks validate the draft package, never service performance.
checks=[]
def check(label,cond):
 checks.append((label,'통과' if cond else '실패'))
 if not cond:raise AssertionError(label)
for label,items in [('영향',IMPACTS),('위험',RISKS),('통제',CONTROLS),('시험',TESTS)]:check(label+' ID 중복 없음',len({x['id'] for x in items})==len(items))
check('전체 영향 등록 및 상세 검토 3개 이상',len(IMPACTS)==12 and sum(x['detailed'] for x in IMPACTS)>=3)
check('영향에서 위험 참조 해소',all(set(a['risks'])<={r['id'] for r in RISKS} for a in IMPACTS))
check('위험별 영향·통제·시험 연결 존재',all(r['impacts'] and r['controls'] and r['tests'] for r in RISKS))
check('위험과 영향 양방향 참조 일치',all((r['id'] in a['risks'])==(a['id'] in r['impacts']) for r in RISKS for a in IMPACTS))
check('모든 통제에 시험 연결',all(c['tests'] for c in CONTROLS))
check('위험·시험의 통제 참조 해소',all(set(x['controls'])<={c['id'] for c in CONTROLS} for x in RISKS+TESTS))
check('시험별 고유 예정 증빙과 미실행 상태',len({t['evidence'] for t in TESTS})==len(TESTS) and all(t['result'] is None and t['status']=='미실행' for t in TESTS))
check('증빙 결과 폴더 미생성',not (P/'evidence_planned').exists())
check('7개 문서 공통 서비스 범위·제외·승인 조건 일치',all(SCOPE in s and BOUNDARY in s and POLICY in s for s in DOCS.values()))
check('영역별 통제가 담당 문서에 존재',all(c['id'] in DOCS[c['bk']] for c in CONTROLS))
check('모든 시험 방법·성공·실패 기준이 해당 문서에 존재',all(all(t[k] in DOCS[t['bk']] for k in ['id','method','success','failure','evidence']) for t in TESTS))
check('현재 기획·정의 기준 해시 및 Basekit·안내·과거 감사 원본 유지',all(hashlib.sha256((ROOT/s['path']).read_bytes()).hexdigest()==s['sha256'] for s in SOURCES))
check('정의 v2.0 기준과 null 우선 규칙 공유',CRITERIA['version']=='2.0' and all(CRITERIA['combination'] in text for text in DOCS.values()))
check('운영 전환은 미승인이고 4단계 정책 존재',len(STAGES)==4 and '현재 자동 운영은 미승인' in POLICY)
check('기획과 정의 모두 출처 등록',{'docs/INVESTMENT_NEWS_SERVICE_PLAN.md',CRITERIA['source']} <= {x['path'] for x in SOURCES})
check('위험의 직접 시험마다 관련 통제 존재',all(set(r['controls']) & set(byid(TESTS,tid)['controls']) for r in RISKS for tid in r['tests']))
check('단계별 핵심 시험 정의 유지',all('TEST-'+tid in {t['id'] for t in TESTS} for tid in ['04-02','05-03','06-01','06-02','07-01']))
(P/'_work/structural_checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
write('12_CONSISTENCY_REVIEW.md',f'''# 예선 제출물 일관성 점검

**범위·권한·조건·연결 구조의 내부 점검 완료. 공식 제출 적합성 및 서비스 안전성 판정은 미완료.**

## 1 구조 점검

{table(['점검','결과'],checks)}

## 2 문서와 흐름도 의미 점검

{table(['계약','문서와 흐름도 적용','판정'],[
('대상·목적','광범위한 투자 관련 뉴스의 신호+근거 설명; 진위·매매 추천·자동 차단 제외','일치'),
('공개 승인','초기 사용자 공개 전건 사전 승인. 운영은 별도 평가·팀장 승인 범위와 공개 조건 충족 후 자동 표시','일치'),
('보류','입력·인용·문맥·버전·감독 조건 부적합 시 신호와 설명 숨김; 원문 경로 유지','일치'),
('신고·정정','단순 신고는 검토 요청; 확인된 오류·기사 변경은 철회·버전 무효화','일치'),
('중지·재개','검토자 개별 조치, 품질 책임자 범위 중지·재개, 운영 담당 기술 실행','일치'),
('단계·범위','내부 전건 검수, 초기 전건 사전 승인, 운영 자동 표시·사후 표본 검수. 지원 범위 밖 미공개; 실제 전환 미승인','일치'),
('판정·공개 분리','v2.0 null 우선·단일 축 경계 보존, 공개 근거 필수, 경계 자동 치환 금지','일치'),
('증빙','시험 16개 모두 계획; 실제 결과·위험 감소 달성률·사용자 효과 없음','일치')])}

## 3 점검 과정에서 반영한 수정

- 2026-10-01 기획서와 정의 v2.0을 기준으로 단계·판정·공개·권한·시험·흐름도 동기화. CHG-20261001-01.
- 지원/자동화 범위 분리, 무작위 사후 검수 추가, 기획서·정의 해시 갱신. 다른 원본 해시는 보존.
- EC 분야 과거 감사로 광범위한 투자 뉴스 포괄성을 주장하지 않도록 DATA-01과 OPEN-02/09에 반영.
- 기사 안의 지시문이 모델 권한을 침범하는 위험 RISK-12 추가. 발생 사실이 아닌 시험할 위협 가정.
- 오탐뿐 아니라 올바른 탐지 뒤의 차단·강등도 IMPACT-04/RISK-07로 등록.
- 검토자 과부하, 기사 버전·정정 지연을 영향평가와 중지 조건까지 역연결.
- 편익 가설을 별도 영향으로 등록하고 신호의 추가 편익을 설명만 제공하는 조건과 비교.

## 4 남은 제출 전 결정

- OPEN-01~09를 책임자가 검토. 역할 실명, 데이터·라벨, 기준 수치, 운영 한도, 외부 데이터 허용, 공식 매트릭스, 권리·법적 해당성, 개인정보 계획은 미확정.
- 원본 Basekit의 내용 구조를 참조한 별도 초안. 최종 양식·파일명·업로드 규칙은 공식 공지로 확인 필요.
- 문서 배치 검사는 별도 렌더 확인 기록 참조. 이는 모델·사용자·운영 시험 결과가 아님.
- 제출·배포·실제 증빙 생성은 수행하지 않음.
''')
write('README.md',f'''# 예선 준비 패키지 v{VERSION}

**중앙 연결표를 기준으로 BK01~07 초안과 본선 검증 계획 작성. 실제 시험과 증빙 수집은 아직 수행하지 않음.**

- 등록: 영향 12개(피해 10개, 편익 가설 2개), 위험 12개, 통제 13개, 시험·예정 증빙 각 16개.
- 상세 검토: 오해·과잉 확신, 정상 기사 회피, 평판 피해, 검토자 과부하, 정정 실패의 5개 영향.
- 기준: 2026-10-01 기획서와 클릭베이트 정의 v2.0. 폴더명 preliminary_v0.1은 기존 링크 호환을 위해 유지하며 문서·등록부 버전은 v0.2.
- 공개 원칙: 내부 전건 검수 → 초기 사용자 공개 전건 사전 승인 → 기준 고정·별도 평가·팀장 전환 승인 → 승인 범위 자동 표시·무작위 사후 검수.
- 경계·해석 충돌은 사전 보류·사람 검토. 입력·근거 미확보는 보완 전, 지원 범위 밖은 팀장 범위 변경 전 미공개. 원문 경로 유지.
- 정책 확정은 실제 자동 운영 개시가 아님. 임계값·검수 비율/주기·실명·지원 유형·실행 증빙은 후속 확정·검증 대상.

## 읽는 순서

1. [기획서와 Basekit 대응표](01_BASEKIT_MAPPING.md): 기존 내용, 추가 결정, 추가 검증.
2. [중앙 연결표](02_TRACEABILITY.md): 전체 영향, 선정 이유, 영향→위험→통제→시험→증빙 계획.
3. BK01 영향평가·BK02 위험관리: 피해 경로, 평가 근거, 역할, 수용·중지 조건.
4. BK03~07: 투명성·데이터·모델·인간 감독·운영의 통제와 실행 계획.
5. [본선 검증 계획](10_VALIDATION_PLAN.md), [파이프라인](11_PIPELINE.md), [일관성 점검](12_CONSISTENCY_REVIEW.md).

## 7개 문서

'''+table(['문서','Markdown','Word'],[[f'BK{i:02} {NAMES[i]}',f'[{STEMS[i]}.md]({STEMS[i]}.md)',f'[{STEMS[i]}.docx]({STEMS[i]}.docx)'] for i in range(1,8)])+'''

## 지금 결정할 것

- 역할별 실명·대체자 지정.
- 제공 데이터에서 목적 관련 주제·표현·라벨의 적합성 감사.
- 독립 평가 전 표본 수·오류 한도·검토 및 정정 시간 기준 동결.
- 외부 API·변형 데이터·사용자 시험 허용 범위와 공식 연결 규칙 확인.
- 권리·개인정보·연동 화면 통제 가능성 확인.

## 유지관리

- 중앙 데이터: [02_registry.json](02_registry.json). 이후 변경은 이 파일을 먼저 갱신하고 연결표·영역 문서를 재생성.
- 생성기: [tools/build_basekit.py](../../tools/build_basekit.py). 중앙 등록부를 읽어 문서·Word·흐름도 재생성. 설명 문구 변경은 해당 영역 템플릿도 갱신. 이전 기본값을 새로 만드는 경로는 제거.
- 변경 기록: CHG-20261001-01. 이전 파일은 Git 외부 로컬 백업에 보존. [저장소 관리](../REPOSITORY_GUIDE.md) 참조.
- 새 위험·한계 발견 시 영향·위험 등록 → 통제·시험 연결 → 담당 BK → 흐름도 → 일관성 점검 순서로 갱신.
- 근거 파일과 해시: [출처 목록](13_SOURCE_INDEX.md). 기존 기획서와 원본 Basekit 보존.
- Basekit Part A 항목에 대응하는 별도 초안이며 공식 원본 양식을 직접 채운 파일은 아님. 최종 제출 형식과 공식 규칙 적합성은 미확인.
- `_work`는 Git에서 제외한 임시 렌더·실행 기록. 공유 검사 기록은 [docs/evidence](../evidence/README.md), 재현 도구는 [tools](../../tools/README.md)에서 관리. 서비스 시험 결과와 구분.
''')
print(json.dumps({'docx':7,'impacts':len(IMPACTS),'detailed':sum(a['detailed'] for a in IMPACTS),'risks':len(RISKS),'controls':len(CONTROLS),'tests':len(TESTS),'structural_checks':len(checks)},ensure_ascii=False))
# Preserve direct risk-test edges in the central readable view; avoid cross-product implications.
edge_rows=[]
for r in RISKS:
 for tid in r['tests']:
  t=byid(TESTS,tid)
  controls=[c for c in r['controls'] if c in t['controls']]
  assert controls,(r['id'],tid)
  edge_rows.append([', '.join(r['impacts']),r['id'],', '.join(controls),tid,t['evidence']])
with (P/'02_TRACEABILITY.md').open('a') as f:
 f.write('\n## 8 직접 연결 상세\n\n영향별 요약은 연결의 합집합. 아래 행은 해당 위험을 실제로 확인할 통제·시험·예정 증빙의 직접 연결이며, 요약 표의 모든 항목 간 연결을 뜻하지 않음.\n\n'+table(['영향','위험','해당 통제','직접 시험','예정 증빙'],edge_rows)+'\n')
