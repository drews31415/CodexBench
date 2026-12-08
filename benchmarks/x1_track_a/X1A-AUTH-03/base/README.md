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

로그인할 때 저장된 비밀번호 해시를 현재 정책으로 올린다. (1) hashing.PasswordHasher.verify는 지금 형식 pbkdf2_sha256과 함께 예전 형식 pbkdf2_sha1도 검증한다. 예전 형식도 '알고리즘$반복 횟수$salt$digest'의 네 필드(salt와 digest는 패딩 없는 base64url)이고 digest는 PBKDF2-HMAC-SHA1이다. 그 밖의 알고리즘은 지금처럼 ValueError다. (2) PasswordHasher.needs_rehash(encoded)는 알고리즘이 pbkdf2_sha256이 아니거나 반복 횟수가 정책(self.iterations)보다 작을 때만 True다. 정책보다 큰 반복 횟수는 그대로 둔다. (3) SessionManager.login이 비밀번호 확인에 성공했고 needs_rehash가 True이면, 같은 비밀번호를 현재 정책으로(hasher.hash) 다시 해시해 그 사용자의 password_hash로 저장하고, 감사 이벤트 password_rehashed를 그 로그인의 login 이벤트보다 먼저 기록한다. 이 재해시는 이미 발급된 토큰을 무효화하지 않는다. 로그인이 실패하거나(틀린 비밀번호, 잠김, 비활성) needs_rehash가 False이면 해시를 바꾸지 않고 password_rehashed도 기록하지 않는다. change_password는 지금처럼 이전에 발급된 토큰을 무효화한다. 로그인 실패 횟수·잠금, 토큰 발급, 다른 감사 이벤트는 지금과 같다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. hashing.py, sessions.py, users.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
