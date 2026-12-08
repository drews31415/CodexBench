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
