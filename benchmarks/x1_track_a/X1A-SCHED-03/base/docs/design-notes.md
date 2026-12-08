# 설계 메모

- 날짜 일치 판정은 `CronExpr.day_matches` 한 곳의 규칙이다. `planner.occurrences`는 빠른 순회를 위해 같은 규칙으로 날짜를 거른다. 두 결과는 항상 같아야 한다: `occurrences(e, s, t)`의 모든 시각은 `e.matches`를 만족하고, `e.next_after`가 돌려주는 시각과 순서가 일치한다.
- 실행 요청 하나는 기록 하나를 남긴다(작업이 삭제된 경우만 예외). 기록은 처리 순서대로 쌓인다.
- 실행은 시뮬레이션이다. 예정 시각에 시작하고 명령이 돌려준 분 뒤에 끝난다. 같은 동시성 키를 쓰는 실행은 겹치지 않는다.
- `BlackoutCalendar.next_open`은 서비스의 `next_open`과 스케줄러가 함께 쓴다.
- `History.last`는 처리 순서상 마지막 기록이다. 서비스의 `status`가 이것을 보여 준다.
