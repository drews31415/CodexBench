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

## 현재 과제

악센트와 대소문자 차이를 무시하고 검색하며, 강조 표시는 원문 단어에 정확히 붙인다. (1) textnorm.fold(text)는 NFKD 정규화를 한 뒤 결합 문자(unicodedata.combining이 0이 아닌 문자)를 지우고 casefold한다. 예: "Café"는 "cafe", "Straße"는 "strasse", "ÉCOLE"은 "ecole", 합자 "ﬁ"는 "fi". (2) 모든 단어 비교가 fold를 거치므로 색인 용어, 질의, 자동 완성, 철자 제안이 이 형태를 쓴다. "cafe"와 "CAFÉ"는 "Café"가 있는 문서를 찾는다. (3) highlight, matched_terms, highlight_fields, snippet은 원문에서 단어 단위(textnorm.WORD)로 일치를 찾는다. fold(원문 단어)가 fold(주어진 용어) 중 하나이면 그 단어 전체를 표시한다. 원문의 문자는 그대로 두고 표시만 더한다. 예: highlight("Die Straße und STRASSE", ["strasse"])는 "Die [Straße] und [STRASSE]". fold로 길이가 바뀌는 단어가 있어도 표시 위치가 어긋나지 않아야 한다. (4) 바뀌지 않는 것: ASCII 텍스트의 결과, word_spans, collapse, shorten, 표시 문자 인자(markers), snippet의 폭과 "..." 규칙, matched_terms는 주어진 용어 문자열을 그대로 돌려준다.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. textnorm.py, highlight.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
