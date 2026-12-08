# 설계 메모

- 줄 나누기와 공백 정리는 `textutil` 한 곳에서 한다. CSV 파서, 정규화(`collapse`), 헤더 매핑, 열 프로파일이 같은 헬퍼를 쓴다.
- 보고서 카운터: `total_rows`는 헤더를 뺀 데이터 행 수다. 각 데이터 행은 `accepted`, `invalid`, `duplicates`, `rejected` 중 정확히 하나에 들어가야 한다(`Report.consistent`).
- 싱크는 배치 단위로 받는다. 배치 크기는 `Pipeline(batch_size=...)`로 정한다.
- 내보내기(`export.to_csv`)는 파서가 읽는 따옴표 규칙과 같은 규칙으로 쓴다.
