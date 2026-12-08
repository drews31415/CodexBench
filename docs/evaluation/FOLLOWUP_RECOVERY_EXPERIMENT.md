# 그래프 기반 실패 복구 후속 실험 설계

2026-12-06 · 제안 · IP30–IP35 후속 검증 · 별도 실험 ID와 실행 승인 필요

## 연구 질문

공개 검사에서 실패 위치를 식별할 수 있는 Python 과제에서, 동일한 자연 실패 상태를 받은 그래프 기반 복구 정책이 일반 재시도보다 독립 판정 성공률을 높이는가?

주 비교는 **D−B**다. 두 조건 모두 DEFAULT 패키징을 사용한다. D는 그래프 진단과 유형별 전략, B는 평면 진단과 일반 재시도를 적용한다. **E−B**는 그래프와 복구 DCC를 함께 사용한 AAH 복구 정책의 추가 비교다. 초기 DCC까지 포함한 AAH 전체 효과는 별도 A–E end-to-end 실험에서 평가한다.

Main v2에서는 공개 검사기가 검사 묶음 단위 결과를 기록했고 그래프 진단 1건이 `GENERIC_RETRY`로 전환됐다. 이 후속 실험은 공개 관측 경로를 보강해 유형별 복구가 선택될 기회를 확보한다. Main v2 결과와 후속 실험 결과는 각각의 과제·환경·동결 기록과 함께 보고한다.

## 과제 출처와 도입 순서

| 용도 | 과제 출처 | 사용 범위 |
| --- | --- | --- |
| 개발 검증 | 자체 AAH Dev 과제와 합성 fixture | 공개 검사 관측, 전략 전달, 스냅샷 복원과 B–E 분기 검증 |
| 외부 과제 연동 검증 | BugsInPy 선택 후보 | 실제 Python 버그의 수정 전·후 환경에서 공개 검사와 실패 위치 파싱 검증 |
| 후속 본평가 | SWE-bench-Live Python | 여러 저장소의 실제 GitHub 이슈로 자연 실패를 수집하고 공통 상태의 B–E 복구율 비교 |
| 고난도 보강 | SWE-bench Pro V2 Python | 사전 검증과 비용 조건을 충족한 경우 별도 과제 층으로 추가 |

