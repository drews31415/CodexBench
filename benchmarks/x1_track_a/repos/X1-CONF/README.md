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
