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

무효 행의 문제를 한 번에 모두 보고하고 무효 행 수를 행 단위로 센다. (1) validate.validate_row는 첫 문제에서 멈추지 않고 스키마 순서로 모든 필드를 검사하여, 문제가 하나라도 있으면 (None, 모든 Issue의 리스트)를 돌려준다. Issue의 순서는 스키마 필드 순서다. 문제가 없으면 지금처럼 (record, [])이다. 필드 하나에는 Issue가 최대 하나다(필수 값 누락 또는 값 오류). (2) Report.invalid는 무효 행 수다. 한 행에서 Issue가 여러 개 나와도 invalid는 1만 늘고 issues에는 모든 Issue가 들어간다. 너비 초과 행과 레코드 규칙 위반 행도 같다. (3) Report에 선택 인자 columns(열 이름 시퀀스, 기본값 빈 튜플)를 추가한다. sorted_issues()는 줄 번호 순으로, 같은 줄 안에서는 열이 없는 Issue(column=None)를 먼저, 그다음 columns에 있는 열을 columns 순서로, columns에 없는 열은 그 뒤에 이름순으로 둔다. 기본값(빈 columns)에서는 지금처럼 열 이름순이다. Pipeline.run은 스키마의 필드 이름 순서를 columns로 넘긴 Report를 만든다. to_text()는 sorted_issues()의 순서를 따른다. (4) 바뀌지 않는 것: Report.summary()의 키, 카운터 불변식(accepted+invalid+duplicates+rejected == total_rows), Issue의 필드와 text(), by_column()의 결과 형식.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요(Report의 새 선택 인자는 예외). validate.py, report.py, pipeline.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
