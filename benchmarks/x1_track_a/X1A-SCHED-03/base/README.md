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

동시성 키 잠금이 실패한 실행 때문에 영원히 남지 않게 한다. (1) Executor.execute는 동시성 키 잠금을 얻은 실행이 어떻게 끝나든 잠금을 돌려준다. 성공하면 지금처럼 끝난 시각(시작 + 명령이 돌려준 분)까지 잡고, 제한 시간을 넘기면(timeout) 시작 + timeout_minutes까지 잡으며, 실패하면(명령이 예외를 일으키거나 잘못된 분을 돌려주면) 즉시 놓는다. blocked 실행은 잠금을 얻지 않는다. (2) lease는 끝 시각 직전까지만 유효하다. 시각 t에 끝나는 lease의 키는 t에 다른 실행이 잡을 수 있다(Lease.active는 now < expires). acquire, holder, held, expire 모두 이 규칙을 따른다. 끝 시각이 없는 lease는 계속 유효하다. (3) 바뀌지 않는 것: 실행 상태와 detail 문자열("<key> held by <owner>", "stopped after N min" 등), lock_owner 형식, release와 hold_until의 의미, 알 수 없는 명령은 잠금을 잡기 전에 JobError를 일으키는 것.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. executor.py, locks.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
