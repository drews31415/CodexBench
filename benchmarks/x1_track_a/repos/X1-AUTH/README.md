# authlib — 작은 인증·인가 라이브러리

순수 Python(표준 라이브러리만) 인증 라이브러리다. 모든 모듈은 저장소 최상위에 있다.

| 모듈 | 역할 |
| --- | --- |
| `service.py` | 모든 구성 요소를 묶는 `AuthService` |
| `users.py` | 계정 저장소, 실패 횟수·잠금, 토큰 차단 시각 |
| `identity.py` | 사용자 이름·이메일 정규화(공유 헬퍼 `fold`) |
| `hashing.py` | PBKDF2 비밀번호 해시 |
| `tokens.py` | HMAC 서명 토큰 발급·검증 |
| `sessions.py` | 로그인·로그아웃·토큰 인증 |
| `roles.py`, `policy.py` | 역할 상속, 권한 매칭(공유 헬퍼 `matches`) |
| `apikeys.py` | API 키 |
| `audit.py` | 감사 로그 |
| `encoding.py` | base64url·정규 JSON·HMAC 공유 헬퍼 |
| `clock.py`, `randomness.py` | 결정적 시계·난수원 |

시간은 `ManualClock`, 난수는 `SequenceRandom`으로 주입하므로 모든 동작이 결정적이다.

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.
