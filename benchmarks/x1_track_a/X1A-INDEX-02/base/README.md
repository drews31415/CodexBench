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

구(phrase) 검색이 불용어 자리를 지키게 한다. (1) tokenizer.analyze는 불용어를 빼되 남은 토큰의 위치를 다시 매기지 않는다. 각 토큰의 position은 tokenize에서의 위치(불용어를 포함한 단어 순번)다. 필드 길이는 지금처럼 analyze가 돌려준 토큰 수다. (2) 질의의 구는 불용어가 아닌 용어들의 상대 위치를 기억한다. 상대 위치는 구의 첫 비불용어 용어를 0으로 한 단어 순번 차이다. 예: "state of the art"는 state 0, art 3. 문서는 한 필드 안에 위치 p가 있어 구의 모든 용어가 p + 상대 위치에 있을 때 그 구와 일치한다. 사이의 자리에는 어떤 단어가 와도 된다. 구 앞뒤의 불용어는 무시한다. (3) 비불용어 용어가 하나뿐인 구는 지금처럼 그 용어 하나를 요구하는 단어로 취급한다. Query.score_terms()와 query_parser.describe(query)의 결과는 지금과 같다(예: describe는 "state art"를 따옴표로 감싼 구로 보여 준다). search.Searcher.reasons도 구를 같은 형식으로 보여 준다. (4) 바뀌지 않는 것: Token의 필드, tokenize, terms, term_counts, shingles의 결과, 질의 문법과 QueryError, 강조 표시.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. tokenizer.py, query_parser.py, search.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
