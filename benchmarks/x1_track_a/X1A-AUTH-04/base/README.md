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

역할 권한에 거부 규칙과 상속 순환 검사를 넣는다. (1) '!'로 시작하는 권한 문자열(예: '!doc:delete', '!doc:*')은 거부 규칙이다. '!' 뒤의 패턴은 policy.matches와 같은 규칙으로 권한에 맞춘다. 거부 규칙 패턴에는 ':own' 접미사를 쓰지 않는다. Policy.is_allowed(user, permission, resource)는 사용자의 모든 역할에서 상속까지 포함해 모은 권한 가운데 거부 규칙이 하나라도 permission에 맞으면 False를 돌려준다. 거부는 그 규칙이 어느 역할, 어느 상속 단계에 있든 모든 허용 규칙(':own' 규칙 포함)보다 우선한다. 거부 규칙이 맞지 않으면 지금 동작과 같다. Policy.authorize와 이를 쓰는 SessionManager.require, AuthService.can, AuthService.api_key_allows도 같은 결정을 따른다. (2) RoleRegistry.extend(name, inherits)가 상속 순환(자기 자신을 상속하는 경우 포함)을 만들게 되면 RoleCycleError를 내고 레지스트리를 바꾸지 않는다. 두 부모가 같은 조상을 공유하는 다이아몬드 상속은 순환이 아니며 지금처럼 허용한다. (3) RoleRegistry.expand와 permissions_for는 지금처럼 거부 규칙 문자열('!' 포함)도 결과 집합에 그대로 넣는다. policy.matches의 동작과 토큰 범위·API 키 범위 검사, define·grant·get·ancestors의 동작은 바꾸지 않는다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. roles.py, policy.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
