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

사용자 이름 정규화를 유니코드 기준으로 바꾼다. identity.normalize_username(name)은 NFKC 정규화, str.casefold(), 앞뒤 공백 제거를 이 순서로 적용한 값을 돌려준다. 길이(3–32자)와 허용 문자(a-z, 0-9, '.', '_', '-') 검사는 지금처럼 이 정규화 결과에 적용한다. 그 결과 UserStore의 중복 검사, find/get 조회, 로그인과 잠금 처리는 전각 문자, 합자, 'ß'처럼 정규화하면 같아지는 이름을 같은 계정으로 본다. 감사 로그도 같은 규칙을 따른다: AuditLog.record는 이벤트의 username에 정규화한 이름을 저장하고, AuditLog.for_user(name)는 username이 정규화한 name과 같은 이벤트를 순서대로 돌려준다. 다음은 바꾸지 않는다: User.username(표시 이름)은 등록 때 입력한 문자열에서 앞뒤 공백만 뺀 값이다. identity.normalize_email은 지금처럼 로컬 부분을 그대로 두고 도메인만 앞뒤 공백 제거와 str.lower()로 바꾼다(casefold나 NFKC를 쓰지 않는다). 감사 이벤트의 순번·시각·이벤트 이름·세부 정보는 지금과 같다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. identity.py, audit.py, users.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
