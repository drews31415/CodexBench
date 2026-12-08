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

## 현재 과제

역할이나 비밀번호가 바뀌면 그 사용자에게 그 전에 발급된 토큰을 모두 무효화한다. users.UserStore에서 사용자의 역할 집합을 실제로 바꾸는 호출(set_roles, add_role, remove_role)과 set_password_hash가 대상이다. 무효화된 토큰으로 SessionManager.authenticate를 부르면 TokenRevoked가 나야 하고, 이를 쓰는 SessionManager.require와 AuthService.can도 그 토큰을 거부한다. 시계가 움직이지 않은 같은 초 안에서도 변경 전에 발급된 토큰은 거부되고 변경 후에 발급된 토큰은 유효해야 한다. 역할 집합이 그대로인 호출(이미 가진 역할 추가, 없는 역할 제거, 같은 집합으로 교체)은 토큰을 무효화하지 않는다. 다음은 지금 동작을 유지한다: 다른 사용자의 토큰, 로그인 성공·실패와 잠금 처리(이것들은 토큰을 무효화하지 않는다), logout, 만료·서명 검사. TokenService.verify가 돌려주는 claims에는 기존 claim(sub, iat, exp, jti, scopes)이 지금 값 그대로 있어야 하며, claim을 더 넣는 것은 허용한다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. users.py, tokens.py, sessions.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
