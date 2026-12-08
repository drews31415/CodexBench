# minisearch — 전문 검색 라이브러리

순수 Python(표준 라이브러리만) 역색인 검색 라이브러리다. 모든 모듈은 저장소 최상위에 있다. 문서는 텍스트 필드(기본 `title`, `body`)를 가지며 BM25로 순위를 매긴다.

| 모듈 | 역할 |
| --- | --- |
| `engine.py` | 모든 구성 요소를 묶는 `SearchEngine` |
| `textnorm.py` | 단어 비교 형태(`fold`)와 텍스트 공유 헬퍼 |
| `tokenizer.py` | 토큰화(위치·원문 오프셋)와 불용어 제거(`analyze`) |
| `docstore.py` | 문서와 문서 저장소 |
| `postings.py` | 용어별 문서·위치 목록 |
| `index.py` | 필드별 역색인, 문서 길이와 평균 길이 |
| `query_parser.py` | 질의 문법(단어, "구", -제외, 필드:단어) |
| `scoring.py` | BM25와 필드 가중치(`DEFAULT_BOOSTS`), `explain` |
| `search.py` | 일치 판정, 순위, 페이지 |
| `highlight.py` | 강조 표시와 발췌 |
| `suggest.py` | 자동 완성, 철자 제안 |
| `analysis.py` | 상위 용어, tf-idf, 유사 문서 |
| `snapshot.py` | 문서 덤프·재구성과 일관성 검사 |
| `loader.py` | 텍스트 형식 문서 적재 |
| `index_errors.py` | 예외 |

공개 검사는 작업공간에서 `python -m unittest discover -s public_checks -v`로 실행한다.
