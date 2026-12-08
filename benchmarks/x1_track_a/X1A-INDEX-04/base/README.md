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

필드 가중치를 실제로 적용하고 순위와 페이지를 결정적으로 만든다. (1) scoring.score_document(index, doc_id, terms, boosts)는 boosts가 None이면 DEFAULT_BOOSTS를, dict이면 그 dict의 필드별 가중치를 쓴다. dict에 없는 필드의 가중치는 1.0이다. 가중치는 0 이상의 int 또는 float여야 하며(bool 제외), 아니면 ValueError를 일으킨다. explain도 같은 가중치를 쓰고, explain의 필드별 total 합은 (소수 6자리 반올림 오차 안에서) 그 문서의 점수와 같다. (2) 순위는 점수 내림차순이고, 점수가 같으면 doc_id 오름차순(문자열 비교)이다. 점수 비교는 소수 9자리로 반올림한 값으로 한다. Hit.score는 반올림하지 않은 값이다. (3) Searcher.search의 page와 size는 1 이상의 int여야 하며 아니면 ValueError다. Results.total은 일치한 전체 문서 수, hits는 전체 순위의 해당 페이지 구간이다. 마지막 페이지 뒤의 page는 빈 hits를 돌려준다. 1페이지부터 pages까지 이어 붙이면 전체 순위가 빠짐·중복 없이 나온다. (4) 바뀌지 않는 것: DEFAULT_BOOSTS의 값, bm25·idf·field_score, 일치 판정(match, matches, count), Results.pages와 to_dict 형식, SearchEngine.search와 explain의 시그니처.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. scoring.py, search.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
