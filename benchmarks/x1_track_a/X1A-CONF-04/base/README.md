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

환경 변수 값을 스키마 종류로 바꾸고 목록 인덱스를 지원한다. (1) envmap.apply_env는 스키마에 그 경로의 필드가 있으면(정확한 경로 또는 * 패턴) 변수 텍스트를 coerce.coerce(필드 종류, 텍스트)로 바꿔 넣는다. 스키마나 필드가 없으면 지금처럼 문자열이다. 바꿀 수 없으면 CoercionError를 일으키고 메시지에 변수 이름을 담는다. (2) 숫자로만 된 경로 조각은 paths.split_path처럼 목록 인덱스다. 그 자리가 목록이면 인덱스가 길이보다 작으면 그 항목을 쓰고, 길이와 같으면 뒤에 덧붙이며, 더 크면 ConfError다. 그 자리에 값이 없으면 새 목록을 만든다. env_entries가 돌려주는 경로 조각도 숫자 조각은 int다. 그래서 Config.origin은 목록 항목 경로(예: servers.1.port)에도 "env"를 돌려준다. (3) 변수는 경로 순서로 적용한다. 숫자 조각은 숫자로 비교한다(items.2가 items.10보다 먼저). (4) coerce.to_bool은 앞뒤 공백을 무시하고 대소문자 구분 없이 true/false, yes/no, on/off, 1/0을 받는다. Config.override도 같은 규칙을 쓴다. (5) 바뀌지 않는 것: 접두사와 "__" 구분, 조각 소문자화, describe_env의 형식, to_int·to_float·to_list의 의미, 스키마 검증이 텍스트를 바꾸지 않는 것.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. envmap.py, coerce.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
