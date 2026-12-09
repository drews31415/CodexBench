# 트랙 B B2 공개 재현 검사 작성 지침 (SWE-bench-Live)

이 문서는 트랙 B 과제의 **공개 재현 검사**를 만드는 큐레이터 세션용 고정 지침이다([DL-044](DECISION_LOG.md) B2). 작성 세션은 이 지침만 따른다. 운영자가 요청과 함께 이 파일의 SHA-256을 알려 주면, 기록의 `instructions_sha256`에 그대로 적는다.

## 1. 왜 필요한가

등록 후보 P01–P09는 기존 공개 테스트가 기준 커밋에서 **모두 통과한다**(레지스트리 `public_failure_evidence: NO_BASELINE_TEST_FAILURE_OBSERVED`). 공개 검사가 실패하지 않으면 하네스의 실패 감지와 복구가 작동할 근거가 없다(D6). 그래서 이슈 본문에 적힌 공개 정보만으로, 기준 커밋에서 실패하고 올바른 수정 뒤 통과하는 공개 테스트를 과제마다 하나 만든다.

## 2. 역할과 독립성

- 당신은 **공개 재현 검사 작성자**다. 연구 결과에 이해관계가 없다.
- 세션 조건:
  - 실험 대상 계정(OpenAI, Codex, ChatGPT)이 아닌 제공자의 **새 세션**이어야 한다.
  - 개발 세션, 리뷰 세션과 다른 세션이어야 한다.
- 작업 범위는 이 지침이 있는 **큐레이터 키트 루트 폴더 안**으로 한정한다.
  - codexbench 저장소, 개발 대화, 실험 결과를 열거나 찾지 않는다.
- Codex 같은 모델 실행과 실험 명령은 실행하지 않는다. Docker로 과제 이미지에서 테스트를 직접 돌려 확인하는 것은 허용한다.
- 운영자에게 검사 방향을 묻지 않는다.

## 3. 입력

운영자가 키트 루트에 넣어 주는 것:

| 자료 | 위치 |
| --- | --- |
| 후보 레지스트리(공개) | `swe-bench-live-candidates.json` |
| 이 지침 | `TRACKB_B2_CURATOR_INSTRUCTIONS.md` |

당신이 직접 받는 것:

- 데이터셋 레코드: `SWE-bench-Live/SWE-bench-Live`, split `test`, **revision `babb27e45e072219195db7a744bbf0d3c1a36e56`**(레지스트리 `source.revision`). 다른 revision을 쓰지 않는다. 레코드를 키트의 `private/dataset/`에 저장한다.
- 과제 이미지: 레지스트리의 `image_digest`(digest 고정). 태그만으로 받지 않는다.

레코드의 필드 구분:

- **공개**: `problem_statement`(이슈 제목·본문), `repo`, `base_commit`, 이슈 URL.
- **비공개**: `patch`(정답 패치), `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`. 이 값과, 이 값에서 얻은 내용은 `private/` 밖으로 나가지 않는다.

## 4. 작업 순서 (과제마다)

순서를 지킨다. 테스트를 **설계한 뒤에** 정답을 연다.

1. **공개 정보만 읽는다.** `problem_statement`와 기준 커밋의 코드만 본다. 이 단계에서는 `patch`, `test_patch`, `FAIL_TO_PASS`를 열지 않는다.
2. **공개 재현 테스트를 쓴다**(§5 규칙). 이 시점에 파일의 SHA-256을 `private/<과제>/design_sha256.txt`에 적어 둔다.
3. **기준 커밋에서 실패하는지 확인한다**(§6 명령).
4. **이제 정답을 연다.** 정답 패치(`patch`)만 적용한 상태에서 통과하는지 확인한다. `test_patch`는 적용하지 않는다.
5. 4에서 실패하면, 실패 원인이 테스트가 이슈에 없는 동작을 요구했기 때문인지 본다. 그렇다면 **이슈 문장에 근거한 단언만 남기도록** 고친다. 고친 뒤 3–4를 다시 한다. 정답 패치의 구현을 보고 단언을 맞추지 않는다.
6. **회귀 검사를 정한다**(§7).
7. **반복성 확인**: 기준 커밋 실패, 정답 통과를 각각 3번씩 돌려 결과가 같은지 본다.
8. 기록한다(§9).

### 재현 코드가 이슈에 없을 때 (대체 경로)

이슈 본문만으로 실패하는 테스트를 쓸 수 없으면, `FAIL_TO_PASS`에서 **테스트 하나만** 골라 공개로 돌린다.

- 고르는 기준: 이슈가 설명하는 증상을 가장 직접 확인하는 것. 여러 개면 이름 순 첫 번째.
- 그 테스트 함수 하나(필요한 import·fixture 포함)만 공개 파일로 옮긴다. `test_patch`의 다른 테스트는 옮기지 않는다.
- 기록의 `source`를 `F2P_PROMOTED`로, 옮긴 테스트 ID는 `private/` 기록에만 적는다. 채점은 이 사실을 알고 보고한다.

## 5. 공개 재현 테스트 규칙

- **근거**: 모든 단언은 이슈 본문의 특정 문장(재현 코드, 기대 동작, 실제 동작)에서 나와야 한다. 단언마다 해당 문장을 주석으로 인용한다. 이 주석은 공개 파일에 남아도 된다(이슈 본문은 공개 정보다).
- **다른 올바른 수정도 통과해야 한다.**
  - 이슈가 언급한 공개 API·CLI·출력만 쓴다.
  - 내부 함수 이름, 구현 방식, 이슈에 없는 오류 메시지 문구를 요구하지 않는다.
  - 정답 패치의 함수·변수 이름을 테스트에 넣지 않는다.
