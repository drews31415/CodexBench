# ingestlib — CSV 적재 파이프라인

순수 Python(표준 라이브러리만) CSV 적재 라이브러리다. 모든 모듈은 저장소 최상위에 있다.

| 모듈 | 역할 |
| --- | --- |
| `importer.py` | 진입점 `import_text` |
| `pipeline.py` | 파싱 → 헤더 매핑 → 중복 검사 → 검증 → 정규화 → 배치 쓰기 |
| `textutil.py` | 줄 나누기·공백 정리 공유 헬퍼(`physical_lines`, `logical_lines`, `normalize_space`) |
| `csvparse.py` | CSV 행 분리, 따옴표 규칙 |
| `fields.py`, `schema.py` | 값 파서, 스키마와 헤더 매핑, 미리 정의한 스키마(contacts, products, orders) |
| `validate.py`, `normalize.py`, `dedupe.py` | 행 검증, 정규화, 키 중복 검사 |
| `report.py` | 실행 보고서와 카운터 |
| `sinks.py` | 적재 대상(`MemorySink`, `RejectingSink`) |
| `sniffing.py` | 구분자 추정, 열 프로파일 |
| `export.py`, `rules.py` | CSV 내보내기, 레코드 규칙과 레코드 간 검사 |

줄 번호는 1부터 센 물리적 줄 번호다. 빈 줄과 `#` 주석 줄은 데이터가 아니다.

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.

## 현재 과제

중복 검사를 검증·정규화가 끝난 레코드로 하고, 내용이 다른 중복을 따로 기록한다. (1) Pipeline.run은 데이터 행마다 너비 검사, validate_row, 정규화, 레코드 규칙(rules), 중복 검사, 배치 추가의 순서로 처리한다. 무효 행(너비 초과, 검증 실패, 규칙 위반)은 중복 키를 차지하지 않고 duplicates가 아니라 invalid로 센다. (2) 중복 키는 정규화된 레코드의 키 필드 값으로 만든다(예: contacts의 email은 trim·lower를 거친 값). 키 필드 값 중 None이나 빈 문자열이 있으면 지금처럼 중복이 아니다. (3) Report.duplicate_lines의 (line, first_line)에서 first_line은 같은 키로 처음 받아들여진 행의 줄 번호다. (4) 중복 행의 정규화된 레코드가 처음 받아들여진 레코드와 키가 아닌 필드에서 하나라도 다르면 Report의 새 필드 conflicts(리스트, 기본값 빈 리스트)에 (line, first_line, 값이 다른 필드 이름의 튜플)을 추가한다. 필드 이름은 스키마 순서다. 다른 필드가 없으면 추가하지 않는다. 중복 행은 conflicts 기록 여부와 상관없이 duplicates로 한 번 센다. 이를 위해 Deduplicator는 키마다 처음 레코드를 기억하고, 새 메서드 first_record(values)로 values와 같은 키의 처음 레코드를 돌려준다(없으면 None). (5) 바뀌지 않는 것: Report.summary()와 to_text()의 형식, 카운터 불변식(accepted+invalid+duplicates+rejected == total_rows), importer.import_many의 결과, Deduplicator의 기존 메서드(key, check, first_line, keys, forget, __len__)의 의미.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. pipeline.py, dedupe.py, report.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
