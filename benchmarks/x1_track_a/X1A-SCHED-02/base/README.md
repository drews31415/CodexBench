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

실행 금지 시간대(blackout)에 걸린 실행을 건너뛰지 않고 미룬다. (1) 예정 시각이 금지 시간대 안인 실행 요청은 skipped로 기록하지 않는다. 대신 history에 RunRecord(작업, 원래 예정 시각, 상태 "deferred", detail "blackout <창 label>")를 남기고, BlackoutCalendar.next_open(원래 시각)에 실행 요청을 다시 넣는다. history.py에 상수 DEFERRED = "deferred"를 추가하고 STATUSES에서 SKIPPED 바로 뒤에 둔다. (2) 같은 작업이 같은 시각으로 미뤄진 실행들과, 그 시각에 원래 예정된 같은 작업의 실행은 하나로 합친다. 그 시각에는 한 번만 실행되고, 그 RunRecord와 명령이 받는 RunContext의 deferred_from은 합쳐진 미룬 실행들 중 가장 이른 원래 시각이다. (3) next_open(moment)은 moment 이후(포함) 어떤 창에도 속하지 않는 첫 분을 돌려준다. 맞닿거나 겹치는 창, 자정을 넘는 연속(24:00에 끝나는 창과 다음 날 00:00에 시작하는 창)도 건너뛴다. 7일 안에 열린 분이 없으면 SchedError를 일으킨다. (4) 미룬 실행도 새 시각에 선행 작업·잠금 검사를 거친다. 새 시각이 현재 tick보다 뒤면 다음 tick까지 큐에 남는다. (5) 바뀌지 않는 것: 금지 시간대 밖의 실행, RunRecord.line()의 형식, parse_window, blocked_minutes, describe, 서비스의 next_open 형식.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. blackout.py, scheduler.py, history.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