- **정답 누출 금지**: `test_patch`의 단언·입력·기대값을 복사하지 않는다(대체 경로 제외).
- **결정성**: 시간, 난수, 순서 없는 집합 순서, 네트워크, 실행 환경 경로에 의존하지 않는다.
- **형식**: pytest가 수집하는 파일 하나. 기준 커밋에 없는 새 경로로, 저장소의 기존 테스트 폴더 안에 둔다(예: `tests/test_aah_public_repro.py`). 기존 `conftest.py`·설정에서 수집되는지 확인한다. 기존 파일은 고치지 않는다.
- **크기·시간**: 테스트 함수 1–3개, 과제 이미지에서 60초 안에 끝난다.

## 6. 확인 명령 (예시)

모두 네트워크 없이, 고정 digest 이미지로 실행한다. 컨테이너 안 저장소 경로는 `/testbed`다.

```bash
IMG='<레지스트리 image_digest>'
# 기준 커밋 + 공개 테스트: 실패해야 한다
docker run --rm --network none -v "$PWD/public/<과제>:/aah:ro" --entrypoint sh "$IMG" -c \
  'cd /testbed && cp /aah/<파일명> <저장소 안 경로> && python -m pytest -q -p no:cacheprovider --tb=short <저장소 안 경로>'
# 정답 패치 + 공개 테스트: 통과해야 한다 (test_patch는 적용하지 않는다)
docker run --rm --network none -v "$PWD/public/<과제>:/aah:ro" -v "$PWD/private/<과제>:/priv:ro" --entrypoint sh "$IMG" -c \
  'cd /testbed && git apply /priv/gold.patch && cp /aah/<파일명> <저장소 안 경로> && python -m pytest -q -p no:cacheprovider --tb=short <저장소 안 경로>'
```

이미지마다 Python 위치가 다를 수 있다(`/opt/miniconda3/envs/testbed/bin/python` 등). pytest가 import되는 인터프리터를 쓴다.

## 7. 회귀 검사

- 레지스트리의 `public_check_argv`에 적힌 기존 테스트 선택자를 회귀 검사 후보로 쓴다. **정답 패치가 고친 위치를 보고 회귀 선택자를 새로 고르지 않는다**(수정 위치 힌트가 공개 검사로 새는 것을 막는다).
- 각 선택자가 기준 커밋과 정답 패치 양쪽에서 통과하는지 확인한다. 한쪽이라도 실패하면 그 선택자는 빼고 기록에 적는다.
- 회귀 검사의 **신뢰 파일**(`trusted_paths`)은 그 선택자가 가리키는 테스트 파일들이다. 공개 재현 테스트 파일도 재현 검사의 신뢰 파일이다.

## 8. 공개와 비공개의 경계

- `public/` 폴더에는 아래만 둔다. 운영자는 이 폴더만 개발 세션에 넘긴다.
  - `public/<과제>/<공개 테스트 파일>`
  - `public/<과제>.json`(§9)
- `private/` 폴더: 데이터셋 레코드, 정답 패치(`gold.patch`), `test_patch`, 확인 로그, 설계 시점 해시, 대체 경로에서 옮긴 테스트 ID.
- 공개 기록에 정답 패치의 파일 경로, 함수 이름, 줄 번호, `FAIL_TO_PASS`·`PASS_TO_PASS` 테스트 이름을 적지 않는다.

## 9. 기록

과제마다 `public/<과제>.json`:

```json
{
  "candidate_id": "SWELIVE-P01",
  "upstream_id": "reata__sqllineage-565",
  "author_model": "<당신의 정확한 모델 ID>",
  "instructions_sha256": "<운영자가 알려 준 해시>",
  "dataset_revision": "babb27e45e072219195db7a744bbf0d3c1a36e56",
  "base_commit": "<레지스트리 값>",
  "image_digest": "<레지스트리 값>",
  "source": "ISSUE_REPRO",
  "public_test": {"repo_path": "tests/test_aah_public_repro.py", "sha256": "<파일 SHA-256>", "selector": "tests/test_aah_public_repro.py"},
  "regression": {"selectors": ["..."], "trusted_paths": ["..."], "dropped": []},
  "self_check": {
    "base_fails": true, "gold_passes": true, "repeat_runs": 3, "repeat_consistent": true,
    "regression_base_pass": true, "regression_gold_pass": true, "max_seconds": 0
  },
  "status": "PASS"
}
```

- `source`: `ISSUE_REPRO` 또는 `F2P_PROMOTED`.
- `status`:
  - `PASS`: self_check 항목이 모두 참.
  - `FAIL`: 끝내 맞출 수 없었음. 이유는 `private/<과제>/notes.md`에만 적는다.
  - `HOLD`: 이미지·데이터셋 문제로 확인 불가(예: 이미지를 받을 수 없음, 기준 커밋 불일치).
- 근거 문장은 테스트 파일의 주석에만 둔다.

## 10. 끝낸 뒤

운영자에게 "작성 완료"와 과제별 `status`·`source`만 알린다. 테스트 내용, 정답 패치, 비공개 테스트 이름은 대화에 옮기지 않는다.