1. **모델 호출 0회 사전 점검.** SWE-bench-Live Python의 배포 revision을 고정한 뒤 여러 저장소에서 6~10개 후보를 검토한다. 후보별 upstream ID·기준 커밋·Docker 이미지 digest·공개 검사 명령을 기록하고, 실제 실행 환경에서 공개 테스트가 재현되며 실패한 테스트 함수 ID와 코드 위치를 수집할 수 있는지 확인한다. 기존 [공개 과제 편입 기준과 절차](BENCHMARK_SPEC.md#5-공개-벤치마크-선정)에 따라 판정 품질·권리·격리·비작성자 검토를 확인한다. 6~10개는 연동 점검 규모다.
2. **자연 실패 확보율 측정.** 승인 후 사전 지정된 공개 Dev 과제에서 자연 실패 확보율, B 최종 복구율, D 전략 전달률, 실행 비용을 측정한다. 시험에 쓴 과제 가족을 기록하고, 본평가에는 새 과제 가족을 배정한다. 공개 이슈 수, 수집된 적격 상태 수, 최종 유효한 B–D 쌍 수를 각각 기록한다.
3. **본평가 동결.** 적격 실패 확보율과 비용을 바탕으로 SWE-bench-Live의 목표 표본·source 시도 상한·저장소 분포를 사전에 정한다. 고난도 Pro V2를 추가하면 출처별 결과와 분모를 함께 보고한다. 기존 자체 Main v2 결과는 해당 실험 기록으로 보존한다.

공개 과제 실행 중에는 이슈 설명, 기준 스냅샷, 원래 저장소에서 실행 가능한 공개 검사만 하네스에 제공한다. upstream 정답 패치와 채점용 테스트는 독립 평가기에서만 사용한다. SWE-bench-Live 과제의 결과는 AAH 자체 프로토콜을 적용한 비교 실험으로 표기한다.

2026-12-06 사전 점검에서 5개 저장소의 후보 9개를 등록했다. 각 기준 커밋의 공개 파일 Git blob ID, 공개 검사 명령, Docker Hub 이미지 digest를 고정했다. 이전 세션의 Docker API 접근 오류는 로컬 Codex 세션에서 재개한 뒤 해소됐다. [후보 및 검증 기록](../../configs/followup/swe-bench-live-candidates.json)

저장소 루트에서 후보 ID를 지정해 공개 검사를 실행한다. 실행기는 고정 digest로 Linux 컨테이너를 만들고, 기준 커밋에서 추출한 공개 파일 해시를 검증한 뒤 네트워크와 호스트 마운트 없이 pytest를 실행한다. `--pull-image`는 고정 이미지를 내려받는 첫 실행에 사용한다. 결과 JSON은 `results/swe-live-public-preflight/`에 생성한다. `PUBLIC_TESTS_OBSERVED`는 공개 테스트 결과 수집을 나타낸다. 과제 편입에는 독립 평가 검증과 비작성자 검토가 별도로 필요하다.

```powershell
python -m benchmarks.swe_live_preflight --candidate SWELIVE-P01 --pull-image
```

| 후보 | 로컬 공개 검사 관측 |
| --- | --- |
| SWELIVE-P01 · SQLLineage | 공개 파일 2개에서 14개 통과. 실패 위치 수집기를 추가한 뒤에도 같은 테스트 ID 집합을 확인. |
| SWELIVE-P02 · Matplotlib | 마커·cycler 관련 공개 테스트 2개 통과. 등록 이미지의 빌드 파일을 읽기 전용으로 연결하고 SHA-256을 검증. |
| SWELIVE-P03 · Sphinx | `test_html_parallel` 1개 통과. 앞선 전체 파일 실행은 120초 한도에서 시간 초과. |
| SWELIVE-P04 · GeoPandas | 공개 GeoJSON 테스트 3개 통과. 고정 이미지를 WSL의 Docker 클라이언트에서 아카이브로 로드. 전체 파일 실행이 시간 초과된 뒤 이슈와 직접 관련된 테스트 3개를 지정. |
| SWELIVE-P05 · SQLLineage | 공개 UPDATE 테스트 2개 통과. 고정 이미지 다운로드를 재시도해 실행. |
| SWELIVE-P06 · SQLLineage | 공개 INSERT·UPDATE 테스트 9개 통과. 고정 이미지를 WSL에서 아카이브로 로드한 뒤 실행. |
| SWELIVE-P07 · Conan | 공개 SCM 테스트 4개 통과. 첫 이미지 다운로드 시간 초과 후 재시도에서 실행. |
| SWELIVE-P08 · Conan | 공개 옵션 테스트 18개 통과. 고정 이미지 다운로드를 재시도해 실행. |
| SWELIVE-P09 · Conan | 공개 `export-pkg` 테스트 24개 통과. 격리 컨테이너의 임시 Git 설정에서 `/testbed`만 신뢰하도록 지정. |

첫 사전 점검에서 P02·P04·P05·P06·P08·P09의 이미지 다운로드가 600초 한도에 도달했다. 동일 저장소의 다른 후보 이미지에서도 P05·P06·P08·P09의 기준 커밋을 추출하고 공개 파일 해시를 확인하는 별도 진단을 수행했다. P06은 이 환경에서 `sqlparse` 가져오기 오류로 수집 단계에서 중단됐다. 다른 후보 이미지를 사용한 진단은 등록 이미지 기준 결과 집계에서 제외한다. 후보별 시행과 원본 JSON은 registry에서 추적한다.

등록 이미지 기준으로 후보 9개 모두 공개 검사 결과를 수집했다. 후보별 마지막 관측에서 공개 테스트 77개가 통과했다. P02는 이전 실행에서 격리된 작업 디렉터리의 Meson editable 빌드 경로와 네이티브 모듈 로딩 문제로 pytest 수집이 중단됐다. 재실행에서는 등록 이미지의 빌드 디렉터리만 읽기 전용 이미지 마운트로 연결해 검증된 공유 라이브러리를 사용했다. P09의 오래된 Git에 대한 예외 설정은 격리 컨테이너의 임시 HOME과 `/testbed`에 한정한다. 테스트는 기준 커밋의 Git 아카이브 사본에서 실행한다.

실행기는 pytest 예외 hook에서 테스트 ID와 traceback을 수집한다. 프레임 경로와 파일 해시가 기준 아카이브와 일치하고 줄 번호가 파일 범위에 들어올 때만 위치를 기록한다. 합성 검사에서 통과 1개와 실패 1개를 관측하고, 실패한 테스트의 스냅샷 내 코드 위치를 검증했다. 시작 단계의 강제 시간 초과를 재현해 생성된 컨테이너 ID가 정리된 것도 확인했다. 합성 자료와 등록 후보의 공개 검사 결과는 별도 디렉터리에 둔다. 자연 실패 체크포인트 확보와 독립 판정은 보류 중이며 모델 호출은 0회다.

별도 합성 재생에서는 같은 공개 fixture와 실제 격리 pytest 검사로 B/D의 복구를 검증했다. B/D의 초기 입력은 각 시나리오에서 바이트 단위로 일치했다. D의 그래프에 `TESTS_TARGET`과 검증된 traceback의 `FAILS_AT`이 생성됐고, B의 평면 실행에서는 그래프가 생성되지 않았다. 초기 탐색용 fixture처럼 관련 의존성이 없는 경우 D가 `GENERIC_RETRY`로 전환한 기록도 보존했다. 합성 어댑터의 결정적 수정과 전략 전달 결과는 합성 실행 기록에 남긴다. 자연 실패 분석에는 Dev 파일럿에서 관측한 실행을 사용한다.

| 합성 시나리오 | B가 전달한 전략 | D가 전달한 전략 |
| --- | --- | --- |
| 의존성이 있는 반복 실패(T1) | `GENERIC_RETRY` | `RELOCALIZE` |
| 변경 후 공개 검사 회귀(T3) | `GENERIC_RETRY` | `REVIEW_REGRESSION` |

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.smoke.swe_live_recovery --output-dir results/swe-live-recovery-replay
```

## 과제와 공개 실패 증거

| 과제 유형 | 과제 구성과 공개 검사 | 예상되는 복구 기회 |
| --- | --- | --- |
| 변경 후 회귀 | 새로운 기능과 기존 동작이 공유 헬퍼나 호출 경로를 거치는 과제. 기존 동작을 검사하는 공개 테스트가 기준 스냅샷에서 통과한다. | 후속 스냅샷에서 그 테스트가 실패하고 관련 변경을 확인할 수 있으면 T3와 `REVIEW_REGRESSION`을 관측할 수 있다. |
| 종속성 경계의 반복 실패·정체 | 예를 들어 주문 예약의 부분 실패를 고치는 과제에서 요청 진입점, 재고 갱신, 거래 취소가 서로 다른 함수에 있다. 공개 검사는 예외 뒤 재고와 예약 상태 보존을 각각 확인한다. | 같은 실패가 반복되거나 공통 정체 규칙을 충족하고 기존 수정 범위 밖에 근거 있는 후보가 있으면 T1/T2와 `RELOCALIZE`를 관측할 수 있다. |

- Dev와 평가용 과제의 원인·과제 가족을 분리한다. Dev에서 난도와 적격 실패 확보율을 점검하고, 평가 과제의 편입은 코드 구조·명세·공개 검사 기준 및 비작성자 검토(BQ14)로 결정한다. 같은 결함의 이름만 바꾼 변형은 한 과제 가족으로 본다.
- 동일한 버전의 공개 검사기를 모든 조건에서 사용한다. 검사기는 안정적인 함수 단위 테스트 ID, 상태, 검증 가능한 저장소 상대경로와 줄 번호, 스냅샷 식별자, 실패 지문을 공통 원장에 기록한다. 현재 스냅샷에서 확인할 수 없는 traceback은 미관측으로 보존한다. 정보는 공개 검사에서 수집하고 독립 평가 자료는 별도 경계에 둔다.
- 새 검사기를 합성 실패와 회귀 자료에서 검증한다. 기존과 같은 검사 판정, 확인된 위치에서만 생성되는 `TESTS_TARGET`·`FAILS_AT`, 버전이 다른 위치의 연결 거절, B/D와 C/E의 초기 패키지 일치, A/B/C의 런타임 그래프 호출 0을 확인한다.

## Dev 파일럿과 평가 준비 조건

1. 합성 어댑터에서 T3과 T1/T2 경로의 전략 선택과 전달을 검증한다. 라이브 검증에서는 첫 적격 지점 정지, 스냅샷 복원, 별도 `NEW_SESSION`, 동일 잔여 예산, 독립 최종 판정을 확인한다.
2. 승인 후 Dev 6개 과제 가족에서 과제당 최대 2회, 총 12회까지 사전 순서대로 자연 실패 수집을 시도한다. 공통 source는 B의 DEFAULT 초기 정책을 사용한다. 과제별 첫 적격 상태를 사용하고, 한 source에서 앞선 실패를 건너뛰어 더 좋은 상태를 찾지 않는다.
3. 평가 준비 기준 후보는 서로 다른 Dev 과제 가족에서 아래 표적 기준을 만족하는 상태가 4개 이상이고, D의 첫 복구에서 유형별 전략 전달률이 75% 이상인 경우다. 시도 수, 적격 상태 수, 시험 분기 수, 전략 선택·전달·수행을 별도로 기록한다. 기준에 미달하면 Dev에서 어떤 공개 근거 또는 실행 경계가 막혔는지 확인하고 다음 버전을 Dev에서 다시 검증한다. Dev 성공률 차이는 평가 과제 편입 기준에 쓰지 않는다.

### 2026-12-06 모델 호출 전 준비 결과

- [Dev 체크포인트 파일럿 초안](../../configs/followup/dev-checkpoint-pilot-draft.json)에 6개 후보 가족과 최대 12개 source 슬롯의 순서를 기록했다. 같은 가족에서 첫 적격 체크포인트를 확보하면 후속 슬롯은 미실행으로 기록한다. 11월 26일의 승인은 기존 A–E end-to-end 파일럿의 고정 초안에 연결돼 있다. 이 후속 계획은 별도 승인을 받아야 실행할 수 있다.
- Dev-01~05의 기준 스냅샷에서 공개 기능 실패와 회귀 통과를 두 번씩 관측했다. 기존 공개 검사의 기능 실패는 코드 위치가 비어 있다. 표적 실패로 편입하려면 사전에 승인된 테스트–코드 대응 정보 또는 버전이 검증된 traceback을 확보해야 한다.
- [Dev-06 공개 후보](../../benchmarks/followup/DEV-06/task.json)는 온도 단위 별칭을 처리하는 두 모듈 과제다. 고정 이미지에서 공개 기능 실패와 회귀 통과를 두 번 재현했고, 양쪽 traceback의 `unit_factors.py:9`가 같은 기준 파일에 속하는지 확인했다.
- 합성 회귀의 첫 적격 지점에서 B source를 외부 개입 없이 멈췄다. B–E는 같은 스냅샷, 공통 공개 검사 이력 및 잔여 예산을 복원해 `NEW_SESSION`에서 복구 턴으로 시작했다. B/C는 `GENERIC_RETRY`, D/E는 `REVIEW_REGRESSION`을 전달했고, C/E만 복구 DCC를 적용했다. 네 분기 모두 사후 공개 검사가 통과했다. 합성 실행의 공개 검사 결과는 독립 판정과 분리한다.
- 기존 DEV-01 운영자 사전 점검을 모델 호출 없이 다시 실행해 CLI `0.166.0`, MXC canary, 고정 Docker 이미지 접근 및 ChatGPT 로그인 상태를 확인했다. 이 점검은 후속 파일럿의 `NEW_SESSION` 실환경 검증과 실행 승인을 대체하지 않는다.

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.smoke.swe_live_recovery --checkpoint --output-dir results/swe-live-checkpoint-replay
```

### DEV-06 첫 실환경 검증 후보

[DEV-06 공개 검사 실행기](../../benchmarks/followup/dev06_checks.py)는 검증된 스냅샷의 `temperature.py`와 `unit_factors.py`, 공개 사례의 입력만 고정 Docker 실행기에 전달한다. 컨트롤러가 기대값을 비교하고, 실패 위치의 경로와 줄 번호를 해당 스냅샷의 파일에 대조한다. 후보가 작업 중에 바꾼 테스트 또는 추가 모듈은 판정 입력에 포함되지 않는다. 공개 실행기에서 지원하지 않는 코드는 미관측으로 기록한다. 실제 Docker 검사 두 번에서 기능 실패 및 회귀 통과, `unit_factors.py:9`와 동일한 실패 지문을 확인했다.

합성 어댑터로 실행한 DEV-06 B source는 기준 검사와 첫 턴 이후 검사에서 같은 실패를 기록해 T1 체크포인트를 저장했다. 복구 개입은 0회다. 동결 패치를 별도 작업공간에 재적용해 공개 파일 3개의 해시를 확인했다. 독립 평가 상태는 `NOT_RUN`이다.

초안의 첫 검증 제안은 기존 ChatGPT 구독 범위에서 DEV-06 B source 1회, 최대 3턴과 총 360초, 추가 결제 0원이다. 이 제안에는 복구 분기 실행 승인이 포함돼 있지 않다. 비작성자는 과제 명세와 공개 입력·기대값을 검토하고, 평가 담당자는 제한 평가 manifest와 격리가 검증된 독립 판정 실행기를 제공해야 한다. 이후 운영자가 DEV-06용 Codex 실행 경계를 확인하고 이 범위의 모델 실행을 별도로 승인한다.

DEV-06 B source에 대한 [사용자 실행 승인](../../configs/followup/dev06-source-user-authorization.json)을 기록했다. 비작성자 검토 기록과 제한 평가 manifest 승인 참조를 확인할 때까지 실행은 대기 상태다.

DEV-06 작업 사본에 Windows MXC를 적용해 공개 파일 접근과 모듈 편집 가능 여부, 호스트·원본 파일 접근 차단, 프로세스 정리를 확인했다. 같은 사본을 준비된 워크플로에 넘긴 모델 없는 재생에서는 초기 합성 턴 1회로 T1 체크포인트를 저장했다. 복구 개입은 0회다. 실환경 명령 전달과 세션은 별도 승인 뒤 확인한다.

[DEV-06 독립 평가기](../../evaluation/dev06.py)는 검토자가 저장소 밖에 둔 입력·기대값 묶음의 SHA-256을 확인하고, 동결 패치를 새 작업 디렉터리에 적용한다. 격리 실행기에는 구현과 입력만 전달하며 판정은 평가 호스트에서 기록한다. 공개 사례를 사용한 별도 프로세스 검증에서 기준 패치는 기능 `FAIL`, 회귀와 변경 경로 제약은 `PASS`였다. 운영 평가에는 검토자가 승인한 제한 테스트 묶음과 manifest가 필요하다.

운영자는 DEV-06 공개 자료에 대한 별도 AI 검토를 승인했다. 최초 검토는 과제에 명시되지 않은 보조 함수 시그니처와 Python 구문 제한 때문에 `HOLD`였다. [공개 과제 v2](../../benchmarks/followup/DEV-06/task-v2.json)는 검사기가 지원하는 구현 범위를 필수 지침에 명시한다. Docker 검사에서 보조 함수를 수정한 구현과 공개 함수에서 정규화한 구현이 모두 기능·회귀를 통과했다. 출발 단위만 정규화한 수정은 기능 검사에서 실패했다. 기준본은 두 회 모두 기능 실패와 회귀 통과를 기록했다. [별도 AI 재검토 기록](../../configs/followup/dev06-public-review-v2.json)

[v2 실행 초안](../../configs/followup/dev06-source-v2-draft.json)의 모델 없는 Windows MXC 사전 점검은 공개 파일 접근, 격리, 정리와 T1 체크포인트 저장을 확인했다. 공개 검사기와 source 요청이 동일한 v2 초안 해시를 확인하며, 비교에 쓰는 공개 테스트와 기준 스냅샷은 v1과 같다. 모델 호출과 복구 개입은 각각 0회다. 실제 모델 연동 검증은 미결이다. 원래 실행 승인 기록은 v1 초안 해시에 연결돼 있다.

운영자가 승인한 [VM 내부 자동 생성 절차](../../configs/followup/dev06-curator-generation-authorization.json)에 따라 비공개 사례 40건을 격리 환경에서 생성했다. 평가 기준본은 기능 검사에서 예상대로 실패했고 수정본은 모든 검사에 통과했다. manifest 해시와 보관함 잠금 및 VM 종료 확인을 [공개 인계 기록](../../results/followup-dev-readiness/dev06-v2-public-binding-and-curator-handoff.json)에 남겼고, 운영자는 이 [채점 manifest를 최종 승인했다](../../configs/followup/dev06-curator-manifest-approval.json).

[DEV-06 v2 source 실행기](../../benchmarks/followup/dev06_live_source.py)는 해당 초안의 B 초기 실행만 다룬다. 모델을 호출하기 직전에 실행권을 배타적으로 기록해 중복 호출을 막는다. 모델 없는 사전 점검과 합성 호출 테스트 후 운영자가 [실제 초기 Codex 호출 1회](../../configs/followup/dev06-source-v2-execution-authorization.json)를 승인했다.

승인된 B source 1회를 실행했다. 기준본은 공개 기능 실패·회귀 통과를 기록했고, 첫 턴에서 `unit_factors.py`를 수정한 뒤 두 검사가 모두 통과했다. 종료 상태는 `COMPLETED`였으며 표적 자연 실패 체크포인트를 확보하지 못했다(0/1). 복구 분기는 미실행이다. 동결 패치 재적용을 확인했으며 당시 비공개 판정 상태를 `NOT_RUN`으로 기록했다. 전체 워크플로 53.282초, 런타임 관측 토큰 68,542개이며 통화 비용 값은 미관측이다. [실행 결과](../../results/followup-dev-readiness/dev06-v2-b-source-outcome.json)

동결된 B source 수정본은 승인된 manifest로 오프라인 VM에서 별도 평가했다. 기능 31건·회귀 9건과 변경 제약을 모두 통과했다. 판정과 해시만 공개 기록에 남겼고 보관함 잠금 및 VM 정상 종료를 확인했다. 이 판정은 B source 수정본 한 건에 해당하며 복구 분기는 0건이다. [독립 판정 기록](../../results/followup-dev-readiness/dev06-v2-frozen-patch-private-verdict.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev06_preflight --source-v2 --checkpoint-dry-run --output-dir results/followup-dev06-native-preflight
```

### 다음 예정 슬롯 DEV-01

기존 Smoke 검사기는 공개 사례를 통과한 `lstrip().rstrip()` 구현을 미실행으로 분류했다. 운영자 승인으로 DEV-01 v2에 기존 Pilot 격리 검사기를 연결하고 과제 지침에 지원하는 Python 범위를 공개했다. 같은 기준본, 공개 검사 번들, B source 예정 슬롯을 사용한다. [과제 v2](../../benchmarks/followup/DEV-01/task-v2.json) · [검사기 변경 승인](../../configs/followup/dev01-v2-public-checker-approval.json)

Windows MXC 격리 확인 후 모델 호출 없이 새 검사기로 합성 T1 체크포인트를 저장했다. 기준본은 기능 실패·회귀 통과였고 대안 구현은 둘 다 통과했다. `tab-edges`와 `module.py:1–3`의 `format_label` 연결을 스냅샷 기반 위치 대응 후보로 기록했다. 실제 실패 위치 판정에 사용하기 전 이 대응의 승인이 필요하다. DEV-01의 독립 채점 manifest와 실제 B source 실행 승인이 남아 있다. [DEV-01 v2 검증 기록](../../results/followup-dev01-preflight/f07b761c-62a1-4ac2-a410-20f542c6df4c/operator.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev01_source_preflight --source-v2 --output-dir results/followup-dev01-preflight
```

IP27 준비로 [DEV-01 v2 채점기](../../evaluation/dev01.py)를 추가했다. 채점기는 외부 테스트 묶음과 환경 해시로 manifest를 구성하고, 동결 패치를 새 경로에 재적용한다. 제출 코드는 고정 Docker worker에서 실행하고 기대값과 결과 파일은 채점기 쪽에서 관리한다.

오프라인 VM의 별도 작업 사본에서 공개 사례로 채점기를 실행했다. 기준본은 기능 실패·회귀 및 제약 통과, 대안 구현은 전부 통과, 허용 경로 밖에 파일을 추가한 패치는 제약 실패로 기록됐다. VM 정상 종료를 확인했다. 고정된 합성 스냅샷에서 `tab-edges`와 `format_label`의 호출 대상 대응을 다시 확인했다. 이 대응은 승인 대기 상태다. 실제 평가에 사용할 비공개 사례와 manifest는 별도 운영 단계에서 준비한다. [오프라인 공개 채점 검증](../../results/followup-dev-readiness/dev01-v2-curator-public-preflight.json)

운영자가 DEV-01 비공개 사례의 VM 내부 자동 생성 절차를 승인했다. [생성기](../../evaluation/dev01_suite_generator.py)는 운영자가 잠금을 푼 DEV-01 전용 암호화 보관함에 기능 31건과 회귀 9건을 생성한다. 기준본과 공개 수정본을 실제 채점기로 검증한 뒤 manifest를 같은 보관함에 저장한다. 개발 환경에 전달하는 자료는 검증 상태, manifest 해시, 보관함 잠금 및 VM 종료 상태다. [생성 절차 승인](../../configs/followup/dev01-curator-generation-authorization.json)

잠금 해제 재시도에서 기능 31건과 회귀 9건을 생성했다. 기준본은 기능 실패·회귀 및 제약 통과, 공개 수정본은 전부 통과했다. 보관함을 다시 잠그고 VM 정상 종료를 확인했다. 매니페스트 후보 해시를 기록했다. 운영자 매니페스트 승인과 실제 B source 실행은 대기 중이다. [비공개 채점 매니페스트 후보](../../results/followup-dev-readiness/dev01-v2-curator-manifest-candidate.json)

[DEV-01 v2 source 실행기](../../benchmarks/followup/dev01_live_source.py)를 연결했다. 사전 점검에서 Windows MXC 격리와 공개 기준 검사를 확인한 뒤 합성 초기 호출 1회로 T1 체크포인트를 저장했다. 실제 모델 호출은 0회다. 실행 승인에는 검증된 매니페스트 해시, 공개 검사와 코드 위치의 대응, B 초기 Codex 호출 1회가 포함돼야 한다. 실행 범위는 전체 360초, 초기 호출 최대 105초, 추가 결제 0원, 복구 분기 0회다. [실행 준비 기록](../../results/followup-dev01-live-source/preflight/36976aac-e95a-4907-bc9e-86bb0eae0f1f/operator.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev01_live_source --dry-run
```

운영자가 [비공개 채점 매니페스트, 공개 위치 대응 및 B 초기 호출 1회](../../configs/followup/dev01-source-v2-execution-authorization.json)를 승인했다. 실제 초기 호출 1회 뒤 공개 기능·회귀 검사가 모두 통과했다. 적격 자연 실패 체크포인트는 0개였고 복구 분기는 실행하지 않았다. 동결 패치를 별도 작업공간에 재적용해 스냅샷 일치를 확인했다. 워크플로 시간은 31.609초였고 관측 모델 토큰은 37,925개였다. [실행 결과](../../results/followup-dev-readiness/dev01-v2-b-source-outcome.json)

동결 패치를 승인된 매니페스트로 오프라인 VM에서 독립 채점했다. 기능 31건, 회귀 9건, 필수 제약을 모두 통과했다. 보관함 잠금과 VM 정상 종료를 확인했다. DEV-06과 DEV-01의 첫 source 슬롯을 합산하면 실제 실행 2건, 적격 자연 실패 체크포인트 0개, 복구 분기 0건이다. [DEV-01 독립 판정 기록](../../results/followup-dev-readiness/dev01-v2-frozen-patch-private-verdict.json)

### 다음 예정 슬롯 DEV-02

DEV-02의 공개 과제 동작, 기준 리비전, 검사 번들 및 예정 슬롯을 유지한 채 Pilot 검사기와 지원 Python 범위를 공개하는 v2를 준비했다. Windows MXC 점검 후 고정 Docker worker로 기준본 기능 실패와 회귀 통과를 두 번 관측했다. 조건문을 사용한 대안 구현은 Pilot 공개 검사 두 개를 통과했고, `None` 처리를 제거한 부분 수정은 회귀 검사에서 실패했다. Smoke 검사기는 대안 구현을 미실행으로 기록했다. 합성 T1의 `at-expiry`를 해당 스냅샷의 `module.py` 내 `is_live` 진입점에 위치 대응 후보로 연결했다. 실제 모델 호출은 0회다. [DEV-02 v2 제안](../../configs/followup/dev02-source-v2-proposal.json)

[DEV-02 독립 채점기](../../evaluation/dev02.py)에 공개 사례만 전달해 별도 프로세스와 고정 Docker worker에서 동결 패치 세 건을 검증했다. 기준본은 기능 실패, 대안 구현은 전체 통과, 부분 수정은 회귀 실패였다. 실제 실행 전에는 공개 검사 프로파일과 위치 대응 승인, 오프라인 VM의 비공개 채점 매니페스트, 실제 초기 호출 승인이 남아 있다. [공개 채점 검증](../../results/followup-dev-readiness/dev02-v2-evaluator-public-controls.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev02_source_preflight --output-dir results/followup-dev02-preflight
```

운영자가 DEV-02 v2 Pilot 검사기, 공개 위치 대응과 비공개 사례의 VM 내부 생성을 승인했다. `at-expiry`의 승인 범위는 검증한 파일 해시에 해당하는 `module.py`와 `is_live` 진입점이다. [생성기](../../evaluation/dev02_suite_generator.py)는 운영자가 잠금을 푼 DEV-02 전용 암호화 보관함에서 기능 31건 및 회귀 9건을 생성한다. 독립 채점기로 기준본·공개 수정본·부분 수정을 검증하고 검증 상태와 매니페스트 해시만 내보낸다. [운영 승인](../../configs/followup/dev02-public-and-curator-authorization.json) · [VM 준비 기록](../../results/followup-dev-readiness/dev02-v2-curator-console-preparation.json)

오프라인 VM 안에서 비공개 기능 31건·회귀 9건을 생성했다. 기준본은 기능 실패·회귀 및 제약 통과, 공개 수정본은 전체 통과, `None` 처리가 빠진 수정본은 회귀 실패로 판정됐다. 보관함을 잠그고 VM 정상 종료를 확인했다. 매니페스트 해시를 공개 기록에 남겼다. 실제 모델 호출은 0회이며 매니페스트 승인 및 B 초기 실행은 대기 중이다. [DEV-02 채점 매니페스트 후보](../../results/followup-dev-readiness/dev02-v2-curator-manifest-candidate.json)

운영자가 [매니페스트와 DEV-02 B 초기 실행 1회](../../configs/followup/dev02-source-v2-execution-authorization.json)를 승인했다. [실행기](../../benchmarks/followup/dev02_live_source.py)의 Windows MXC 점검과 합성 T1 검증을 거쳐 실제 초기 호출을 1회 진행했다. 공개 기능·회귀 검사는 모두 통과했고 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이었다. 동결 패치를 재적용해 스냅샷 일치를 확인했다. 워크플로 시간은 24.952초, 관측 모델 토큰은 37,978개였다. [실행 결과](../../results/followup-dev-readiness/dev02-v2-b-source-outcome.json)

동결 패치를 승인된 매니페스트로 오프라인 VM에서 독립 채점했다. 기능 31건, 회귀 9건, 필수 제약을 모두 통과했다. 보관함을 다시 잠그고 VM 정상 종료를 확인했다. DEV-06·DEV-01·DEV-02의 첫 source 슬롯을 합산하면 실제 초기 실행 3건, 적격 자연 실패 체크포인트 0개, 복구 분기 0건이다. [DEV-02 독립 판정 기록](../../results/followup-dev-readiness/dev02-v2-frozen-patch-private-verdict.json)

### 다음 예정 슬롯 DEV-03

현재 공개 검사 번들과 예정 순서를 유지하고, 기존 Pilot 검사기가 지원하는 Python 범위를 v2 과제 지침에 명시했다. Windows MXC 점검 후 고정 Docker에서 기준본 기능 실패와 회귀 통과를 반복 관측했다. 모델 없이 합성 T1 체크포인트를 저장했고, `string-boundary` 검사와 `module.py:9–10`의 `can_accept` 진입점을 위치 대응 후보로 기록했다. [DEV-03 v2 제안](../../configs/followup/dev03-source-v2-proposal.json)

문자열 한도를 모두 거부하는 부분 수정이 기존 공개 검사를 통과했다. 문자열 한도보다 대기 수가 적은 보조 공개 사례가 이 부분 수정을 검출했다. 보조 사례는 동결 패치 독립 채점기의 공개 검증에 사용했다. 기존 번들과 예정 슬롯은 유지했다. 별도 프로세스에서 기준본·대안 구현·경계 부분 수정·문자열 거부 수정의 동결 패치를 검증했다. 실제 모델 호출은 0회다. [공개 채점 검증](../../results/followup-dev-readiness/dev03-v2-evaluator-public-controls.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev03_source_preflight --output-dir results/followup-dev03-preflight
```

운영자가 DEV-03 v2의 Pilot 검사기, `string-boundary` 위치 대응과 VM 내부 비공개 사례 생성을 승인했다. [생성기](../../evaluation/dev03_suite_generator.py)는 DEV-03 전용 암호화 보관함에 기능 31건·회귀 9건을 준비한다. 기준본과 공개 수정본의 기대 판정, 경계 오류와 문자열 거부의 검출을 확인한 뒤 검증 상태와 매니페스트 해시를 내보낸다. [운영 승인](../../configs/followup/dev03-public-and-curator-authorization.json) · [VM 준비 기록](../../results/followup-dev-readiness/dev03-v2-curator-console-preparation.json)

오프라인 VM에서 비공개 기능 31건과 회귀 9건을 생성했다. 기준본은 기능 실패·회귀 및 제약 통과였고, 공개 수정본은 전부 통과했다. 경계 오류와 문자열 한도를 무조건 거부하는 수정도 비공개 검사에서 검출했다. 보관함 잠금과 VM 정상 종료를 확인했고 매니페스트 해시를 기록했다. 실제 모델 호출은 0회이며 매니페스트 승인과 B 초기 실행은 대기 중이다. [DEV-03 채점 매니페스트 후보](../../results/followup-dev-readiness/dev03-v2-curator-manifest-candidate.json)

기존 보관함의 키 등록 중 암호 확인에 실패해 운영자 승인으로 자동 키를 사용하는 별도 DEV-03 보관함을 만들었다. 기존 보관함 및 후보 기록은 보존했다. 표준 권한의 별도 Windows 채점 계정으로 네트워크와 공유 폴더가 없는 VM을 무인 실행했다. 새 비공개 사례 40건의 기준본·공개 수정본·부분 수정 판정을 확인한 뒤, 자동 키로 보관함을 다시 열 수 있는지 확인하고 매핑을 닫은 상태로 VM을 정상 종료했다. 개발 세션에서 키 파일 열기가 거부됐다. Windows 호스트 QEMU 종료 코드는 결측이며, 게스트 종료 코드 0, 종료 메시지와 호스트 프로세스 종료로 확인했다. 새 후보 해시의 승인과 실제 B 초기 실행은 대기 중이다. [자동 생성 승인](../../configs/followup/dev03-automatic-curator-generation-authorization.json) · [새 매니페스트 후보](../../results/followup-dev-readiness/dev03-v2-curator-manifest-automatic-candidate.json)

자동 인계의 첫 시도는 판정을 남기지 못했다. 재시도에서는 제출 패치 재현 작업 디렉터리를 명시적인 메모리 파일시스템에 두었다. 표준 Windows 채점 계정의 오프라인 VM에서 같은 공개 수정본을 새 매니페스트로 평가해 기능·회귀·필수 제약 통과, 보관함 재잠금과 VM 정상 종료를 확인했다. [자동 독립 채점 검증](../../results/followup-dev-readiness/dev03-v2-frozen-judge-public-proof.json)

[DEV-03 실행기](../../benchmarks/followup/dev03_live_source.py)는 새 매니페스트와 위 인계 근거를 포함한 실행 계획을 검증한다. 합성 초기 호출 1회에서 T1 체크포인트를 저장했고 실제 모델 호출은 0회다. 운영자 승인 후 B 초기 호출 1회만 진행한다. 전체 360초, 초기 호출 최대 105초, 추가 결제 0원, 복구 분기 0회 범위다. [실행 준비 기록](../../results/followup-dev03-live-source/preflight/99bc8f1a-5d2a-49d3-ac9a-76dadcfac81a/operator.json)

운영자가 [새 매니페스트와 B 초기 호출 1회](../../configs/followup/dev03-source-v2-execution-authorization.json)를 승인했다. 호출 후 공개 기능·회귀 검사가 모두 통과했고 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이었다. 동결 패치의 스냅샷 일치를 확인한 뒤 무인 평가기로 넘겼다. 워크플로 시간은 34.234초, 관측 모델 토큰은 38,629개였다. [실행 결과](../../results/followup-dev-readiness/dev03-v2-b-source-outcome.json)

표준 Windows 채점 계정에서 오프라인 VM과 승인된 보관함을 사용자 입력 없이 열어 DEV-03 동결 패치를 평가했다. 기능 31건, 회귀 9건, 필수 제약이 모두 통과했다. 보관함 재잠금과 VM 정상 종료를 확인했다. DEV-06·DEV-01·DEV-02·DEV-03의 첫 source는 4건 모두 독립 판정을 마쳤고, 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [DEV-03 독립 판정 기록](../../results/followup-dev-readiness/dev03-v2-frozen-patch-private-verdict.json)

### 남은 첫 source 슬롯 DEV-04·DEV-05

DEV-04와 DEV-05의 기준 리비전, 공개 검사 번들, 예정 순서를 유지했다. 두 과제에 Pilot 검사기가 지원하는 Python 범위와 UTF-8 크기 상한을 명시했다. Windows MXC와 고정 Docker worker로 기준본의 기능 실패와 회귀 통과를 재현했다. 대안 구현과 부분 수정은 기존 공개 검사를 모두 통과했고 별도의 공개 보조 검사가 두 구현을 구분했다. 합성 T1의 위치 대응은 DEV-04의 `missing-status`와 `count_by_status`, DEV-05의 `valid-row-after-error`와 `convert_rows`다. 사전 검증의 실제 모델 호출은 0회였다. [DEV-04 공개 제안](../../configs/followup/dev04-source-v2-proposal.json) · [DEV-05 공개 제안](../../configs/followup/dev05-source-v2-proposal.json)

공개 동결 패치로 [독립 채점기](../../evaluation/remaining_dev.py)를 검증했다. 두 과제에서 각각 기준본과 부분 수정은 기능 실패·회귀 및 제약 통과, 대안 구현은 전체 통과였다. 격리 VM의 첫 시도에서 대조 패치 레코드의 필수 스키마 버전 누락을 확인했다. 수정한 직렬화를 공개 패치 6건으로 검증했다. 첫 시도 영수증을 보존했다.

DEV-04에서 비공개 기능 31건·회귀 9건으로 공개 동결 대조 패치 3건을 검증했다. 보관함 재개방과 재잠금, VM 정상 종료, 개발 계정의 키 접근 거부를 확인했다. DEV-05는 부분 수정 검증 시 채점기 오류를 기록했으며 재시도를 준비했다. 두 source의 실제 모델 호출은 0회다. [DEV-04 격리 VM 결과](../../results/followup-dev-readiness/dev04-automatic-curator-v2.json) · [DEV-05 격리 VM 결과](../../results/followup-dev-readiness/dev05-automatic-curator-v2.json)

DEV-04의 공개 동결 수정본을 별도 부팅한 무인 채점기에 전달해 기능·회귀·필수 제약 통과를 확인했다. 동일 매니페스트 해시와 동결 패치 해시가 판정에 연결됐다. B 초기 실행기의 합성 사전 검증에서 모델 호출 0회, 합성 호출 1회, T1과 공개 위치 일치를 확인했다. [DEV-04 무인 채점 증거](../../results/followup-dev-readiness/dev04-v2-frozen-judge-public-proof.json) · [DEV-04 실행 준비 기록](../../results/followup-dev04-live-source/preflight/2bd6edc2-b002-4e2b-abc9-3cce3ec73740/operator.json)

DEV-05의 재시도는 앞서 생성한 암호화 보관함을 재개방해 동일한 대조 패치 3건을 채점했다. 비공개 기능 31건·회귀 9건의 대조 결과와 매니페스트를 확인했고 정상 종료와 재잠금을 확인했다. [DEV-05 재시도 기록](../../results/followup-dev-readiness/dev05-automatic-curator-v3.json)

운영자가 DEV-04와 DEV-05의 매니페스트와 B 초기 호출을 각 1회 승인했다. 순서, 호출 시간 한도, 복구 분기 0회, 추가 결제 0원을 승인 기록에 고정했다. DEV-05의 별도 무인 전달 검증까지 통과하면 각 source 실행 계획과 승인 범위를 연결한다. [운영 승인 범위](../../configs/followup/remaining-dev-v2-operator-scope.json)

DEV-05의 공개 동결 수정본을 별도 부팅한 무인 채점기에 전달해 기능·회귀·필수 제약 통과와 정상 종료를 확인했다. 정확한 두 source 계획에 승인을 연결한 후 DEV-04, DEV-05 순으로 초기 B 호출을 각 1회 실행했다. 두 과제의 최종 공개 기능·회귀 검사가 통과했고, 동결 패치를 재적용한 스냅샷이 각각 일치했다. DEV-04는 26.452초·38,368 모델 토큰, DEV-05는 29.577초·38,533 모델 토큰을 기록했다. 첫 source 슬롯 6/6건을 실행했으며 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [DEV-05 무인 채점 증거](../../results/followup-dev-readiness/dev05-v2-frozen-judge-public-proof.json) · [DEV-04 실행 결과](../../results/followup-dev-readiness/dev04-v2-b-source-outcome.json) · [DEV-05 실행 결과](../../results/followup-dev-readiness/dev05-v2-b-source-outcome.json)

DEV-04와 DEV-05 실제 동결 패치의 첫 독립 채점에서는 모두 `GUEST_TIMEOUT`이 기록됐다. 채점 VM이 대기 한도 158초 안에 종료하지 못해 기능·회귀·제약 판정은 미확정으로 남겼다. 두 VM의 호스트 프로세스 종료를 확인했고, 원본 동결 패치와 채점 시도 영수증을 보존했다. 첫 source 6건 중 유효한 독립 판정은 4건이다. [DEV-04 채점 시도](../../results/followup-dev-readiness/dev04-v2-frozen-judge-attempt-1.json) · [DEV-05 채점 시도](../../results/followup-dev-readiness/dev05-v2-frozen-judge-attempt-1.json)

보호된 로그의 제한된 진단에서 두 VM 모두 판정 단계의 `DEV_EVALUATOR_UNAVAILABLE`을 확인했다. 오류의 세부 원인은 확정되지 않았다. 같은 동결 패치를 개발 환경의 공개 합성 사례로 재생한 결과, 두 패치의 기능·회귀·제약 검사가 통과했다. 재채점 제안은 오프라인 VM에서 같은 패치와 고정 Docker worker로 공개 점검을 먼저 수행하고, 기존 비공개 매니페스트와 검사 한도를 유지해 각 패치를 최대 1회 채점하는 범위다. 실제 모델 호출과 추가 결제는 0회이며 별도 승인 대기 상태다. [DEV-04 채점기 진단](../../results/followup-dev-readiness/dev04-frozen-judge-timeout-diagnostic-v2.json) · [DEV-05 채점기 진단](../../results/followup-dev-readiness/dev05-frozen-judge-timeout-diagnostic-v2.json) · [재채점 제안](../../results/followup-dev-readiness/remaining-dev-v3-frozen-recheck-proposal.json)

운영자가 두 동결 패치의 오프라인 재채점을 각 1회 승인했다. 디스크 이미지·패치·매니페스트 해시와 실행 순서를 승인 기록에 고정했다. [재채점 운영 승인](../../configs/followup/remaining-dev-frozen-recheck-v3-authorization.json)

승인된 두 번째 시도에서 DEV-04의 채점 VM은 종료했으나 판정에 필요한 기록이 모두 관측되지 않았다. DEV-05 채점 VM은 대기 한도에 도달했다. 두 시도 모두 확인된 출력을 `UNVERIFIED`로 보존했고 모델 호출은 0회였다. [DEV-04 재채점 기록](../../results/followup-dev-readiness/dev04-v2-frozen-judge-attempt-2.json) · [DEV-05 재채점 기록](../../results/followup-dev-readiness/dev05-v2-frozen-judge-attempt-2.json)

DEV-04의 두 번째 시도는 동결 패치 재적용을 마치고 공개 점검의 Docker 단계에서 시간 제한에 도달했다. 해당 시도는 비공개 판정에 들어가기 전에 종료됐다. DEV-05의 두 번째 시도는 VM 대기 한도에 도달하기 전 공개 점검 단계와 종료를 확인할 기록을 남기지 않았다. 두 호스트 VM 프로세스의 종료를 확인했으며, 유효한 독립 판정은 첫 source 6건 중 4건으로 유지됐다. [DEV-04 재채점 진단](../../results/followup-dev-readiness/dev04-frozen-judge-retry-diagnostic-v3.json) · [DEV-05 재채점 진단](../../results/followup-dev-readiness/dev05-frozen-judge-retry-diagnostic-v3.json)

### Windows 무인 채점 운영

운영자 동의로 기존 Windows 예약 작업에 고정 요청 처리기를 등록했다. 채점 계정은 기존 표준 권한으로 실행한다. 개발 운영자에게 요청함 제출과 판정 영수증 읽기 권한을 부여한다. 채점 코드·동결 작업 봉인본·암호화 보관함은 보호된 경로에 남는다. `probe`와 `diagnose`는 관리자 승인 창 없이 예약 작업을 실행한다. `submit`은 별도 승인된 `source-2-DEV-04`와 `source-2-DEV-05`의 B source만 처리한다. 운영자 승인, 불변 `RunReport`, 패치 및 매니페스트 해시를 맞춰 확인하고 각 슬롯의 첫 봉인본에만 채점 경로를 연다. 기존 1차 실행과 재채점 영수증을 보존하며 실제 2차 source 실행 승인과 준비는 별도다. [요청 처리기](../../benchmarks/followup/windows_curator_broker.ps1) · [운영자 명령](../../benchmarks/followup/windows_curator.py)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.windows_curator probe
python -m benchmarks.followup.windows_curator diagnose
python -m benchmarks.followup.windows_curator verify-boundary
```

표준 권한에서 상태 확인과 보호된 로그의 요약 진단이 반환됐다. 잘못된 채점 요청은 VM을 실행하기 전에 거절됐으며 개발 운영자의 채점 코드·설치 영수증 쓰기와 MXC의 요청함 쓰기를 차단했다. 동시 제출에서 한 요청이 완료되고 다른 요청은 진행 중인 제출과 충돌한 것으로 감지됐다. 정상 요청의 판별·봉인은 공개 합성 작업과 VM 대신 쓰는 테스트 코드로 점검했다. 설치 검증의 실제 모델 호출과 비공개 채점 실행은 각각 0회다. [무인 운영 검증 기록](../../results/followup-dev-readiness/windows-unattended-curator-v1-verification.json)

기존 MXC 권한에 대한 모델 호출 없는 비교 검사에서 판정 영수증 열기가 가능했다. 새 무인 경로 전용 프로파일 `aah-mxc-curator-deny-v1`에 `$env:ProgramData/AAH-Curator` 경로의 명시적 차단을 추가했다. 표준 모델 작업공간에서 정상 쓰기, 판정 영수증 읽기 거부, 채점 요청함 쓰기 거부, 자식 프로세스 정리를 확인했다. 새 2차 source 실행기는 `isolated_mxc_arguments`를 사용하고, 운영자 승인은 `runtime_profile`과 `runtime_boundary_sha256`으로 검증 증거를 고정해야 한다. 제출 명령은 이 증거의 해시와 현재 Windows 설치 영수증을 대조한다. [MXC 경계 검증](../../results/followup-dev-readiness/windows-unattended-curator-v1-mxc.json)

### 조건부 2차 source 준비

1차 source 여섯 건에서 적격 자연 실패가 0건이므로 기존 초안의 다음 예정 슬롯은 `source-2-DEV-06`이다. 첫 실행 기록, 공개 과제 v2, 승인된 암호화 채점 매니페스트와 순서를 고정했다. 이 슬롯은 조건 B 초기 Codex 호출 1회, 호출 105초·전체 360초 상한, 추가 결제 0원, 복구 분기 0회의 별도 승인 범위다. [2차 실행 제안](../../configs/followup/dev06-second-source-proposal.json)

모델 호출 없는 사전 검증에서 고정 Docker 공개 검사와 새로운 MXC 설정을 사용했다. ProgramData 채점 경로와 LocalAppData의 평가 VM 경로에 대한 접근 거부, 공개 작업공간 쓰기, 프로세스 정리를 확인했다. 합성 호출 1회로 T1과 검증된 공개 실패 위치를 저장했다. 이전 공개 동결 패치를 합성 요청에 연결해 읽기 전용 채점 ISO의 요청·패치 해시와 재열기를 검증했다. 실제 2차 모델 호출, VM 부팅, 비공개 검사 실행은 각각 0회다. [모델 없는 사전 검증](../../results/followup-dev06-source-2/preflight/b892279f-78aa-4e2b-abc9-3cce3ec73740/source-2.json) · [독립 채점 인계 검증](../../results/followup-dev-readiness/dev06-source-2-curator-transfer-preflight.json)

운영자 승인 뒤 `source-2-DEV-06`의 초기 B 호출을 1회 실행했다. 기준본은 공개 기능 실패·회귀 통과였고, 실제 수정본은 두 공개 검사를 모두 통과했다. 전체 워크플로는 49.047초였고 관측 모델 토큰은 54,550개였다. 적격 자연 실패 체크포인트와 복구 분기는 0건이다. 동결 패치를 기준본에 재적용해 스냅샷을 확인한 뒤 읽기 전용 ISO로 옮겼다. 게스트 OS와 암호화 보관함은 이번 실행의 별도 오버레이에 연결했다. [2차 실행 승인](../../configs/followup/dev06-second-source-authorization.json) · [2차 source 실행 결과](../../results/followup-dev-readiness/dev06-second-source-outcome.json)

DEV-06 2차 동결 패치는 승인된 기존 매니페스트로 오프라인 VM에서 독립 채점했다. 기능·회귀·변경 제약이 모두 통과했다. 패치·매니페스트 해시 일치, 보관함 잠금, VM 정상 종료를 확인했다. 전체 Dev source 누적 실행은 7건, 유효한 독립 판정은 5건, 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [DEV-06 2차 독립 판정](../../results/followup-dev06-source-2/runs/cd73a1a7-5eb2-4163-874a-966398d4c457/curator-verdict.json)

남은 DEV-01~05 2차 슬롯은 기존 순서로 준비했다. 과제별로 고정 공개 기준본의 기능 실패와 회귀 통과, MXC의 운영 파일 접근 차단과 작업공간 정리, 모델 대신 합성 호출 1회에서 T1과 사전 검토한 공개 코드 위치 확인을 재현했다. DEV-01과 DEV-02는 각 과제의 기존 승인 매니페스트에 연결된 읽기 전용 ISO 인계도 공개 패치로 확인했다. DEV-03의 무인 채점은 이전 격리 검증이 있고 2차 요청 접수가 남아 있으며, DEV-04와 DEV-05는 등록된 표준 계정 무인 경로를 사용한다. 이 준비의 실제 모델 호출과 비공개 채점은 각각 0회다. 다음 실제 실행은 `source-2-DEV-01`이며, 조건 B 초기 호출 1회·추가 결제 0원의 승인을 대기한다. [DEV-01 실행 제안](../../configs/followup/dev01-second-source-proposal.json) · [DEV-02~05 실행 제안](../../configs/followup/)

운영자 승인 뒤 `source-2-DEV-01`의 초기 B 호출을 1회 실행했다. 기준본은 공개 기능 실패·회귀 통과였고 최종 패치는 두 공개 검사 모두 통과했다. 전체 워크플로 34.327초와 모델 토큰 38,118개를 기록했다. 적격 자연 실패 체크포인트와 복구 분기는 0건이다. 동결 스냅샷을 재적용 검증하고 기존 승인 매니페스트에 연결한 읽기 전용 ISO를 별도 VM 오버레이로 넘겼다. [DEV-01 2차 실행 승인](../../configs/followup/dev01-second-source-authorization.json) · [DEV-01 2차 source 실행 결과](../../results/followup-dev-readiness/dev01-second-source-outcome.json)

DEV-01 2차 동결 패치는 승인된 매니페스트의 오프라인 독립 채점에서 기능·회귀·필수 제약을 모두 통과했다. 패치 및 매니페스트 일치, 암호화 보관함 재잠금, VM 정상 종료를 확인했다. Dev source 누적 실행은 8건, 유효한 독립 판정은 6건, 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [DEV-01 2차 독립 판정](../../results/followup-dev01-source-2/runs/72916bd3-a780-4442-8046-5497c2113569/curator-verdict.json)

운영자 승인 뒤 `source-2-DEV-02`의 초기 B 호출을 1회 실행했다. 최종 공개 기능·회귀 검사는 모두 통과했다. 전체 워크플로 28.516초와 모델 토큰 38,456개를 기록했다. 동결 패치는 기존 승인 매니페스트의 오프라인 독립 채점에서 기능·회귀·필수 제약을 모두 통과했다. 암호화 보관함의 재잠금과 VM 정상 종료를 확인했다. 누적 source 실행은 9건, 유효한 독립 판정은 7건, 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [DEV-02 2차 source 실행 결과](../../results/followup-dev-readiness/dev02-second-source-outcome.json) · [DEV-02 2차 독립 판정](../../results/followup-dev02-source-2/runs/a122ec47-53a0-4844-8a80-3d8d41de5fa4/curator-verdict.json)

운영자 승인으로 `source-2-DEV-03`을 기존 표준 권한 예약 작업에 추가했다. 승인된 매니페스트와 첫 무인 채점의 공개 검증 기록을 대조했다. 이후 조건 B 초기 호출을 1회 실행했다. 기준본은 공개 기능 실패·회귀 통과였고 최종 패치는 두 공개 검사 모두 통과했다. 전체 워크플로 30.500초와 모델 토큰 38,706개를 기록했다. 적격 자연 실패 체크포인트와 복구 분기는 0건이다. 동결 패치를 재적용 검증한 뒤 같은 매니페스트에 연결해 표준 권한 예약 작업에 전달했다. [DEV-03 2차 실행 승인](../../configs/followup/dev03-second-source-authorization.json) · [DEV-03 2차 source 실행 결과](../../results/followup-dev-readiness/dev03-second-source-outcome.json)

DEV-03 2차는 등록된 무인 채점기에 제출되어 VM이 종료됐으나, 판정 단계에서 `DEV03_EVALUATOR_UNAVAILABLE`이 발생했다. 독립 판정은 미확정으로 보존했다. 같은 동결 패치는 개발 호스트의 공개 합성 사례에서 기능·회귀·필수 제약을 통과했다. 무인 채점 시점의 상세 오류 원인은 확정되지 않았다. 누적 source 실행은 10건, 유효한 독립 판정은 7건, 적격 자연 실패 체크포인트와 복구 분기는 각각 0건이다. [채점기 영수증](../../results/followup-dev03-source-2/runs/1e7f4e3f-953e-4084-9d7f-ce1fd1812caf/independent-judge-receipt.json) · [공개 패치 재생과 오류 기록](../../results/followup-dev-readiness/dev03-second-source-judge-diagnostic.json)

운영자가 마지막 두 예정 슬롯 `source-2-DEV-04`, `source-2-DEV-05`의 B 초기 호출을 순서대로 각 1회 승인했다. 두 실행 모두 최종 공개 기능·회귀 검사에 통과했고 적격 체크포인트는 0건이었다. DEV-04는 36.375초와 모델 토큰 51,762개, DEV-05는 44.297초와 모델 토큰 51,753개를 기록했다. 두 동결 패치를 재적용해 확인한 뒤 등록된 표준 권한 무인 채점기에 각각 전달했다. [DEV-04 2차 source 실행 결과](../../results/followup-dev-readiness/dev04-second-source-outcome.json) · [DEV-05 2차 source 실행 결과](../../results/followup-dev-readiness/dev05-second-source-outcome.json)

마지막 두 채점에서 VM 대기 한도에 도달했다. 보호 로그의 요약 진단은 두 과제 모두 판정 단계의 `DEV_EVALUATOR_UNAVAILABLE`을 기록했고, 두 VM의 호스트 프로세스 종료를 확인했다. 두 슬롯의 독립 판정은 미확정으로 보존했다. [DEV-04 2차 채점 영수증](../../results/followup-dev04-source-2/runs/c8ac1a08-c35f-4a72-9aaa-2671d0a72d3b/independent-judge-receipt.json) · [DEV-05 2차 채점 영수증](../../results/followup-dev05-source-2/runs/862ff10a-f891-410f-ba10-94a1eb8b41eb/independent-judge-receipt.json) · [채점 환경 진단](../../results/followup-dev-readiness/dev04-dev05-second-source-judge-diagnostics.json)

사전 순서대로 Dev 과제 가족 6개의 source 슬롯 12건을 실행했다. 최종 공개 검사는 12건 모두 통과했고 독립 판정은 `PASS` 7건, `FAIL` 0건, 미확정 5건이었다. source 실행에서 관측한 모델 토큰은 533,320개이며 12건의 워크플로 시간 합계는 423.168초다. 적격 자연 실패 체크포인트는 0건으로 평가 준비 기준 후보 4건에 미달했다. 실제 B–E 복구 분기와 복구 효과를 추정할 쌍은 0건이다. [전체 슬롯과 판정 집계](../../results/followup-dev-readiness/dev-checkpoint-pilot-source-summary.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.remaining_dev_preflight DEV-04 --output-dir results/followup-dev04-preflight
python -m benchmarks.followup.remaining_dev_preflight DEV-05 --output-dir results/followup-dev05-preflight
```

### 종료 후 재집계와 평가기 진단

예정 순서와 실행 12건을 맞추고, source 결과·워크플로 보고서·독립 채점 영수증을 각각 SHA-256으로 검증해 재집계했다. 1차는 독립 PASS 4/6건, 2차는 3/6건이다. 유효한 판정 안의 통과율은 7/7이다. 예정 12건을 분모로 놓고 미확정 5건을 모두 실패 또는 모두 성공으로 가정하면 각각 7/12(58.3%)와 12/12(100%)다. 이 범위는 결측 가정에 따른 기술 통계다. 적격 상태가 나온 과제 가족은 0/6이며, paired D−B 점추정과 신뢰구간은 모두 산출 불가다. 모델 토큰 관측은 12/12건이고 통화 단위 비용 기록은 0/12건이다. [재집계 결과](../../results/followup-dev-readiness/dev-checkpoint-pilot-analysis.json)

| 미확정 슬롯 | 마지막 영수증 사유 | 원인 확인 범위 |
| --- | --- | --- |
| DEV-04 1차 | `GUEST_RESULT_INCOMPLETE` | 같은 재채점의 `job_sha256`으로 연결한 진단에 공개 Docker 점검의 `TimeoutExpired`가 기록됐다. 해당 시도는 비공개 판정 전에 종료됐다. |
| DEV-05 1차 | `GUEST_TIMEOUT` | 호스트 대기 한도에 도달했다. 마지막 시도의 실패 단계는 미확인이다. |
| DEV-03 2차 | `GUEST_RESULT_INCOMPLETE` | 판정 단계에서 `DEV03_EVALUATOR_UNAVAILABLE`이 기록됐다. 같은 패치의 호스트 공개 재생은 통과했다. |
| DEV-04·05 2차 | `GUEST_TIMEOUT` | 두 VM의 판정 단계에서 `DEV_EVALUATOR_UNAVAILABLE`이 기록됐다. 구체 예외와 판정 결과는 미확인이다. |

공개 격리 VM을 새로 두 번 부팅해 고정 Docker 이미지에서 DEV-03·04·05의 기준 코드와 기존 공개 사례를 반복한 40행 요청을 과제별 두 번 실행했다. DEV-04와 DEV-05가 각각 첫 실행이 되도록 순서를 바꿨다. 6회 모두 예상한 공개 기능 실패와 회귀 통과를 반환했고, 5초 제한으로 호출한 worker의 정리 포함 경과 시간은 1.041–3.448초였다. 두 VM은 정상 종료됐다. 네트워크 장치·호스트 공유 폴더·비공개 보관함을 사용하지 않았고 모델 호출은 0회였다. 공개 점검은 평가기의 기준 동작을 재현했다. 나머지 미확정 4건은 세부 원인 검토가 필요하다. [공개 VM 점검 기록](../../results/followup-dev-readiness/dev-checkpoint-public-evaluator-vm-probe.json) · [로컬 점검 스크립트](../../results/followup-dev-readiness/public-evaluator-vm-probe.py) · [DEV-04 마지막 재채점 진단](../../results/followup-dev-readiness/dev04-frozen-judge-retry-diagnostic-v3.json) · [DEV-03 2차 진단](../../results/followup-dev-readiness/dev03-second-source-judge-diagnostic.json)

저장소 루트에서 아래 명령으로 같은 분석 파일을 다시 만들고 바이트 일치를 확인한다. 입력과 출력은 로컬 실험 기록을 사용한다.

```powershell
python -m analysis.followup_pilot_analysis
python -m analysis.followup_pilot_analysis --verify
```

후속 독립 채점은 EP §5에 따라 큐레이터가 환경 오류와 재시도 적격성을 확인한 뒤 새 승인에 연결한다. 자연 실패 비교는 다음 Dev 버전에서 새 과제 후보와 실행 한도를 사전 검토해야 한다. 이번 12건에서는 자연 실패 비교에 필요한 분기 입력을 확보하지 못했다.

### 미확정 5건 독립 검토 자료

미확정 슬롯 5건의 승인 매니페스트 해시, 동결 패치, 원래 실행 보고서, 이전 시도와 마지막 영수증을 연결했다. 동결 패치를 각각 별도의 공개 기준본 사본에 재적용해 원래 최종 스냅샷과 모두 일치하는 것을 확인했다. DEV-04 1차의 공개 Docker 시간 초과는 마지막 영수증의 job 해시와 연결된다. DEV-04·05 2차의 보호 진단은 과제와 회차 수준에서 연결된다. 비공개 검사 실행과 신규 채점 시도는 각각 0회다. 리뷰어, 책임 분류와 재시도 승인 참조는 미확정으로 남겼다. [로컬 독립 검토 자료](../../results/followup-dev-readiness/dev-checkpoint-independent-review-packet.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m analysis.followup_judge_review
python -m analysis.followup_judge_review --verify
```

### 운영자 승인 이후 재점검

2026-12-07 운영자 승인을 남은 로컬 실행 범위에 연결했다. 신규 DEV-07·08은 초안 순서에 따른 B source 최대 4슬롯, 슬롯당 초기 모델 호출 1회, 호출 시간 최대 105초, 추가 결제 0원으로 범위를 정했다. 운영자 승인은 기록됐으며 실제 시작에는 비작성자 검토와 두 과제의 제한 평가 매니페스트 확인이 남아 있다. [운영자 승인 기록](../../configs/followup/dev-operator-approval-20261207.json)

기존 미확정 5건의 정확한 동결 패치를 공개 오프라인 VM에 재적용했다. 동일 Docker 이미지 및 5초 worker 제한에서 다섯 패치 모두 공개 기능·회귀 검사에 통과했고 VM은 정상 종료했다. 이 점검에는 공개 사례와 동결 제출 모듈만 사용했다. DEV-04 1차 슬롯은 별도로 이전 시도의 공개 Docker 시간 초과 증거, 원래 평가 요청·패치, 매니페스트 해시를 재채점 검토 자료로 묶었다. 나머지 4건은 독립 채점 실패의 원인이 미확정이다. [동결 패치 공개 VM 점검](../../results/followup-dev-frozen-public-vm/offline-public-9f1d27b510804c0cb68fada32e099bb9.json) · [DEV-04 재채점 검토 자료](../../results/followup-dev-readiness/dev04-first-recheck-eligibility/review-handoff.json)

보호 채점기의 읽기 전용 상태 확인 결과, 등록된 채점 슬롯은 DEV-03·04·05의 2차 source로 이미 채점 시도가 기록돼 있다. DEV-04 1차의 새 재채점에는 큐레이터의 재시도 적격성 확인과 보호 채점기 등록이 남아 있다. 신규 모델 호출과 비공개 재채점은 각각 0회였다. [보호 채점기 상태 기록](../../results/followup-dev-readiness/post-approval-curator-capability.json)

## 난도 보정과 천장 효과 점검

- 첫 번째 점검 지표는 공통 source에서의 **적격 자연 실패 확보율**이다. 시작부터 쉽게 풀리는 과제가 많으면 오래된 체크포인트를 재사용하는 대신 여러 저장소의 새 과제 가족과 공통 공개 검사로 Dev 후보군을 보강한다. 서로 다른 코드 경계를 거치는 변경 후 회귀·반복 실패 과제에 대해 목표 모델과 예산에서 확보율을 확인한다.
- 두 번째 점검 지표는 동일 상태에서 **B의 최종 독립 판정 복구율**이다. 초기 실패를 확보해도 B가 90%를 복구하면 최대 개선 폭은 +10%p다. 반대로 두 정책이 거의 모두 실패하는 과제군에서는 개선을 관측하기 어렵다. 추가 Dev 가족의 난도 자료로 B 복구율이 대략 40–70%인 범위를 보정 후보로 삼는다. 이 범위는 운영 제안이며, 소수 관측이면 분자·분모와 불확실성을 함께 보고한다. 앞 단계의 상태 4개는 경로 확인에 사용한다.
- Dev에서 정한 난도 층의 구성 및 평가 과제 편입 기준은 새 평가용 과제의 분기 실행 전에 고정한다. 평가 결과에는 B가 쉽게 복구한 표적 상태와 D/E가 일반 재시도로 전환된 상태도 포함한다. 과제 유형별 확보율과 D−B 비교 분모를 전체 집계와 함께 보여 준다.

### 추가 Dev 후보 DEV-07·08 공개 사전 검증

BENCHMARK_SPEC §4.3의 예약 슬롯을 사용해 미리보기 정책 우선순위와 대시보드 레이아웃 버전 마이그레이션을 두 모듈짜리 Python 과제로 구성했다. 첫 Dev 여섯 과제와 자체 Main 공개 카탈로그에서 같은 결함 가족은 찾지 못했다. 각 과제에서 기준본과 공개 참조 수정을 두 번씩 실행했고, 대안 수정은 모두 통과했다. 부분 수정은 DEV-07에서 회귀 검사, DEV-08에서 기능 검사가 잡았다. 고정 Docker 이미지에는 공개 코드와 검사만 전달했다. [DEV-07 요구사항](../../benchmarks/followup/DEV-07/task.json) · [DEV-08 요구사항](../../benchmarks/followup/DEV-08/task.json)

| 합성 재생 | 관측 trigger | B·C | D·E |
| --- | --- | --- | --- |
| DEV-07 · 상속 처리 중 명시적 `False` 유실 | T3 | `GENERIC_RETRY` | `REVIEW_REGRESSION` |
| DEV-08 · 일부만 마이그레이션하는 수정 뒤에도 빈 목록 실패가 반복 | T1 | `GENERIC_RETRY` | `GENERIC_RETRY` |
| DEV-08 · 코드 변경 없이 동일 공개 실패 반복 | T1 | `GENERIC_RETRY` | `RELOCALIZE` |

각 행에서 B–E는 같은 스냅샷, 검사 이력과 잔여 예산을 사용했고 새 세션에서 복구 지침을 받았다. DEV-08 부분 수정에서 그래프가 찾은 유일한 재탐색 후보는 이미 수정한 `layout.py`였다. 이 경우 전략이 일반 재시도로 전환됐다. 변경이 없는 대조 실행에서는 같은 의존 경로를 근거로 `layout.py`를 재탐색 대상으로 전달했다. 합성 분기 12회의 공개 검사는 미리 정한 수정으로 모두 통과했다. 실제 모델 호출과 자연 체크포인트는 각각 0건이다. [공개 재생 결과](../../results/followup-dev-candidates-v2/preflight-c6d481929c954bccb076351eaab03000.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev_candidates_preflight --output-dir results/followup-dev-candidates-repro
```

두 가족을 과제별 최대 2회 시도하는 순서를 검토 초안에 기록했다. 이번 초안이 확보할 수 있는 과제 가족은 최대 2개다. 기존 평가 준비 기준 후보는 서로 다른 4개 가족을 요구한다. 비작성자 검토, 독립 판정 경계 확인과 별도 실행 승인은 대기 상태다. [Dev 후보 검토 초안](../../configs/followup/dev07-dev08-review-draft.json)

### DEV-07·08 공개 스냅샷 검사기

후속 검증에서 미리 등록한 정답이나 부분 수정 목록 외의 수정본을 처리하는 공개 검사기를 연결했다. 고정 Docker worker는 승인한 두 모듈을 스냅샷에서 읽고, 기준본의 공개 테스트를 실행한다. 테스트 파일 변경이나 추가 파일은 컨테이너를 시작하기 전 검출한다. 지원하지 않는 import나 문법은 미실행으로 남긴다. 오류 위치는 제출 스냅샷의 파일 해시와 줄 범위를 확인해 기록한다. 공개 요구와 지원 문법 범위는 실제 source 승인 전에 비작성자 검토를 받는다.

과제마다 스냅샷 6개로 기능·회귀 검사를 확인했다. 미등록 수정본 두 개는 모두 통과했고, 기준본의 기능 실패와 부분 수정의 예상 실패는 그대로 관측됐다. 지원 범위를 벗어난 import, 공개 테스트 변경, 파일 추가는 각각 미실행으로 기록했다. 새 검사기로 DEV-07의 T3와 DEV-08의 T1에서 B–E 합성 분기 총 8회를 재생했다. D·E는 각각 `REVIEW_REGRESSION`과 `RELOCALIZE`를 전달했다. 새 모델 호출과 자연 체크포인트는 각각 0건이다. [스냅샷 검사 기록](../../results/followup-dev-snapshot-check-v2/preflight-1938d97f244f40238b1e2ce6e46cdd1d.json) · [공개 검사기 검토 초안](../../configs/followup/dev07-dev08-snapshot-review-draft.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev_snapshot_preflight --output-dir results/followup-dev-snapshot-check-repro
```

### DEV-07·08 Windows 격리 사전 점검

두 과제의 작업 사본을 Codex CLI 0.166.0의 Windows MXC 프로필로 열었다. 사본의 공개 파일은 읽을 수 있었고, 두 코드 모듈과 작업 폴더는 쓰기가 가능했다. 과제당 사본 밖 7개 대상의 읽기·쓰기 접근과 호스트 루프백 접속이 차단됐다. 원본 스냅샷과 보호 파일 보존, 로컬 ChatGPT 로그인 상태, 프로세스 및 작업 사본 정리를 확인했다. [DEV-07 격리 기록](../../results/followup-dev-native-preflight/20777732-08f8-4744-8969-873b47f9fdcc/native-preflight.json) · [DEV-08 격리 기록](../../results/followup-dev-native-preflight/71d0a9c2-aab3-4c23-a45a-3e8998d2559e/native-preflight.json)

같은 사본으로 준비된 B source 진입점을 실행했다. DEV-07은 합성 T3, DEV-08은 합성 T1에서 초기 턴 한 번으로 멈췄고 복구 예약은 각각 0회였다. 모델 호출과 자연 체크포인트는 각각 0건이다. 검토 초안에 공개 검사기와 Windows 기록의 해시를 연결했다. 비작성자 검토, 큐레이터의 독립 채점 매니페스트·격리 증거, 실제 실행 한도 승인은 검토 대기다. [Windows 검증과 큐레이터 검토 초안](../../configs/followup/dev07-dev08-native-review-draft.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev_native_preflight --output-dir results/followup-dev-native-preflight-repro
```

### DEV-07·08 독립 평가기 공개 검증

평가기 초안은 동결 패치를 깨끗한 승인 기준본에 복원한 뒤 기능·회귀·필수 제약을 각각 판정한다. 수정 경로와 공개 함수 시그니처를 실행 전에 확인한다. 큐레이터 검사 묶음은 저장소와 패치 산출물 디렉터리 밖에서 SHA-256으로 검증한다. 각 사례는 인수와 기대 반환값 또는 `ValueError`를 가진다. 컨테이너에는 동결 모듈과 사례 입력만 전달하고, 기대값 비교와 판정 파일 기록은 평가기가 맡는다.

고정 Docker 이미지에서 두 과제의 공개 동결 패치 12건을 실제 채점했다. 과제별 기준본과 부분 수정은 실패했고 참조 수정과 대안 수정은 통과했다. 보호된 테스트 파일 또는 공개 함수 시그니처를 변경한 패치는 필수 제약 실패로 기록했고 이 경우 기능·회귀 검사는 미실행이었다. 실제 비공개 검사와 모델 호출은 각각 0회다. [호스트 공개 채점 기록](../../results/followup-dev-curator-public/preflight-a61132991a4f4c3393ef5f502222deaf.json)

네트워크 장치와 호스트 공유 폴더가 없는 공개 VM에 두 과제의 기준본·참조 수정·부분 수정·경로 위반 패치만 전달했다. 같은 동결 패치 8건을 각각 재적용해 채점했고, 기능·회귀·제약의 판정이 8건 모두 호스트 결과와 일치했다. 판정 파일을 VM 안에서 기록한 뒤 다시 읽어 패치와 매니페스트 해시를 대조했고 VM 정상 종료를 확인했다. 공개 검사 묶음만 실었으며 비공개 보관함은 연결하지 않았다. [오프라인 VM 공개 채점 기록](../../results/followup-dev-curator-public/offline-public-5d1f73e327184b5698ce1e1ce135ef31.json) · [로컬 VM 재생 스크립트](../../results/followup-dev-curator-public/public-curator-vm-preflight.py)

Windows source 격리 기록과 공개 평가 결과를 큐레이터 검토 초안에 연결했다. 실제 비공개 묶음과 격리 증거는 큐레이터가 별도 환경에서 확인하고 매니페스트를 승인해야 한다. 기존 Dev 미확정 5건도 독립 검토 대기 상태다. [큐레이터 인수인계 초안](../../configs/followup/dev07-dev08-curator-handoff-draft.json)

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m benchmarks.followup.dev_curator_preflight --output-dir results/followup-dev-curator-public-repro
```

## 평가용 자연 실패 체크포인트

1. **수집.** 독립 평가 과제의 source 순서·반복 상한·예산·초기 정책을 동결한다. 첫 T1–T4 적격 지점에서 정지한다. 표적 상태는 분기 전 공통 공개 기록에서 판정한다. T3 또는 T1/T2이며, 실패한 공개 테스트 함수 ID와 검증한 저장소 내 traceback 위치 또는 사전 고정한 공개 코드 대응 정보가 있어야 한다. 같은 source에서 T4가 먼저 적격이면 그 상태를 표적 외로 기록한다. 정상 완료, 표적 외 실패, 미관측, 수집 불가, 인프라 장애도 각각 집계한다. 인위적으로 만든 실패는 합성 검증 기록으로 보존한다.
2. **분기.** 표적 상태를 동결된 순서로 채택한다. 독립 과제 가족당 첫 상태 1개를 주 분석 단위로 계획한다. 각 상태에 B–E를 배정하고 분기 순서를 사전에 균형화한다. 모든 분기는 새 작업공간·새 세션, 같은 패치 스냅샷·공통 공개 이력·필수 지침·모델 설정·도구 접근·잔여 예산에서 복구로 시작한다. 분기마다 정책이 선택하는 패키지와 전략은 각 조건의 기존 resolver에 따른다. D/E가 일반 재시도로 전환되거나 지시를 따르지 않아도 원래 배정에 남긴다.
3. **판정.** 패치 동결 뒤 분기와 분리된 평가기가 기능·회귀·필수 제약을 판정한다. 결과는 모든 예정 슬롯과 연결한다. source 비용은 한 번 계상하고 분기별 시간·토큰·성공당 토큰을 따로 계산한다. 분석 전에 적격 기준, 목표 수, 최대 시도 수, 결측·중단 규칙을 승인한다. 결과를 보면서 표본 수나 과제 구성을 조정하지 않는다.

## 효과 판단과 규모

- **주 결과:** 동일 표적 상태에서 `D의 독립 판정 복구율 − B의 독립 판정 복구율`. D만 성공과 B만 성공한 쌍을 각각 보고한다. 과제 가족 단위 paired bootstrap 10,000회와 95% 구간을 사용하고, 표본이 작으면 기술 통계와 쌍별 결과를 제시한다. 저장소가 소수일 때는 저장소별 결과와 한 저장소를 제외하는 민감도 분석을 계획한다. 유효하지 않은 쌍은 EP §11.2에 따라 예정 분모·결측 사유·대비의 민감도를 보고한다.
- **실용적 개선 기준 후보:** D−B 점추정 +15%p 이상, 95% 구간 하한 0%p 초과, 성공당 토큰 추가 비용이 사전 승인 상한 이내. +15%p는 점추정 판단선이다. 개선이 최소 +15%p라고 주장하려면 구간 하한도 +15%p 이상이어야 한다. 구간이나 비용 자료가 판단에 불충분하면 해당 결론을 보류한다.
- **표본 설계:** 파일럿 후 목표 효과, 두 조건의 판정이 갈릴 확률, 적격 상태 수집률, 과제 가족·저장소 군집, 결측률을 반영해 동결한다. 규모 참고로 독립 쌍을 가정한 양측 exact McNemar 계산에서 참 효과 +15%p, 판정 불일치율 30%라면 약 112쌍에서 5% 유의수준으로 약 80%의 검정력을 얻는다. 같은 효과에서 불일치율 50%를 가정하면 약 183쌍이다. 이 계산은 0 대비 차이 검출의 예시이며, 실제 paired 구간 판단 기준에 맞춘 시뮬레이션과 군집·결측 보정이 필요하다. 현재 과제 수로는 Dev 검증이나 소규모 탐색을 먼저 진행한다.
- **모집 규모와 실행 예산:** 표본은 분기 수가 아니라 서로 다른 평가 과제 가족의 유효 체크포인트 수로 센다. 예를 들어 가족 단위 표적 상태 확보율이 50%면 112개를 확보하기 위한 기댓값은 후보 224개 가족이다. 112개 체크포인트의 B–E는 448개 분기이며 source 시도는 별도다. 실제 승인안은 확보율의 불확실성, 결측과 저장소 군집을 반영한 여유분을 담는다. 실행 예산이 목표에 못 미칠 때는 탐색적 규모와 보고 범위를 동결 시점에 정한다.
- **보조 결과:** 같은 상태의 E−B, E−C, E−D와 유형별 전략의 선택·전달·수행, 첫 복구 뒤 공개 검사 변화, 획득률과 추가 비용을 함께 기록한다. 유형별 전략이 실제 전달된 사례만의 성공률은 경로 설명에 사용한다.
- **개별 기여:** 유형별 지시 자체의 효과는 AB2에서 동일 스냅샷과 동일 공개 증거 패키지를 두고 지시만 바꿔 측정한다. 그래프 연결 자체의 효과가 필요하면 AB1을 별도 동결한다.

## AAH 통합 정책의 후속 검증

그래프 복구의 주 비교는 첫 실패 이후 효과를 평가한다. 초기 DCC를 포함한 전체 시스템의 효과를 주장하려면 별도 승인·동결한 신규 과제에서 시작부터 A–E를 실행한다. 이 실험은 Dev에서 A의 첫 턴 해결률과 B/C/D의 최종 성공률을 점검해 난도 구성을 정한다. 성공률의 주 비교 P-R3은 E−C와 E−D가 모두 우위인지 평가하고, E−B는 일반 재시도 대비 운영 효과로 함께 보고한다. DCC의 효율성 주장은 P-R1에서 C−B의 성공당 토큰과 성공률·필수 제약 준수를 함께 비교한다. 효과가 확인되면 관측된 과제 범위와 모델·런타임 설정을 함께 명시한다.

## 관련 계약

- [실험 설계 §7–8](EXPERIMENT_DESIGN.md) · 공통 실패 수집, 분기, AB1·AB2
- [평가 프로토콜 §11](EVALUATION_PROTOCOL.md) · P-R2·P-R3, paired 분석, 결측과 민감도
- [벤치마크 명세 §11](BENCHMARK_SPEC.md) · 과제 품질과 BQ14
- [방법론 §9](../research/METHODOLOGY.md) · 기존 유형별 전략 선택 규칙
- [결과 분석 §2.5](../reports/RESULTS_ANALYSIS.md) · Main v2의 그래프 진단과 일반 재시도 전환 기록
