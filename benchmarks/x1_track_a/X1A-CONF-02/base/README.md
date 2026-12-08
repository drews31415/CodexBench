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

${...} 참조를 최종 값 기준으로, 끝까지 풀어 준다. (1) Config.load의 순서를 계층 파싱, 병합, 환경 변수 적용, 참조 풀기, 스키마 적용으로 바꾼다. 참조는 환경 변수까지 반영된 최종 값을 본다. (2) 참조는 끝까지 풀린다. a가 b를 참조하고 b의 값에도 참조가 있으면 a에는 b를 다 푼 값이 들어간다. 값 전체가 참조 하나인 문자열은 다 풀린 값의 종류를 유지한다. 섹션 전체를 참조하면 그 섹션 안의 참조도 풀린 사본이 들어간다. (3) 순환 참조는 InterpolationError를 일으키고, 메시지에 순환을 이루는 경로들을 " -> "로 이은 사슬을 담는다. 예: a와 b가 서로를 참조하면 "a -> b -> a", 자기 자신을 참조하면 "a -> a". (4) "$${"는 이스케이프다. 결과에는 "${"가 남고 그 뒤는 참조가 아니다(예: "cost $${price}"는 "cost ${price}"). interpolate.references(text)도 이스케이프된 부분을 참조로 보지 않는다. (5) interpolate(tree)의 반환 형식 (새 트리, refs)와 refs의 의미(각 잎 경로가 직접 참조한 경로의 정렬된 목록)는 지금과 같고, Config.refs에 그대로 남는다. (6) 바뀌지 않는 것: 없는 경로 참조의 InterpolationError와 그 메시지("unknown reference ${x}"), 문장 안 참조의 str() 변환, expand와 dependents의 의미, 스키마 검증.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. interpolate.py, config.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
