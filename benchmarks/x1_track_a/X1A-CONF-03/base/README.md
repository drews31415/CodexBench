# layerconf — 계층형 설정 라이브러리

순수 Python(표준 라이브러리만) 설정 라이브러리다. 여러 설정 텍스트(계층)를 순서대로 합치고, 환경 변수를 적용하며, `${경로}` 참조를 풀고, 스키마로 검증한다. 모든 모듈은 저장소 최상위에 있다.

| 모듈 | 역할 |
| --- | --- |
| `config.py` | `Config`: 적재 순서, 읽기, 덤프, 비교, 출처 |
| `paths.py` | 점 경로(`db.replicas.0.host`)로 트리를 읽고 쓰는 공유 헬퍼 |
| `loader.py` | 설정 텍스트 형식과 `!unset` 표시 |
| `layers.py` | 계층과 병합 규칙 |
| `profiles.py` | 프로필별 계층 선택 |
| `interpolate.py` | `${...}` 참조 |
| `envmap.py` | `APP__DB__HOST` 형식의 환경 변수 |
| `coerce.py` | 값 종류와 텍스트 변환 공유 헬퍼 |
| `conf_schema.py` | 스키마(종류, 기본값, 선택지, 비밀 표시) |
| `redact.py` | 비밀 값 가리기 |
| `diff.py` | 두 설정의 차이 |
| `dump.py` | 설정 텍스트로 다시 쓰기 |
| `conf_errors.py` | 예외 |

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.

## 현재 과제

참조로 만들어진 값에 섞인 비밀이 어떤 출력에도 드러나지 않게 한다. (1) 설정 값은 다음 중 하나면 비밀이다: (a) 스키마 필드가 secret으로 표시한 경로, (b) 키가 SECRET_WORDS 중 하나로 끝나는 경로, (c) 새 규칙: 원래 텍스트가 비밀 경로를 ${...}로 참조했거나, 비밀 값을 담은 섹션을 참조했거나, (c)로 비밀이 된 다른 값을 참조한 설정(몇 단계를 거쳐도). 참조 정보는 Config.refs를 쓴다. (2) Config.secrets()는 (a)(b)(c)의 경로를 모두 돌려준다. 어떤 경로는 그 자신이나 그 상위 경로가 secrets()에 있으면 비밀로 본다. (3) 비밀 값은 어떤 출력에도 그대로 나오지 않는다: as_dict(redacted=True), dump(), lines(), report(), diff(). diff에서는 added, removed, changed 모두 비밀 경로의 값을 MASK로 보여 주고, 비밀 값이 바뀐 것도 변경으로 나열한다. 두 설정 중 어느 한쪽에서라도 비밀인 경로는 비밀로 본다. (4) 바뀌지 않는 것: 이름과 스키마로 정해지는 비밀, MASK 값, 비밀이 아닌 값의 출력, diff의 정렬·줄 형식·summary, redact(tree, secrets)와 is_secret_key의 의미.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요(선택 인자 추가는 허용). redact.py, diff.py, config.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
