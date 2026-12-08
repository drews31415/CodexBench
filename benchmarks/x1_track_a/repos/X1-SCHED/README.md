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
