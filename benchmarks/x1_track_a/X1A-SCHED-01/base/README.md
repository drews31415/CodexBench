# cronlib — 작업 스케줄러 라이브러리

순수 Python(표준 라이브러리만) cron 스케줄러다. 실제 시간을 기다리지 않고 `tick(now)`로 시뮬레이션 시간을 진행한다. 모든 모듈은 저장소 최상위에 있다. 시간은 분 단위의 naive UTC `datetime`이고, 문자열 형식은 `YYYY-MM-DDTHH:MM`이다. 요일은 cron 번호(일요일 0)를 쓴다.

| 모듈 | 역할 |
| --- | --- |
| `service.py` | 모든 구성 요소를 묶는 `SchedulerService` |
| `timeutil.py` | 시간 변환·요일·분 계산 공유 헬퍼 |
| `cronexpr.py` | cron 식 파싱, 일치 판정(`day_matches`), 다음 실행 시각 |
| `planner.py` | 기간 안의 실행 시각 목록(`occurrences`), 여러 작업의 예정 목록 |
| `jobs.py` | 작업 정의와 레지스트리(동시성 키, 제한 시간, 선행 작업) |
| `runqueue.py` | 예정 실행 큐(시각, 작업 이름 순) |
| `blackout.py` | 실행 금지 시간대와 `next_open` |
| `locks.py` | 동시성 키 잠금(lease) |
| `executor.py` | 한 번의 실행: 잠금, 명령 호출, 결과 기록 |
| `scheduler.py` | 계획과 처리 순서, 금지 시간대·선행 작업 검사 |
| `history.py` | 실행 기록과 상태 값 |
| `sched_errors.py` | 예외 |

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.

## 현재 과제

cron 식의 날짜 규칙을 표준 cron과 맞춘다. (1) 일(day-of-month) 필드와 요일(day-of-week) 필드가 모두 제한된 경우, 날짜는 일 필드나 요일 필드 중 하나만 맞아도 일치한다(OR). 필드 글자가 "*"로 시작하면("*/2" 포함) 그 필드는 제한되지 않은 것으로 보며, 이때는 지금처럼 두 필드가 모두 맞아야 한다. 예: "0 9 1 * MON"은 매월 1일과 모든 월요일 9시, "0 0 */2 * MON"은 홀수 날인 월요일. (2) 요일 필드에서 7은 일요일(0)과 같다. 범위와 단계에도 쓸 수 있다("5-7"은 금·토·일). 요일 집합(CronExpr.weekdays)에는 0-6만 들어간다. (3) 날짜 규칙을 쓰는 모든 곳의 결과가 같아야 한다: CronExpr.matches, next_after, planner.occurrences, next_runs, runs_per_day, common_times, upcoming. (4) 바뀌지 않는 것: 분·시·월 필드, 이름(MON, JAN 등)과 매크로, 범위 밖 값의 CronSyntaxError(요일 8 이상 등), describe()의 형식.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. cronexpr.py, planner.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
