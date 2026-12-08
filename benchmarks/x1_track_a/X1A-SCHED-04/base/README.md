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

선행 작업(after) 검사를 같은 예정 시각 기준으로 바꾸고, 같은 시각 안에서는 선행 작업을 먼저 처리한다. (1) after가 있는 작업의 예정 시각 t 실행은 모든 선행 작업에 예정 시각이 t인 success 기록이 있을 때만 실행된다. 그렇지 않으면 upstream_failed로 기록하고 detail은 after 순서상 t의 success 기록이 없는 첫 선행 작업 이름이다. 다른 시각의 success는 인정하지 않는다(선행 작업이 t에 예정되지 않은 경우 포함). (2) 같은 예정 시각의 실행들은 다음 규칙으로 처리한다: 아직 처리되지 않은 같은 시각의 선행 작업 실행이 없는 실행들 중 작업 이름이 가장 앞선 것을 하나씩 처리한다. 예: 모두 같은 시각에 a, c, d와 "c 다음 b"가 있으면 a, c, b, d 순서다. 다른 시각의 실행은 지금처럼 시각 순서다. (3) History에 find(name, scheduled_for)를 추가한다. 그 작업과 예정 시각의 기록 중 마지막에 추가된 것을 돌려주고, 없으면 None이다. (4) 바뀌지 않는 것: History.last의 의미(서비스 status가 사용), 금지 시간대와 잠금 처리, 선행 작업이 없는 작업들의 순서, RunQueue의 기존 메서드(push, peek, pop, pop_due, pending, discard)의 의미.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. scheduler.py, history.py, runqueue.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
