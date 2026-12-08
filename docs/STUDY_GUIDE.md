# CodexBench 8주 스터디 가이드

> **프로젝트** Adaptive Agent Harness (AAH) · 그래프 기반 실패 복구와 동적 컨텍스트 최적화  
> **대상** 잇츠 스터디 5기 「Codex 기반 AI 코딩 에이전트 구축」 팀원  
> **운영안** 8주 · 개인 실습과 팀 모임 4회 · 선택 리허설 1회

## 0. 이 문서의 사용법

매주 아래의 실습과 체크포인트를 먼저 확인하고, 필요한 절만 읽는다. 팀원별로 **핵심 개념 3줄, CodexBench에 적용할 점 1개, 실행 또는 관찰 기록 1개**를 남긴다.

- **P0 · 필수** Codex 실행 관측, 공개 검사와 독립 판정, A–E 비교, DCC, 그래프 기반 진단, 복구 루프, 결과 재현.
- **P1 · 권장** 공통 실패 체크포인트 실습, SWE-bench 사례 비교, 선행연구 1편 검토.
- **P2 · 필요 시** AST·그래프 자료구조 심화, 구성 요소 제거 실험 설계 검토.

주차 순서는 **학습 계획**이다. 저장소에는 S0–S5 단계별 기록과 Main Emergency v2의 40슬롯 실행·판정 기록이 있다. 실습은 공개 데이터, 기록된 Replay, 합성 과제로 진행할 수 있다. 실제 Codex 실행은 승인된 환경과 예산을 확보했을 때 별도로 진행한다. 스터디 실습의 결과와 메모에는 `합성`, `기존 실환경 기록`, `공개 데이터 재계산` 중 해당 출처를 적는다. [프로젝트 현황](../README.md#연구-진행-상태) · [실행·확인 가이드](submission/JUDGE_GUIDE.md)

## 1. 참고 자료 (우선순위 순)

| 우선순위 | 자료 | 핵심적으로 볼 것 | 우리 실습에 적용할 점 |
| --- | --- | --- | --- |
| ① P0 | [프로젝트 README](../README.md), [OpenAI Harness Engineering](https://openai.com/index/harness-engineering/) | 하네스가 Codex에 제공하는 실행 환경, 검증, 피드백 | 모델 주변의 구성 요소를 실행기·검사·증거·복구로 나눠 표시한다. |
| ② P0 | [Codex 비대화형 실행](https://learn.chatgpt.com/docs/non-interactive-mode), [Codex AGENTS.md 가이드](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [개발 지침](../AGENTS.md) | `codex exec`의 JSONL 이벤트와 지침 적용 범위 | 관측 가능한 실행 정보를 찾고, AAH 개발 지침과 과제에 적용할 승인 지침의 경계를 그린다. |
| ③ P0 | [시스템 아키텍처](design/SYSTEM_ARCHITECTURE.md), [S1 검증](reports/S1_VERIFICATION.md), [S4 검증](reports/S4_VERIFICATION.md) | 실행 상태, 증거 원장, 복구 예약·전달, 종료 및 평가 | DEV-01의 첫 턴과 복구 턴을 실행 기록에 대응시킨다. |
| ④ P0 | [실험 설계](evaluation/EXPERIMENT_DESIGN.md) §4, [벤치마크 명세](evaluation/BENCHMARK_SPEC.md), [평가 프로토콜](evaluation/EVALUATION_PROTOCOL.md) | A–E 조건, 과제와 공개 검사, 독립 판정, 계측·분석 | 조건별로 달라지는 정책과 공통 입력을 표로 확인한다. |
| ⑤ P0 | [방법론](research/METHODOLOGY.md), [S2 검증](reports/S2_VERIFICATION.md), [S3 검증](reports/S3_VERIFICATION.md) | DCC 후보의 출처·유효성·선택, 그래프 연결·제한 탐색·전략 | 실제 패키지의 선택 이유와 특정 코드 후보의 연결 근거를 각각 설명한다. |
| ⑥ P0 | [S5 Pilot 기록](reports/S5_PILOT_PREPARATION.md), [결과 분석](reports/RESULTS_ANALYSIS.md) §2.4–2.5, [실행·확인 가이드](submission/JUDGE_GUIDE.md) | Pilot과 Main, v1 무효 처리, v2 결과 및 공개 재현 | 결과표를 재계산하고 관찰 결과·해석·미측정을 구분한다. |
| ⑦ P1 | [SWE-bench FAQ](https://www.swebench.com/SWE-bench/faq/), [선행연구 분석](research/LITERATURE_REVIEW.md) | 과제→패치→테스트 평가 흐름, AAH와 유사한 개입 방식 | SWE-bench의 평가 구조를 AAH 자체 Python 과제에 대응시키고 선행연구 1편과 비교한다. |
| ⑧ P2 | [Python AST](https://docs.python.org/3/library/ast.html), [NetworkX MultiDiGraph](https://networkx.org/documentation/stable/reference/classes/multidigraph.html) | 정적 구문 트리, 방향이 있고 복수 엣지를 허용하는 그래프 | 함수 호출과 테스트 연결이 저장소 그래프에 어떻게 표현되는지 찾아본다. |

## 2. 8주 학습 계획

명령은 저장소 루트에서 실행한다. 아래 예시는 **Windows PowerShell** 기준이다. 합성 실습은 Python 3.11 이상과 프로젝트 의존성인 `networkx`가 필요하다. `pytest`가 준비되어 있으면 관련 테스트도 실행할 수 있다. 공개 대시보드 확인은 브라우저에서, 7주 차 공개 분석 검증은 Python 표준 라이브러리와 저장소 코드로 수행할 수 있다. 명령을 실행할 PowerShell에서 다음을 먼저 설정한다.

```powershell
$env:PYTHONPATH = "src;."
$studyOutput = Join-Path 'results' ('study-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
```

### 1주 차 — 코딩 에이전트의 실패와 연구 질문 이해

**읽을 자료** ① README의 프로젝트 소개·아키텍처, OpenAI Harness Engineering · [연구 제안서](research/RESEARCH_PROPOSAL.md)의 연구 질문

**학습 목표** 단일 Codex가 Python 버그를 수정하는 과정에서 AAH가 무엇을 관측하고 어디서 개입하는지 설명한다.

1. [DEV-01 과제 명세](../benchmarks/smoke/DEV-01/task.json)와 [공개 검사 정의](../benchmarks/smoke/DEV-01/public.json)를 읽고 `요청 → 작업 사본 → 수정 → 공개 검사 → 최종 패치 → 독립 판정`을 그린다.
2. 예시 실패 하나를 골라 어떤 증거로 실패를 관측할지, 어떤 정보를 다시 주면 도움이 될지, 그 효과를 어떤 지표로 볼지 적는다.

**체크포인트** 실행 흐름도 1장과 연구 질문 1개. 흐름도에서 공개 검사와 독립 판정의 위치를 짚을 수 있어야 한다.

### 2주 차 — Codex 런타임, 공개 증거와 독립 평가

**읽을 자료** ② JSONL과 지침 적용 범위 · ③ S1 검증 · [S0 검증](reports/S0_VERIFICATION.md)의 실제 실행·격리 판정

**학습 목표** 실행 이벤트, 공개 검사, 종료 이유, 최종 평가가 제공하는 정보를 구분한다.

1. [저장된 Codex JSONL fixture](../tests/fixtures/runtime/codex-exec-0.166.jsonl)에서 턴 시작·완료, 명령 이벤트, 사용량을 찾아 어떤 값이 관측됐는지 표시한다.
2. 아래에서 DEV-01 합성 A를 실행한다. 출력된 실행 ID로 `report.json`, `evidence.jsonl`, `checks.jsonl`을 대조한다. 원본 저장소, 격리된 작업공간, 독립 평가 환경 사이에 어떤 정보가 전달되는지 그린다.

```powershell
python -m benchmarks.smoke.s1 --condition A --output-dir $studyOutput
```

**체크포인트** 이벤트 해석표 1장. 각 행에 출처, 관측 값, 그 값으로 판단할 수 있는 내용을 적는다.

### 3주 차 — A–E 비교군과 실패 감지

**읽을 자료** ④ 실험 설계 §4 · ⑤ 방법론의 T1–T5 · ③ S4 검증의 합성 비교

**학습 목표** B–E가 감지 규칙과 개입 기회를 공유한다는 점을 이해하고, 정책 효과를 비교할 쌍을 고른다.

| 조건 | 최초 보조 정보 | 개입 시 진단·전략 | 복구 보조 정보 |
| --- | --- | --- | --- |
| A · Vanilla | 없음 | 외부 개입 없음 | 없음 |
| B · Flat Retry | DEFAULT | 평면 증거 · 일반 재시도 | DEFAULT |
| C · Context-only | DCC | 평면 증거 · 일반 재시도 | DCC |
| D · Graph-only | DEFAULT | 그래프 진단 · 유형별 전략 | DEFAULT |
| E · Adaptive Harness | DCC | 그래프 진단 · 유형별 전략 | DCC |

1. A와 B의 차이, B–C와 B–D가 각각 어떤 추가 정책을 비교하는지 표시한다. 같은 최초 입력에서 B/D와 C/E의 보조 패키지가 각각 같아야 하는 이유를 설명한다.
2. 공개 검사 이력에 `첫 실패`, `같은 실패 반복(T1)`, `기존 통과가 실패로 바뀐 회귀(T3)`, `완료 선언 후 필수 검사 실패(T4)`의 사례를 만든다. T2(탐색 정체)와 T5(UNKNOWN/INFRA)는 어떤 증거로 구분하는지 함께 정리한다.
3. 아래 테스트로 조건별 호출과 최초 입력 동등성을 확인한다.

```powershell
python -m pytest tests/integration/test_s4_experiment.py -q -k five_conditions
```

**체크포인트** A–E 비교표와 트리거 판정표. 각 트리거에 필요한 관측과 판단 보류의 조건을 기록한다.

### 4주 차 — DCC의 보조 컨텍스트 선택

**읽을 자료** ⑤ 방법론의 DCC 절 · [기술 명세](design/TECHNICAL_SPEC.md) §10 · S2 검증의 후보 수집과 비교

**학습 목표** DCC가 초기·복구 턴에서 보조 정보를 구성하는 방식과 사용자 요청·필수 지침을 유지하는 이유를 이해한다.

1. 같은 DEV-01을 B와 C로 실행한다. `context.jsonl`에서 선택·제외 항목, 출처, 추정 토큰, 초기·복구 패키지 크기를 대조한다.
2. 오래된 근거, 중복 근거, 현재 실패와 관련된 근거를 하나씩 놓고 각 항목의 처리를 예측한다. 테스트에서 중복 병합과 필수 근거가 상한을 넘는 경우를 확인한다.

```powershell
python -m benchmarks.smoke.s1 --condition B --output-dir $studyOutput
python -m benchmarks.smoke.s1 --condition C --output-dir $studyOutput
python -m pytest tests/integration/test_s2_context.py -q
```

**체크포인트** B/C 컨텍스트 비교표. 합성 DEV-01에서 두 패키지 크기가 같은 이유를 설명하고, 추정 토큰과 실측 모델 사용량을 구별한다.

### 5주 차 — 코드·실행 그래프와 복구 전략

**읽을 자료** ⑤ 방법론 §8, S3 검증 · [대시보드 그래프 실습 안내](submission/JUDGE_GUIDE.md#0-웹으로-보기) · 필요 시 ⑧

**학습 목표** Repository Graph의 코드 관계와 Execution Graph의 관측을 교차 연결하고, 탐색 근거에 따라 복구 전략을 선택하는 과정을 추적한다.

1. S3 반복 실패 시나리오를 재현한다. `interventions.jsonl`의 진단 추적 ID에서 `graphs/`의 기록으로 이동해 공개 실패에서 테스트와 `labels.py`의 `label`까지 이어지는 엣지를 확인한다.
2. 대시보드에서 `S3 합성 · RELOCALIZE`와 `AAH-D04 · E`의 실환경 기록을 비교한다. 후자의 교차 연결과 진단 후보가 0개였을 때 `GENERIC_RETRY`를 선택한 흐름을 찾는다.

```powershell
python -m benchmarks.smoke.s3 --scenario repeat --output-dir $studyOutput
```

**체크포인트** 복구 추적 사례 2건. 각 사례에 `실패 증거 → 연결 근거 → 후보 → 전략 → 후속 관측`을 작성하고, 연결이 뒷받침하는 범위와 남은 불확실성을 표시한다.

### 6주 차 — A–E 통합 실행과 제한된 복구 루프

**읽을 자료** ③ S4 검증의 통합·체크포인트 · ④ 실험 설계의 공통 실패 체크포인트와 평가 절차

**학습 목표** 개입의 선택·예약·전달·재관측을 추적하고, 여러 조건을 동일한 실패 상태에서 비교하는 방법을 설명한다.

1. A–E 합성 실험의 `summary.json`에서 조건별 최초 턴 수, 복구 턴 수, 마지막 공개 검사, 독립 판정을 비교한다. 공개 검사 실패 후 B–E가 후속 턴을 받은 근거를 찾는다.
2. **권장 실습.** 체크포인트 명령을 실행하고 `source-plan.json`과 `branch-plan.json`을 비교한다. 공통 스냅샷·이력·잔여 예산에서 B–E가 `NEW_SESSION`으로 복구를 시작하는지, 최초 턴 비용이 한 번만 배정되는지 확인한다.

```powershell
python -m benchmarks.smoke.s4 --output-dir $studyOutput
python -m benchmarks.smoke.s4 --checkpoint --output-dir $studyOutput
```

**체크포인트** A–E 합성 결과표. 체크포인트 실습을 한 경우 공통 원본 1건과 복구 분기 4건을 연결한 표를 덧붙인다. [S5 Pilot 기록](reports/S5_PILOT_PREPARATION.md)에서 실환경 본실험으로 넘어갈 때 필요한 승인·동결·검증 항목을 확인한다.

### 7주 차 — Main 결과 재계산과 불확실성 해석

**읽을 자료** ⑥ Main v1/v2 결과 분석과 공개 검증 절차 · [Main v2 공개 집계](submission/data/main-v2/metric_summary.csv) · [대응 비교표](submission/data/main-v2/paired_contrasts.csv)

**학습 목표** 동일 과제에서의 조건별 차이, 성공당 비용, 표본과 미측정 항목의 한계를 설명한다.

1. 공개 검증 명령으로 결과를 재계산하고 `SUBMISSION_PUBLIC_VERIFIED`를 확인한다. Main v2의 8과제 × 5조건에서 A·E는 각각 6/8, B·C·D는 각각 7/8임을 공개 집계와 대조한다.
2. P-R1의 C−B 성공당 모델 토큰은 약 +5,790이고 95% 구간이 −6,515~+20,406이다. 성공당 비용에 실패한 시도의 사용량을 포함하는 이유와 이 구간으로 결론 내리기 어려운 이유를 적는다.
3. P-R3의 E−max(C,D)는 −12.5%p, P-R2는 공통 실패 체크포인트 미실행으로 `NOT_RUN`이다. v1의 셸 실행 결함과 무효 처리 근거를 감사 기록에서 찾고, Emergency 규모와 사람 동료 리뷰 부재를 해석에 반영한다.

```powershell
python -m analysis.submission_bundle verify-public
```

**체크포인트** 성공률·비용 표 1장과 연구 질문별 해석 3줄. 검증 로그에서 재계산 성공을 확인하고, 탐색적 결과의 주장 범위와 미측정 항목을 명시한다.

### 8주 차 — 재현 시연과 연구 발표

**읽을 자료** [증빙 자료](submission/EVIDENCE_PACK.md), [실행·확인 가이드](submission/JUDGE_GUIDE.md), [최종 보고서](reports/FINAL_REPORT.md), [발표·시연 시나리오](reports/DEMO_SCENARIO.md)

**학습 목표** 처음 보는 사람에게 구현한 기능, 실제 관측, 실험의 한계를 공개 자료로 설명한다.

1. [오프라인 대시보드](submission/dashboard.html)를 열어 `AAH-D04 · C → PASS`와 `AAH-D04 · E → FAIL`을 재생한다. 같은 과제에서 재시도 이후 판정이 달랐던 사례의 감지·진단·패키지·후속 관측을 근거로 설명한다.
2. 5분 시연을 한다. 문제와 흐름 1분 → Replay 2분 → A–E 결과와 한계 1분 → 공개 재현 방법 1분. 그래프가 실제로 후보를 찾은 경로는 5주 차 합성 사례라는 출처를 화면과 설명에 표시한다.
3. 다른 팀원이 가이드만 보고 공개 검증을 실행하거나, 대시보드에서 사례의 과제·조건·판정을 찾는지 확인한다. 각자 학습 산출물과 공개 가능한 증빙 링크를 정리한다.

**체크포인트** 5분 시연 대본, 검증 로그, 1쪽 결과 요약. 요약에는 구현 확인 범위, Main v2의 탐색적 결과, 체크포인트·ablation 미실행을 담는다.

## 3. 팀원별 분담과 모임 운영

| 역할 | 먼저 깊게 볼 주차 | 팀에 공유할 결과 |
| --- | --- | --- |
| RH · 실행·하네스 | 2주, 3주, 6주 | 실행 이벤트와 상태 전이, 최초·복구 턴·종료 추적 |
| GR · 그래프·복구 | 3주, 5주, 8주 | 진단 경로, 후보가 없는 실환경 사례, 복구 Replay |
| CE · 컨텍스트·평가 | 4주, 6주, 7주 | B/C 패키지 비교, 독립 판정과 Main 결과 재현 |
| 공동 | 1주, 8주 | 연구 질문과 실험 공정성 검토, 증빙 확인, 발표 |

3인 역할안은 [TEAM_ROLES.md](project/TEAM_ROLES.md)를 따른다. **1·2·5·8주 차**에 각각 OT, 실행 기록 실습, 복구 사례 리뷰, 최종 시연을 진행하고 **7주 차**에 선택 리허설을 둔다. 다른 주에는 비동기로 노트를 공유한다. 모임에서는 1인당 핵심 설명 5분과 실습 또는 오류 공유 5분을 기준으로 한다. 혼자 진행할 때도 같은 체크포인트를 순서대로 완료하고 각 결과에 실행 근거를 남긴다.

## 4. 주차별 학습 노트 템플릿

```markdown
### [주차] 주제
- 읽은 자료와 범위
- 핵심 개념 3줄
- CodexBench에 적용할 점 1개
- 실습 명령 또는 대시보드 사례 ID
- 근거 유형 (합성 / 기존 실환경 기록 / 공개 데이터 재계산)
- 관찰한 결과와 근거 링크 (실행 ID, 로그, 테스트 또는 문서 절)
- 근거가 뒷받침하는 해석과 남은 의문
- 다음 주까지 할 일
```

## 5. 최소 학습 루트

1. **1–2주 차** README 아키텍처를 읽고 DEV-01의 합성 실행 한 건과 공개 검사 기록을 대조한다.
2. **3–4주 차** A–E 표를 설명하고 B/C의 컨텍스트 패키지 한 쌍을 비교한다.
3. **5–6주 차** 합성 `RELOCALIZE`와 실환경 `GENERIC_RETRY`를 각각 추적하고, A–E 합성 결과표를 완성한다.
4. **7–8주 차** 공개 분석을 재계산하고 Replay 한 건으로 시연한다. Main v2 수치와 해석의 한계를 함께 설명한다.

**학습 종료 기준** 각 주차의 기록은 실행 명령, 테스트, 공개 데이터 또는 사례 ID로 확인할 수 있어야 한다. 마지막 시연에서는 참가자가 AAH가 개입한 이유와 그 개입의 효과를 판단하는 데 현재 증거가 어디까지 충분한지 설명한다.
