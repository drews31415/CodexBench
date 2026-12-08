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

따옴표로 감싼 필드 안의 줄바꿈을 지원한다. (1) textutil.logical_lines에 선택 인자 delimiter(기본값 ',')를 더한다: logical_lines(text, delimiter=','). 이 함수는 데이터가 있는 레코드마다 (시작 줄 번호, 레코드 텍스트)를 낸다. 따옴표 필드가 열린 채 물리적 줄이 끝나면 다음 물리적 줄이 같은 레코드에 이어지고, 레코드 텍스트 안에서 두 줄은 '\n' 하나로 이어진다(원문의 \r\n과 \r도 '\n'이 된다). 따옴표가 열렸는지는 csvparse의 따옴표 규칙으로 판단한다: 필드의 첫 글자인 '"'가 따옴표 필드를 열고, 그 안의 '""'는 따옴표 한 개이며, 따옴표가 아닌 필드 중간의 '"'는 보통 글자다. 열린 따옴표 안의 빈 줄과 '#'로 시작하는 줄은 데이터의 일부다. 따옴표 밖의 빈 줄과 주석 줄은 지금처럼 건너뛴다. (2) csvparse.parse_csv(text, delimiter)는 같은 delimiter로 레코드를 나누고, Row.line_no는 레코드가 시작하는 물리적 줄 번호다. 따옴표 필드의 값에는 줄바꿈이 '\n'으로 들어간다. 텍스트가 따옴표가 열린 채 끝나면 ParseError이고 그 line은 그 레코드의 시작 줄 번호다. (3) 그 결과 파이프라인 보고서의 줄 번호(Issue.line, duplicate_lines)도 레코드 시작 줄이다. 한 줄짜리 레코드의 동작, 구분자와 닫는 따옴표 뒤 규칙, BOM 제거, textutil의 다른 함수(physical_lines, count_data_lines 등)와 formats.sniff_delimiter의 동작은 지금과 같다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. 예외는 명세가 정한 textutil.logical_lines의 선택 인자 delimiter 하나뿐입니다. textutil.py, csvparse.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
