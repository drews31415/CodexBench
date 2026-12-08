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

싱크가 배치를 거부해도 나머지 레코드는 저장하고 거부된 행만 보고한다. (1) sinks.RejectingSink.write_batch는 원자적이다. 배치에 거부할 레코드가 하나라도 있으면 그 배치의 어떤 레코드도 records에 남기지 않고, refused에 배치 크기를 추가한 뒤 SinkError를 일으킨다. 성공한 배치만 batches에 크기를 추가한다. (2) Pipeline은 배치 쓰기가 SinkError로 실패하면 그 배치의 레코드를 입력 순서대로 하나씩(write_batch([record])) 다시 쓴다. 성공한 레코드는 accepted로, SinkError로 실패한 레코드는 rejected로 세고 report.issues에 Issue(그 행의 줄 번호, None, "rejected by sink")를 추가한다. SinkError가 아닌 예외는 지금처럼 그대로 전파한다. (3) 중복 판정은 바뀌지 않는다. 싱크가 거부한 레코드도 키를 차지하므로, 같은 키의 뒤 행은 duplicates다. (4) 불변식: accepted+invalid+duplicates+rejected == total_rows이고, 싱크에는 받아들여진 레코드가 입력 순서대로 정확히 한 번씩 들어간다. MemorySink와 Report.summary()의 형식은 바뀌지 않는다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. sinks.py, pipeline.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
