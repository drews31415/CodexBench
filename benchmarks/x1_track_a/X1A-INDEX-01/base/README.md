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

문서 삭제와 수정 뒤에도 색인 통계가 정확하게 한다. (1) InvertedIndex.remove(doc_id)와 update(doc) 뒤의 색인은 현재 문서들(저장소 순서)로 새로 만든 색인과 같아야 한다: 용어별 문서와 위치, df, 문서별 필드 길이, total_length와 avg_length, 어휘. snapshot.consistency_problems(index)는 빈 목록이다. (2) 어떤 문서에도 없는 용어는 어휘에서 사라진다. Postings.remove_doc 뒤 문서가 없는 PostingList는 지워지므로 Postings.terms(), in, len()에서 빠지고 get()은 None을 돌려준다. remove_doc의 반환값(바뀐 목록 수)은 지금과 같다. (3) update는 기존 문서의 이전 텍스트를 색인에서 빼고 새 텍스트를 넣는다. 저장소에서 문서의 자리(순서)는 유지된다. 알 수 없는 id의 update와 remove는 DocumentError를 일으키며 색인을 바꾸지 않는다. (4) 이 결과는 검색 점수, suggest.complete와 did_you_mean, stats()에 그대로 반영된다. (5) 바뀌지 않는 것: add와 중복 add의 DocumentError, 필드 길이의 정의(불용어를 뺀 토큰 수), 공개 메서드의 시그니처.

필수 지침: 기존 공개 함수·메서드의 이름과 시그니처를 유지하세요. index.py, postings.py만 수정하세요. 공개 검사 파일을 변경하지 마세요.
